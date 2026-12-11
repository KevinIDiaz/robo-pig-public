"""Servo calibration core (pure Python: runs on CircuitPython and on the PC for tests).

One servo at a time. Every move is ramped at a set speed (no jumps after the first position),
pulses are clamped to a hard range, and everything stops if the dashboard goes quiet.
Protocol: one text command per line from the dashboard; replies are lines starting with
OK, ERR or POS.
  PING                      heartbeat (the dashboard sends it every 250 ms)
  SEL <ch>                  choose channel 0-15 (releases the previous one; nothing moves yet)
  SET <us>                  move the selected servo to <us> microseconds (ramped)
  SPEED <us_per_s>          ramp speed, 20-1000 us/s
  SWEEP <a_us> <b_us> <n>   go a -> b -> a, n times, at the ramp speed
  REL                       release the selected servo (no pulses = limp)
  STOP                      release everything at once
Multi-servo pose mode (for playing poses/animations from the dashboard; calibration stays one servo):
  LIM <ch> <a_us> <b_us>    recorded limits of a channel; POSE is refused on a channel without them
  POSE <ch>:<us> ...        hold several channels at once; each target is clamped to that channel's
                            LIM range and 500-2500 us and ramped at SPEED (a channel's very first
                            pulse goes straight there). Selecting a single servo (SEL) releases the pose.
  PSPEED <us_per_s>         ramp speed for pose channels only, 20-2400 us/s (about 216 deg/s);
                            until set, pose channels ramp at SPEED. Single-servo moves keep the SPEED cap.
  RELPOSE                   release every pose channel
IMU guard (only when the firmware found an IMU; see Guard below):
  GUARD ON [tilt_deg] [lift_g]  arm: the current gravity direction becomes "level"; trips when the body
                            tilts more than tilt_deg (default 25) from it for 0.2 s, or when the total
                            acceleration leaves 1 +/- lift_g (default 0.3 g) for 60 ms (picked up / dropped)
  GUARD OFF                 disarm
  GUARD RESET               clear a trip (pose commands are refused while tripped)
On a trip every pose channel freezes where it is (keeps holding, does not go limp) and the board
prints "ERR GUARD <reason>"; the dashboard stops streaming.
"""

import math

HARD_MIN_US = 500
HARD_MAX_US = 2500
HEARTBEAT_MS = 1000
DEFAULT_SPEED = 150  # us per second, about 13.5 deg/s on a 500-2500 us = 180 deg servo


def us_to_deg(us):
    return (us - HARD_MIN_US) * 180.0 / (HARD_MAX_US - HARD_MIN_US)


class Calibrator:
    def __init__(self, channels=16):
        self.channels = channels
        self.active = None  # selected channel
        self.pos = None  # current commanded pulse, us (None = released)
        self.target = None
        self.speed = DEFAULT_SPEED
        self.sweep = None  # [a, b, remaining_legs]
        self.last_beat = None
        self.last_ms = None
        self.out = {}  # channel -> us (0 = off) to apply on the next tick
        self.stopped = True
        self.multi = {}  # pose mode: channel -> [pos, target]
        self.limits = {}  # channel -> (lo, hi) from LIM
        self.pspeed = None  # pose-mode ramp, us/s (None = use SPEED)
        self.last_pose_ms = None  # when the previous POSE arrived (to match the ramp to the frame rate)
        self.guard = Guard()
        self.info = "IMU: none found, guard unavailable"  # set by code.py at boot

    # ---------------------------------------------------------------- commands
    def handle(self, line, now):
        parts = line.strip().split()
        if not parts:
            return []
        cmd, args = parts[0].upper(), parts[1:]
        self.last_beat = now
        try:
            if cmd == "PING":
                return []
            if cmd == "STOP":
                self.stop()
                return ["OK STOP all released"]
            if cmd == "SPEED":
                self.speed = max(20, min(1000, int(float(args[0]))))
                return ["OK SPEED %d" % self.speed]
            if cmd == "INFO":
                return [self.info]
            if cmd == "GUARD":
                sub = args[0].upper() if args else ""
                if sub == "ON":
                    tilt = float(args[1]) if len(args) > 1 else 25.0
                    lift = float(args[2]) if len(args) > 2 else 0.3
                    return [self.guard.arm(now, tilt, lift)]
                if sub == "OFF":
                    self.guard.armed = False
                    return ["OK GUARD off"]
                if sub == "RESET":
                    self.guard.tripped = None
                    return ["OK GUARD reset"]
                return ["ERR GUARD ON|OFF|RESET"]
            if cmd == "PSPEED":
                self.pspeed = max(20, min(2400, int(float(args[0]))))
                return ["OK PSPEED %d" % self.pspeed]
            if cmd == "LIM":
                ch, a, b = int(args[0]), self._clamp(int(float(args[1]))), self._clamp(int(float(args[2])))
                if not 0 <= ch < self.channels or a == b:
                    return ["ERR LIM needs a channel and two different pulses"]
                self.limits[ch] = (min(a, b), max(a, b))
                return ["OK LIM %d %d %d" % (ch, min(a, b), max(a, b))]
            if cmd == "POSE" and self.guard.tripped:
                return ["ERR GUARD tripped (%s): pose refused; GUARD RESET or STOP" % self.guard.tripped]
            if cmd == "POSE":
                pairs = [(int(c), int(float(u))) for c, u in (a.split(":") for a in args)]
                if not pairs:
                    return ["ERR POSE needs ch:us pairs"]
                for ch, _ in pairs:
                    if ch not in self.limits:
                        return ["ERR no LIM for channel %d: pose refused" % ch]
                if self.active is not None:  # leave single-servo mode
                    if self.active not in [c for c, _ in pairs]:
                        self.out[self.active] = 0
                    self.active, self.pos, self.target, self.sweep = None, None, None, None
                # streamed frames (< 250 ms apart): spread each move evenly over the frame interval, so
                # the legs glide from frame to frame instead of dashing at the ramp cap and waiting
                gap = None if self.last_pose_ms is None else now - self.last_pose_ms
                streaming = gap is not None and gap < 250
                self.last_pose_ms = now
                for ch, us in pairs:
                    lo, hi = self.limits[ch]
                    us = max(lo, min(hi, self._clamp(us)))
                    if ch in self.multi:
                        pt = self.multi[ch]
                        pt[1] = us
                        pt[2] = abs(us - pt[0]) / max(15, gap) if streaming else None  # us per ms
                    else:
                        self.multi[ch] = [us, us, None]  # first pulse: straight there
                self.stopped = False
                if streaming:
                    return []  # no reply per streamed frame (keeps the serial line and the loop quiet)
                return ["OK POSE %s" % " ".join("%d:%d" % (c, self.multi[c][1]) for c, _ in pairs)]
            if cmd == "RELPOSE":
                self._release_pose()
                return ["OK RELPOSE all pose channels released"]
            if cmd == "SEL":
                ch = int(args[0])
                if not 0 <= ch < self.channels:
                    return ["ERR channel 0-%d" % (self.channels - 1)]
                self._release_pose()
                if self.active is not None and self.active != ch:
                    self.out[self.active] = 0
                self.active, self.pos, self.target, self.sweep = ch, None, None, None
                return ["OK SEL %d (not moving yet)" % ch]
            if self.active is None:
                return ["ERR select a channel first"]
            if cmd == "SET":
                us = self._clamp(int(float(args[0])))
                self.sweep = None
                self.target = us
                if self.pos is None:
                    self.pos = us  # first position: the servo goes straight there
                self.stopped = False
                return ["OK SET %d" % us]
            if cmd == "SWEEP":
                a, b, n = self._clamp(int(float(args[0]))), self._clamp(int(float(args[1]))), int(args[2])
                if self.pos is None:
                    return ["ERR move the servo with SET first"]
                if n < 1 or n > 10 or a == b:
                    return ["ERR sweep needs two different limits and 1-10 cycles"]
                self.sweep = [a, b, 2 * n + 1]  # to a, then b/a legs
                self.target = a
                self.stopped = False
                return ["OK SWEEP %d %d x%d" % (a, b, n)]
            if cmd == "REL":
                self.out[self.active] = 0
                self.pos = self.target = None
                self.sweep = None
                return ["OK REL %d" % self.active]
        except (IndexError, ValueError):
            return ["ERR bad arguments"]
        return ["ERR unknown command"]

    def imu(self, now, ax, ay, az, gx=0.0, gy=0.0, gz=0.0):
        """Feed one accelerometer (g) and gyro (deg/s) sample. Returns lines to print (a trip freezes the pose)."""
        reason = self.guard.feed(now, ax, ay, az, gx, gy, gz)
        if reason is None:
            return []
        for pt in self.multi.values():
            pt[1] = pt[0]  # hold exactly where each leg is now
        if self.active is not None and self.pos is not None:
            self.target = self.pos
            self.sweep = None
        return ["ERR GUARD %s: legs frozen in place" % reason]

    def _release_pose(self):
        for ch in self.multi:
            self.out[ch] = 0
        self.multi = {}

    def holding(self):
        return self.pos is not None or bool(self.multi)

    def stop(self):
        for ch in range(self.channels):
            self.out[ch] = 0
        self.multi = {}
        self.pos = self.target = None
        self.sweep = None
        self.stopped = True
        self.guard.tripped = None

    def _clamp(self, us):
        return max(HARD_MIN_US, min(HARD_MAX_US, us))

    # ---------------------------------------------------------------- time
    def tick(self, now):
        """Advance the ramp. Returns {channel: us} to write (0 = off) and position lines."""
        lines = []
        if self.last_beat is not None and now - self.last_beat > HEARTBEAT_MS and not self.stopped:
            self.stop()
            lines.append("ERR heartbeat lost: all released")
        dt = 0 if self.last_ms is None else max(0, now - self.last_ms)
        self.last_ms = now
        if self.active is not None and self.pos is not None and self.target is not None:
            step = self.speed * dt / 1000.0
            if abs(self.target - self.pos) <= step:
                self.pos = self.target
                if self.sweep:
                    self.sweep[2] -= 1
                    if self.sweep[2] <= 0:
                        lines.append("OK SWEEP done")
                        self.sweep = None
                    else:
                        a, b, _ = self.sweep
                        self.target = b if self.target == a else a
            else:
                self.pos += step if self.target > self.pos else -step
            self.out[self.active] = int(self.pos)
        cap = (self.pspeed or self.speed) * dt / 1000.0
        for ch, pt in self.multi.items():
            step = cap if pt[2] is None else min(cap, pt[2] * dt)
            if abs(pt[1] - pt[0]) <= step:
                pt[0] = pt[1]
            else:
                pt[0] += step if pt[1] > pt[0] else -step
            self.out[ch] = int(pt[0])
        out, self.out = self.out, {}
        return out, lines


class Guard:
    """Tip-over and pick-up detector from accelerometer samples (in g, any mounting orientation).

    Armed while the pig stands level: the low-passed gravity vector at that moment is the reference.
    Tilt  = angle between the low-passed gravity vector and the reference, held > tilt_deg for 200 ms.
    Lift  = total acceleration outside 1 +/- lift_g for 60 ms (being lifted, dropped or knocked).
    """
    TILT_MS = 200
    LIFT_MS = 60

    def __init__(self):
        self.armed = False
        self.tripped = None
        self.ref = None
        self.lp = None
        self.tilt_deg = 25.0
        self.lift_g = 0.3
        self.tilt_since = None
        self.lift_since = None
        self.last_tilt = 0.0
        self.last_mag = 1.0
        self.yaw = 0.0  # deg, turning about the measured "up" direction (+ = left / counter-clockwise)
        self.last_ms = None

    def arm(self, now, tilt_deg=25.0, lift_g=0.3):
        if self.lp is None:
            return "ERR GUARD unavailable: no IMU samples"
        self.ref = tuple(self.lp)
        self.tilt_deg, self.lift_g = max(5.0, min(60.0, tilt_deg)), max(0.1, min(1.0, lift_g))
        self.armed, self.tripped, self.tilt_since, self.lift_since = True, None, None, None
        return "OK GUARD on tilt %d lift %.2f" % (self.tilt_deg, self.lift_g)

    def feed(self, now, ax, ay, az, gx=0.0, gy=0.0, gz=0.0):
        a = (ax, ay, az)
        self.lp = list(a) if self.lp is None else [p + 0.15 * (v - p) for p, v in zip(self.lp, a)]
        nlp = math.sqrt(sum(v * v for v in self.lp)) or 1.0
        if self.last_ms is not None:  # yaw = gyro about "up" (the measured gravity reaction), any mounting
            dt = max(0, min(100, now - self.last_ms)) / 1000.0
            self.yaw += (gx * self.lp[0] + gy * self.lp[1] + gz * self.lp[2]) / nlp * dt
        self.last_ms = now
        self.last_mag = mag = math.sqrt(ax * ax + ay * ay + az * az)
        if self.ref is not None:
            r, l = self.ref, self.lp
            nr = math.sqrt(sum(v * v for v in r)) or 1.0
            nl = math.sqrt(sum(v * v for v in l)) or 1.0
            c = max(-1.0, min(1.0, sum(x * y for x, y in zip(r, l)) / (nr * nl)))
            self.last_tilt = math.degrees(math.acos(c))
        if not self.armed or self.tripped:
            return None
        if self.last_tilt > self.tilt_deg:
            self.tilt_since = now if self.tilt_since is None else self.tilt_since
            if now - self.tilt_since >= self.TILT_MS:
                self.tripped = "tilt %d deg" % self.last_tilt
                return self.tripped
        else:
            self.tilt_since = None
        if abs(mag - 1.0) > self.lift_g:
            self.lift_since = now if self.lift_since is None else self.lift_since
            if now - self.lift_since >= self.LIFT_MS:
                self.tripped = "lifted or knocked (%.2f g)" % mag
                return self.tripped
        else:
            self.lift_since = None
        return None
