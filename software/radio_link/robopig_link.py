"""Robo-Pig handset <-> pig radio link core.

Transport: ESP-NOW (chosen by the user on Dec 5, 2026). This file holds only
the pure logic, with no board, wifi or espnow imports, so the same file runs
on both CircuitPython boards and in the host tests (software/test_radio_link.py).

Safety rules implemented here:
- The pig starts STOPPED (latched) at boot.
- The pig accepts packets only from the paired handset MAC, with a valid
  header and an increasing sequence number.
- STOP latches on: the handset Stop input (HIGH or broken wire), no valid
  packet for LINK_TIMEOUT_MS (link loss), a new handset session (handset
  rebooted), or a bad clock.
- STOP clears only on a deliberate reset (a fresh reset request, seen as a
  rising edge by the pig) with Stop released and the stick centred. Since
  Dec 9 (user decision) the handset sends that request when the Stop button
  is released (StopReleaseReset); the joystick-button hold is no longer used.
- Deflect-to-walk: walking intent exists only while the joystick is pushed
  off centre, the link is fresh and STOP is clear.
- Motion outputs are DISABLED: DisabledLegs never touches I2C or the PCA9685.
"""

import struct

# ---------------------------------------------------------------- protocol
MAGIC = 0x5250  # "RP"
VERSION = 1
T_CMD = 1  # handset -> pig
T_STATUS = 2  # pig -> handset

# magic u16, version u8, type u8, handset boot id u16, seq u32, flags u8, x i8, y i8
CMD_FMT = "<HBBHIBbb"
CMD_LEN = struct.calcsize(CMD_FMT)  # 13 bytes
# magic u16, version u8, type u8, pig boot id u16, seq u32, ack seq u32, state u8, reason u8, flags u8
STATUS_FMT = "<HBBHIIBBB"
STATUS_LEN = struct.calcsize(STATUS_FMT)  # 17 bytes

# Handset command flags
F_STOP = 0x01  # Stop input active (pressed, or wire broken)
F_RESET = 0x02  # reset gesture complete (button held long enough)
F_STAND = 0x04  # Stand/Lie switch port closed
F_OINK = 0x08  # Oink switch port closed
F_DANCE = 0x10  # Dance switch port closed
F_JOY_SW = 0x20  # joystick button pressed
F_JOY_FAULT = 0x40  # joystick calibration failed; x and y are forced to 0

# Pig status flags
S_FRESH = 0x01  # pig sees a fresh link
S_WALK = 0x02  # walking intent (would walk if outputs were enabled)
S_OUTPUTS = 0x04  # motion outputs enabled (always 0 in this firmware)
S_TOUCH = 0x08  # touch electrode currently touched

ST_STOPPED = 0
ST_READY = 1
STATE_NAMES = ("STOPPED", "READY")

R_NONE = 0
R_BOOT = 1
R_LINK = 2
R_STOP = 3
R_SESSION = 4
R_CLOCK = 5
REASON_NAMES = ("-", "BOOT", "LINK_LOST", "STOP_BUTTON", "HANDSET_RESTARTED", "CLOCK")

# ---------------------------------------------------------------- timing (ms)
SEND_PERIOD_MS = 40  # handset heartbeat: 25 packets/s
LINK_TIMEOUT_MS = 500  # pig: no valid packet for this long -> STOP (latched). Was 300; raised Dec 5 after a 360 ms handling dropout on the bench.
STATUS_PERIOD_MS = 100  # pig replies at most this often
HANDSET_STALE_MS = 600  # handset: no pig status for this long -> red lamp
RESET_HOLD_MS = 2000  # joystick button hold needed to clear STOP

# ---------------------------------------------------------------- joystick (percent of full throw)
DEFLECT = 35  # |x| or |y| at or above this = stick deflected (walk intent)
CENTER = 15  # |x| and |y| at or below this = stick centred (reset allowed)
FULL_SCALE = 65535  # analogio.AnalogIn.value range


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


# ---------------------------------------------------------------- MAC addresses and pairing file
def parse_mac(text):
    """'aa:bb:cc:dd:ee:ff' (or with '-') -> 6 bytes. None stays None."""
    if text is None:
        return None
    parts = str(text).strip().replace("-", ":").split(":")
    if len(parts) != 6:
        raise ValueError("MAC must have 6 parts: " + str(text))
    return bytes([int(p, 16) for p in parts])


def format_mac(mac):
    return ":".join(["{:02x}".format(b) for b in mac])


def pairing_from(cfg):
    """Validate a pair_config module. Returns (pig_mac, handset_mac, encrypt, pmk, lmk).

    Raises ValueError with a plain-language message if the file is missing values.
    """
    if cfg is None:
        raise ValueError("pair_config.py is missing from CIRCUITPY")
    pig = parse_mac(getattr(cfg, "PIG_MAC", None))
    handset = parse_mac(getattr(cfg, "HANDSET_MAC", None))
    if pig is None or handset is None:
        raise ValueError("PIG_MAC and HANDSET_MAC are not filled in yet in pair_config.py")
    if pig == handset:
        raise ValueError("PIG_MAC and HANDSET_MAC are the same; each board has its own MAC")
    encrypt = bool(getattr(cfg, "ENCRYPT", True))
    pmk = getattr(cfg, "PMK", None)
    lmk = getattr(cfg, "LMK", None)
    if encrypt:
        if not isinstance(pmk, bytes) or len(pmk) != 16:
            raise ValueError("PMK must be exactly 16 bytes")
        if not isinstance(lmk, bytes) or len(lmk) != 16:
            raise ValueError("LMK must be exactly 16 bytes")
    return pig, handset, encrypt, pmk, lmk


# ---------------------------------------------------------------- packets
def encode_cmd(boot_id, seq, flags, x, y):
    return struct.pack(
        CMD_FMT, MAGIC, VERSION, T_CMD, boot_id & 0xFFFF, seq & 0xFFFFFFFF,
        flags & 0xFF, clamp(int(x), -100, 100), clamp(int(y), -100, 100))


def decode_cmd(data):
    """-> (boot_id, seq, flags, x, y) or None if the packet is not a valid command."""
    if data is None or len(data) != CMD_LEN:
        return None
    magic, ver, kind, boot_id, seq, flags, x, y = struct.unpack(CMD_FMT, bytes(data))
    if magic != MAGIC or ver != VERSION or kind != T_CMD:
        return None
    if x < -100 or x > 100 or y < -100 or y > 100:
        return None
    if flags & F_JOY_FAULT and (x or y):
        return None
    return boot_id, seq, flags, x, y


def encode_status(boot_id, seq, ack_seq, state, reason, flags):
    return struct.pack(
        STATUS_FMT, MAGIC, VERSION, T_STATUS, boot_id & 0xFFFF, seq & 0xFFFFFFFF,
        ack_seq & 0xFFFFFFFF, state, reason, flags & 0xFF)


def decode_status(data):
    """-> (boot_id, seq, ack_seq, state, reason, flags) or None."""
    if data is None or len(data) != STATUS_LEN:
        return None
    magic, ver, kind, boot_id, seq, ack, state, reason, flags = struct.unpack(STATUS_FMT, bytes(data))
    if magic != MAGIC or ver != VERSION or kind != T_STATUS:
        return None
    if state >= len(STATE_NAMES) or reason >= len(REASON_NAMES):
        return None
    return boot_id, seq, ack, state, reason, flags


# ---------------------------------------------------------------- pig side
class PigSafety:
    """Decides, from received packets and the clock, whether the pig is STOPPED."""

    def __init__(self, handset_mac, timeout_ms=LINK_TIMEOUT_MS):
        self.handset_mac = bytes(handset_mac)
        self.timeout_ms = timeout_ms
        self.latched = True
        self.reason = R_BOOT
        self.last_rx_ms = None
        self.last_now = None
        self.session = None
        self.last_seq = None
        self.prev_reset = True  # a reset press must be seen released first
        self.prev_buttons = 0
        self.flags = 0
        self.x = 0
        self.y = 0
        self.accepted = 0
        self.rejected = 0
        self.events = []

    def latch(self, reason):
        if not self.latched:
            self.latched = True
            self.reason = reason

    def _clock_ok(self, now):
        if type(now) is not int or now < 0 or (self.last_now is not None and now < self.last_now):
            self.latch(R_CLOCK)
            return False
        self.last_now = now
        return True

    def fresh(self, now):
        return self.last_rx_ms is not None and now - self.last_rx_ms <= self.timeout_ms

    def on_packet(self, now, mac, data):
        """Handle one received radio packet. Returns True if it was accepted."""
        if not self._clock_ok(now):
            return False
        if mac is None or bytes(mac) != self.handset_mac:
            self.rejected += 1
            return False
        cmd = decode_cmd(data)
        if cmd is None:
            self.rejected += 1
            return False
        boot_id, seq, flags, x, y = cmd
        was_fresh = self.fresh(now)
        if self.last_rx_ms is not None and not was_fresh:
            self.latch(R_LINK)  # a gap the main loop did not catch
        if boot_id != self.session or (self.last_seq is not None and seq <= self.last_seq and not was_fresh):
            if self.session is not None:
                self.latch(R_SESSION)
            self.session = boot_id
            self.last_seq = None
            self.prev_reset = True
            self.prev_buttons = flags & (F_STAND | F_OINK | F_DANCE)
        elif self.last_seq is not None and seq <= self.last_seq:
            self.rejected += 1  # duplicate or replayed packet
            return False
        self.last_seq = seq
        self.last_rx_ms = now
        self.flags, self.x, self.y = flags, x, y
        if flags & F_STOP:
            self.latch(R_STOP)
        reset = bool(flags & F_RESET)
        if reset and not self.prev_reset and self.latched and self.reset_allowed():
            self.latched = False
            self.reason = R_NONE
        self.prev_reset = reset
        buttons = flags & (F_STAND | F_OINK | F_DANCE)
        rising = buttons & ~self.prev_buttons
        for bit, name in ((F_STAND, "stand_lie"), (F_OINK, "oink"), (F_DANCE, "dance")):
            if rising & bit:
                self.events.append(name)
        self.prev_buttons = buttons
        self.accepted += 1
        return True

    def reset_allowed(self):
        return not (self.flags & F_STOP) and abs(self.x) <= CENTER and abs(self.y) <= CENTER

    def update(self, now):
        """Call every loop. Latches STOP when the link has gone quiet."""
        if not self._clock_ok(now):
            return
        if not self.fresh(now):
            self.latch(R_LINK)

    def state(self):
        return ST_STOPPED if self.latched else ST_READY

    def walk_intent(self, now):
        return (not self.latched and self.fresh(now) and not (self.flags & F_JOY_FAULT)
                and (abs(self.x) >= DEFLECT or abs(self.y) >= DEFLECT))

    def status_flags(self, now, outputs_enabled=False):
        f = 0
        if self.fresh(now):
            f |= S_FRESH
        if self.walk_intent(now):
            f |= S_WALK
        if outputs_enabled:
            f |= S_OUTPUTS
        return f

    def pop_events(self):
        ev, self.events = self.events, []
        return ev


# ---------------------------------------------------------------- touch (pig, touchio on GPIO14)
# Tuned on the Dec 6 2026 bench recording (software/radio_link/touch_recording_20261206.csv,
# bare GPIO14 pin, finger touches): untouched about 23,725 with +/-20 noise and under 100 of slow
# drift over 2 min; touches gave +260 (light) to +7,500 counts. ESP32-S3 readings RISE on touch.
# Re-tune with the real conductive-PLA electrode and lead: a bigger electrode moves the baseline.
TOUCH_PRESS = 200  # counts above baseline to count as touched
TOUCH_RELEASE = 100  # counts above baseline to count as released (hysteresis)
TOUCH_HOLD_MS = 150  # must stay above TOUCH_PRESS this long (filters approach blips)
TOUCH_SETTLE = 10  # valid samples averaged for the starting baseline
TOUCH_STUCK_MS = 30000  # a "touch" this long is treated as drift: re-baseline
TOUCH_INVALID = 65535  # touchio reports this until a channel has been measured
TOUCH_TRACK_MS = 50  # baseline drift tracking step interval


class TouchDetector:
    """Touch press/release from touchio raw readings, with a slowly tracked baseline.

    CircuitPython's own TouchIn.value/threshold are not used: on this board the
    automatic threshold came out as 99 and value read True with nothing attached.
    """

    def __init__(self, press=TOUCH_PRESS, release=TOUCH_RELEASE, hold_ms=TOUCH_HOLD_MS,
                 settle=TOUCH_SETTLE, stuck_ms=TOUCH_STUCK_MS):
        self.press, self.release, self.hold_ms = press, release, hold_ms
        self.settle, self.stuck_ms = settle, stuck_ms
        self.baseline = None
        self._settling = []
        self.touched = False
        self._above_since = None
        self._touched_since = None
        self._last_track = None
        self.delta = 0
        self.events = []  # "touch" / "release" / "rebaseline"

    def update(self, now, raw):
        """Feed one raw reading. Returns the debounced touched state."""
        if raw is None or raw >= TOUCH_INVALID or raw <= 0:
            return self.touched  # not measured yet / invalid: keep the last state
        if self.baseline is None:
            self._settling.append(raw)
            if len(self._settling) >= self.settle:
                self.baseline = sum(self._settling) // len(self._settling)
            return False
        self.delta = raw - self.baseline
        if not self.touched:
            if self.delta >= self.press:
                if self._above_since is None:
                    self._above_since = now
                if now - self._above_since >= self.hold_ms:
                    self.touched = True
                    self._touched_since = now
                    self.events.append("touch")
            else:
                self._above_since = None
                if self.delta < self.release and (
                        self._last_track is None or now - self._last_track >= TOUCH_TRACK_MS):
                    # follow slow drift only while clearly untouched: 1/64 of the gap per
                    # TOUCH_TRACK_MS, independent of how fast the caller samples
                    self._last_track = now
                    if raw >= self.baseline:
                        self.baseline += (raw - self.baseline) // 64
                    else:
                        self.baseline -= (self.baseline - raw) // 64
        else:
            if self.delta < self.release:
                self.touched = False
                self._above_since = None
                self.events.append("release")
            elif now - self._touched_since >= self.stuck_ms:
                self.baseline = raw
                self.touched = False
                self._above_since = None
                self.events.append("rebaseline")
        return self.touched

    def pop_events(self):
        ev, self.events = self.events, []
        return ev


class DisabledLegs:
    """Servo driver stub. The electrical review is pending, so this never opens
    I2C, never imports adafruit_pca9685 and never moves a servo. It only records
    what would have been asked for, so the bench test can show it."""

    enabled = False

    def __init__(self):
        self.requests = 0
        self.last = (False, 0, 0)

    def request(self, walk, x, y):
        self.requests += 1
        self.last = (bool(walk), x, y)
        return False  # nothing moved

    def enable(self):
        raise RuntimeError("motion outputs are disabled until the electrical review is complete")


# ---------------------------------------------------------------- handset side
def calibrate_axis(samples):
    """Rest-position samples -> (center, valid). Invalid if the centre is far
    from mid-scale (wrong supply, unplugged) or the reading is noisy (floating pin)."""
    if not samples:
        return FULL_SCALE // 2, False
    center = sum(samples) // len(samples)
    spread = max(samples) - min(samples)
    valid = FULL_SCALE * 25 // 100 < center < FULL_SCALE * 75 // 100 and spread < FULL_SCALE * 8 // 100
    return center, valid


def scale_axis(raw, center):
    """Raw ADC reading -> -100..100 percent of throw from the captured centre."""
    if raw >= center:
        span = FULL_SCALE - center
    else:
        span = center
    if span <= 0:
        return 0
    return clamp((raw - center) * 100 // span if raw >= center else -((center - raw) * 100 // span), -100, 100)


def median(values):
    s = sorted(values)
    return s[len(s) // 2]


# Runtime joystick wiring check thresholds (raw ADC counts)
RAIL_HIGH = FULL_SCALE * 92 // 100  # both axes this high together = joystick GND lost
RAIL_LOW = FULL_SCALE * 8 // 100  # both axes this low together = joystick 3V3 lost
NOISE_SPREAD = FULL_SCALE * 12 // 100  # burst spread this large = floating / bad contact
FAULT_CYCLES = 3  # consecutive suspect cycles before the stick is locked out


class JoystickMonitor:
    """Runtime joystick wiring check, run on every handset cycle.

    Feed it a quick burst of raw readings per axis (taken within a few ms).
    - Power or ground wire loose: both axes sit at the same end of the range.
      A real stick cannot do that; in a corner each axis reaches only about 85 %.
    - Bad contact: readings jump around within the burst.
    A suspect cycle is reported at once, so the caller sends a centred stick for
    that cycle. After FAULT_CYCLES suspect cycles in a row the fault latches until
    the handset restarts.
    Bench test 2026-12-05: a floating ADC pin read with a persistent AnalogIn is
    usually quiet (burst spread about 3k counts), so a loose SIGNAL wire is caught
    only by the proposed 100k/100k bias resistors, which make it read centred.
    """

    def __init__(self, cycles=FAULT_CYCLES):
        self.cycles = cycles
        self.fault = None  # None, "supply" or "noisy"; latched
        self._rail = 0
        self._noise = 0

    def check(self, xs, ys):
        """-> (x_raw, y_raw, suspect). suspect=True means do not trust this cycle."""
        mx, my = median(xs), median(ys)
        rail = (mx >= RAIL_HIGH and my >= RAIL_HIGH) or (mx <= RAIL_LOW and my <= RAIL_LOW)
        noisy = (max(xs) - min(xs)) > NOISE_SPREAD or (max(ys) - min(ys)) > NOISE_SPREAD
        self._rail = self._rail + 1 if rail else 0
        self._noise = self._noise + 1 if noisy else 0
        if self.fault is None:
            if self._rail >= self.cycles:
                self.fault = "supply"
            elif self._noise >= self.cycles:
                self.fault = "noisy"
        return mx, my, rail or noisy or self.fault is not None


# Loose SIGNAL wire check (Dec 6, software alternative to the 4 x 100k bias resistors; bench-verify B6b).
# Every PROBE_PERIOD_MS the handset briefly turns one axis pin into a digital input, pulls it up,
# reads it as analog, then pulls it down and reads again. A joystick wiper that is connected drives
# the pin, so both readings match. A loose wire leaves the pin floating, so it keeps the charge the
# pull gave it: high after the pull-up, low after the pull-down.
PROBE_PERIOD_MS = 200  # one axis probed per period, alternating X and Y
PROBE_SPREAD = FULL_SCALE * 30 // 100  # after-up minus after-down this large = floating pin
PROBE_CYCLES = 2  # consecutive floating results on an axis before the stick is locked out


class WiperProbe:
    """Decides from (after pull-up, after pull-down) readings whether an axis wire is loose."""

    def __init__(self, cycles=PROBE_CYCLES):
        self.cycles = cycles
        self.fault = None  # None, "x" or "y"; latched until restart
        self.suspect = {}
        self._count = {}

    def check(self, axis, after_up, after_down):
        """-> True if this axis looks floating right now (send a centred stick)."""
        floating = after_up - after_down > PROBE_SPREAD
        n = self._count.get(axis, 0) + 1 if floating else 0
        self._count[axis] = n
        self.suspect[axis] = floating
        if self.fault is None and n >= self.cycles:
            self.fault = axis
        return floating

    def any_suspect(self):
        return self.fault is not None or any(self.suspect.values())


class ResetGesture:
    """Joystick button held for hold_ms with Stop released and stick centred."""

    def __init__(self, hold_ms=RESET_HOLD_MS):
        self.hold_ms = hold_ms
        self.since = None

    def update(self, now, sw_pressed, stop_active, centered):
        if sw_pressed and not stop_active and centered:
            if self.since is None:
                self.since = now
            return now - self.since >= self.hold_ms
        self.since = None
        return False


RELEASE_RESET_MS = 300  # after Stop is released, send the reset request for this long


class StopReleaseReset:
    """Releasing the Stop button clears STOP (user decision Dec 9: no joystick hold any more).

    On the Stop button's pressed -> released edge the handset asks for reset for RELEASE_RESET_MS,
    but only while the stick is centred, so the pig never starts walking the moment it is cleared.
    After power-up or a link drop: press and release Stop once. The pig side is unchanged: it still
    needs a fresh reset edge, Stop released and the stick centred."""

    def __init__(self, pulse_ms=RELEASE_RESET_MS):
        self.pulse_ms = pulse_ms
        self.was_stopped = False
        self.until = None

    def update(self, now, stop_active, centered):
        if stop_active:
            self.was_stopped = True
            self.until = None
            return False
        if self.was_stopped:
            self.was_stopped = False
            self.until = now + self.pulse_ms
        if self.until is not None and now <= self.until:
            return centered
        self.until = None
        return False


SWITCH_MIN_PRESS_MS = 50  # jack presses shorter than this are ignored (plugging a switch in or out makes ~10 ms blips)


class PressFilter:
    """A jack input counts as pressed only after it has been held for min_ms; release is immediate.
    Not used for Stop, which must act at once."""

    def __init__(self, min_ms=SWITCH_MIN_PRESS_MS):
        self.min_ms = min_ms
        self.since = None

    def update(self, now, raw):
        if not raw:
            self.since = None
            return False
        if self.since is None:
            self.since = now
        return now - self.since >= self.min_ms


def handset_flags(stop, reset, stand, oink, dance, joy_sw, joy_fault):
    f = 0
    for on, bit in ((stop, F_STOP), (reset, F_RESET), (stand, F_STAND), (oink, F_OINK),
                    (dance, F_DANCE), (joy_sw, F_JOY_SW), (joy_fault, F_JOY_FAULT)):
        if on:
            f |= bit
    return f


class HandsetLink:
    """Handset-side bookkeeping: sequence numbers and what the pig last reported."""

    def __init__(self, pig_mac, boot_id, stale_ms=HANDSET_STALE_MS):
        self.pig_mac = bytes(pig_mac)
        self.boot_id = boot_id & 0xFFFF
        self.stale_ms = stale_ms
        self.seq = 0
        self.last_status_ms = None
        self.pig_state = None
        self.pig_reason = None
        self.pig_flags = 0
        self.pig_ack = 0
        self.accepted = 0
        self.rejected = 0

    def next_cmd(self, flags, x, y):
        self.seq += 1
        return encode_cmd(self.boot_id, self.seq, flags, x, y)

    def on_packet(self, now, mac, data):
        if mac is None or bytes(mac) != self.pig_mac:
            self.rejected += 1
            return False
        st = decode_status(data)
        if st is None:
            self.rejected += 1
            return False
        _boot, _seq, ack, state, reason, flags = st
        self.pig_ack, self.pig_state, self.pig_reason, self.pig_flags = ack, state, reason, flags
        self.last_status_ms = now
        self.accepted += 1
        return True

    def stale(self, now):
        return self.last_status_ms is None or now - self.last_status_ms > self.stale_ms

    def lamps(self, now):
        """-> (green, amber, red).
        red   = no recent status from the pig (unknown / stale link)
        green = pig READY; blinking = link OK but pig STOPPED (hold the stick button to reset)
        amber = pig would be walking (enabled) right now
        """
        if self.stale(now):
            return False, False, True
        if self.pig_state == ST_READY:
            return True, bool(self.pig_flags & S_WALK), False
        return (now // 500) % 2 == 0, False, False


# ---------------------------------------------------------------- gentle joystick shaping
# Host code only (Dec 6 2026). Not yet used by handset/code.py; it goes in after bench Part B.
# User decision Dec 6: ONE joystick mode with gentle, child-friendly settings for everyone
# (adults mostly drive; some older students may, always supervised). Deflect-to-walk stays:
# releasing the stick stops walking AT ONCE (smoothing only slows the start, never the stop).

STICK_PROFILE = {
    "deadband": 10,  # |stick| % at or below which the output is centred (Dec 9: was 25)
    "walk_at": 18,  # % push needed before anything is sent (Dec 9 bench test: 55 needed a full push)
    "onset_ms": 300,  # the push must be held this long before walking starts (filters bumps, tremor)
    "rise_pct_per_s": 200,  # output may grow at most this fast (smooth start from a jerky push)
    "speed_pct": 80,  # top of the output range, % of full throw
    "walk_limit_ms": 0,  # continuous walking allowed (0 = no limit; option kept for later)
    "pause_ms": 3000,  # pause after the walk limit; the stick must also be let go
    "any_direction": False,  # True = cause-and-effect: a push in ANY direction means "walk forward"
}

# Cause-and-effect stick (school, Dec 7: several students use joystick switches where any direction
# gives the same result). Same gentle timing; every push is sent as straight ahead.
STICK_PROFILE_ANY = dict(STICK_PROFILE, any_direction=True)


def stick_profile(mode):
    """settings.toml ROBOPIG_STICK_MODE: "any" = cause-and-effect, anything else = directional."""
    return STICK_PROFILE_ANY if mode == "any" else STICK_PROFILE


class StickShaper:
    """Turns the scaled stick (-100..100 per axis) into what is sent to the pig.

    - ignores small movements (deadband) and needs a firm push (walk_at) to walk;
    - needs the push held for onset_ms, so a tremor or a bump does not start walking;
    - ramps the output up (rise_pct_per_s) so a jerky push gives a smooth start;
    - scales the output so the largest push is speed_pct of full throw;
    - optional walk limit: after walk_limit_ms of continuous walking, sends a centred stick
      until the stick has been let go AND pause_ms has passed.
    Any drop in the stick is passed on at once; below walk_at the output is centred at once.
    Every non-zero output is at least DEFLECT, so the pig's own walk threshold still applies.
    """

    def __init__(self, profile=None):
        self.p = profile or STICK_PROFILE
        self.out = 0
        self.onset_since = None
        self.walk_since = None
        self.paused_at = None
        self.last_ms = None
        self.heading = None

    def _centre(self):
        self.out = 0
        self.onset_since = None
        self.walk_since = None

    def update(self, now, x, y):
        p = self.p
        dt = 0 if self.last_ms is None else max(0, now - self.last_ms)
        self.last_ms = now
        mag = max(abs(x), abs(y))
        if self.paused_at is not None:
            if mag <= p["deadband"] and now - self.paused_at >= p["pause_ms"]:
                self.paused_at = None
            self._centre()
            return 0, 0
        if mag <= p["deadband"] or mag < p["walk_at"]:
            self._centre()
            return 0, 0
        # the push must keep ONE direction for the whole onset: a tremor that swings back and forth
        # restarts the wait every swing (needed since the Dec 9 lighter push, walk_at 30)
        heading = (abs(x) >= abs(y), x > 0 if abs(x) >= abs(y) else y > 0)
        if self.onset_since is None or (heading != self.heading and now - self.onset_since < p["onset_ms"]):
            self.onset_since = now
        self.heading = heading
        if now - self.onset_since < p["onset_ms"]:
            return 0, 0
        top = max(DEFLECT, p["speed_pct"])
        span = max(1, 100 - p["walk_at"])
        target = DEFLECT + (mag - p["walk_at"]) * (top - DEFLECT) // span
        if p["rise_pct_per_s"] <= 0 or target <= self.out:
            self.out = target
        elif self.out < DEFLECT:
            self.out = min(target, DEFLECT)  # first walking cycle starts at the walk threshold
        else:
            self.out = min(target, self.out + max(1, p["rise_pct_per_s"] * dt // 1000))
        if self.walk_since is None:
            self.walk_since = now
        if p["walk_limit_ms"] and now - self.walk_since >= p["walk_limit_ms"]:
            self.paused_at = now
            self._centre()
            return 0, 0
        if p.get("any_direction"):
            return 0, self.out  # cause-and-effect: any push = forward
        return x * self.out // mag, y * self.out // mag
