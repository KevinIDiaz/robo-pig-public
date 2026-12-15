"""Robo-Pig pig program run by the loader code.py (radio-update build, made by pig_ota/make_pig_main.py
from pig/code.py: same program plus radio updates and watchdog feeding)."""
"""Robo-Pig PIG board (YD-ESP32-S3, CircuitPython 10.x) - radio link bench firmware.

Copy to the pig board's CIRCUITPY drive together with robopig_link.py and
pair_config.py. See software/radio_link/SETUP_GUIDE.md.

What it does:
- listens for the paired handset over ESP-NOW (packets from any other board are ignored)
- latches STOP at boot, on the handset Stop, on link loss (no packet for 500 ms)
  and if the handset restarts; only the handset reset gesture clears it
- prints what it receives on the USB serial console
- replies with a short status so the handset lamps can show the pig's state
- reads the conductive-PLA touch electrode on GPIO14 and prints touch/release events

TOUCH STARTS ONLY AFTER A REAL POWER-UP. On CircuitPython 10.3.2 this board
crashed (once wiping CIRCUITPY) when touchio was started again after a soft
reload, such as the auto-reload after copying a file. So when touch starts, auto-reload
is switched OFF: copied files are saved but take effect only after an unplug/replug.
If the board was started by a reload instead of a power-up, touch stays off.

MOTION OUTPUTS ARE DISABLED. The first thing this file does is hold the safe
pin states: PCA9685 OE (GPIO7) HIGH = all leg outputs off in hardware, amp SD
(GPIO39) LOW = amplifier off, head-servo signal (GPIO38) LOW = no pulses.
The I2C bus (GPIO8 SDA / GPIO9 SCL) is used READ-ONLY toward the PCA9685
(see pig_sensors.py); the Modulino IMU is read. No PWM, no servo driver;
DisabledLegs only records what would have been requested.
"""

import digitalio
import microcontroller

# ---- Safe pin states FIRST (agreed pin map 20261205-232146), before anything can fail.
_SAFE_PINS = []
# Dec 14: legs off (OE high) only after a real power-up. After a restart (update, watchdog, crash) the servo
# board is still putting out the last pose: keep it (OE low) so a standing pig does not go limp and fall;
# pig_legs.py takes that pose over (see Legs.attach).
try:
    _cold = microcontroller.cpu.reset_reason == microcontroller.ResetReason.POWER_ON
except Exception:  # noqa: BLE001
    _cold = True
for _pin, _level in ((microcontroller.pin.GPIO7, _cold),    # PCA9685 OE: HIGH = outputs off
                     (microcontroller.pin.GPIO39, False),   # MAX98357A SD: LOW = amp off
                     (microcontroller.pin.GPIO38, False)):  # MS60 head servo: LOW = no pulse
    _io = digitalio.DigitalInOut(_pin)
    _io.switch_to_output(value=_level)
    _SAFE_PINS.append(_io)

import os
import time

import busio
import espnow
import supervisor
import wifi

import ota
import pig_sensors
import robopig_link as link

MOTION = os.getenv("ROBOPIG_MOTION") == "on"  # settings.toml: ROBOPIG_MOTION = "on" lets the handset move the legs

try:
    import pair_config
except ImportError:
    pair_config = None

STATUS_LED_PIN = microcontroller.pin.GPIO48  # on-board RGB LED (some boards need the "RGB" pads bridged)
TOUCH_PIN = microcontroller.pin.GPIO14  # conductive-PLA electrode (pin map 20261205-232146)
PRINT_PERIOD_MS = 250
SENSOR_PERIOD_MS = 50  # IMU read rate (the IMU itself samples at 104 Hz)
SENSOR_PRINT_MS = 1000
MAX_PACKETS_PER_LOOP = 20


def now_ms():
    return time.monotonic_ns() // 1_000_000


class StatusPixel:
    """On-board RGB LED. Optional: if it fails, the firmware carries on without it."""

    def __init__(self, pin):
        self.ok = False
        try:
            import digitalio
            import neopixel_write
            self._write = neopixel_write.neopixel_write
            self._pin = digitalio.DigitalInOut(pin)
            self._pin.direction = digitalio.Direction.OUTPUT
            self._last = None
            self.ok = True
        except Exception as exc:  # noqa: BLE001 - LED is cosmetic
            print("note: on-board LED unavailable:", exc)

    def show(self, r, g, b):
        if self.ok and (r, g, b) != self._last:
            self._write(self._pin, bytearray((g, r, b)))
            self._last = (r, g, b)


def halt(pixel, message):
    """Configuration problem: explain it on the console forever, blink purple."""
    while True:
        print(message)
        for _ in range(4):
            pixel.show(16, 0, 16)
            time.sleep(0.25)
            pixel.show(0, 0, 0)
            time.sleep(0.25)


pixel = StatusPixel(STATUS_LED_PIN)
my_mac = bytes(wifi.radio.mac_address)
print()
print("=" * 60)
print("ROBO-PIG  PIG BOARD   radio link bench firmware")
print("This board's MAC address:", link.format_mac(my_mac))
print("LEG MOTION ON: the handset drives the legs (Stop / lost link = legs freeze)" if MOTION else
      "MOTION OUTPUTS DISABLED (set ROBOPIG_MOTION = \"on\" in settings.toml to drive the legs)")
print("=" * 60)

try:
    pig_mac, handset_mac, encrypt, pmk, lmk = link.pairing_from(pair_config)
except ValueError as exc:
    halt(pixel, "NOT PAIRED: {}. This board's MAC is {} - put it in PIG_MAC.".format(
        exc, link.format_mac(my_mac)))

if my_mac != pig_mac:
    halt(pixel, "WRONG BOARD: this is {}, but pair_config.py says the pig is {}. "
                "Is the handset code on this board, or are the MACs swapped?".format(
                    link.format_mac(my_mac), link.format_mac(pig_mac)))

radio = espnow.ESPNow()
if encrypt:
    radio.set_pmk(pmk)
    peer = espnow.Peer(mac=handset_mac, lmk=lmk, encrypted=True)
else:
    peer = espnow.Peer(mac=handset_mac)
radio.peers.append(peer)
print("Paired with handset", link.format_mac(handset_mac), "| encrypted:", encrypt)

# Touch: only after a real power-up (see the module docstring).
touch_in = None
touch = link.TouchDetector()

# Activity selection (no staff UI yet): ROBOPIG_ACTIVITY in settings.toml, "hello", "more" or "turns".
ACTIVITY = os.getenv("ROBOPIG_ACTIVITY") or "hello"
try:
    import behavior
    activity = behavior.Pig()
    activity.step(0, staff=ACTIVITY if ACTIVITY in behavior.Pig.activities else "hello")
    print("PIG  activity:", ACTIVITY, "(touch and switch ports give text cues; no sound or motion)")
except ImportError:
    activity = None
    print("note: behavior.py not on the board - activity cues off")
if supervisor.runtime.run_reason == supervisor.RunReason.STARTUP:
    # A soft reload while touchio has been active crashed this board (USB lost, once
    # CIRCUITPY wiped). So auto-reload is switched off BEFORE touch starts: copied files
    # are saved but only take effect after the next unplug/replug.
    supervisor.runtime.autoreload = False
    import touchio
    touch_in = touchio.TouchIn(TOUCH_PIN)
    print("Touch sensing ON (GPIO14). Keep hands off the pig for the first second.")
    print("Auto-reload is OFF: after copying files, unplug and replug the pig to run them.")
else:
    print("Touch sensing OFF until the pig is unplugged and plugged back in "
          "(started by {}, not a power-up).".format(supervisor.runtime.run_reason))

sensors = pig_sensors.SensorBus(
    lambda: busio.I2C(microcontroller.pin.GPIO9, microcontroller.pin.GPIO8, frequency=400_000))
next_sensor_ms = 0
next_sensor_print_ms = 0
last_sensor_note = None

safety = link.PigSafety(handset_mac)
if MOTION:
    import pig_legs
    import pig_motion_tables
    legs = pig_legs.Legs(pig_motion_tables, invert_y=os.getenv("ROBOPIG_INVERT_Y") == "1",
                         invert_x=os.getenv("ROBOPIG_INVERT_X") == "1")
    print("PIG  legs: channels", pig_motion_tables.CHANNELS, "| stand", pig_motion_tables.STAND_US,
          "| walk cycles", pig_motion_tables.MEDIUM_PERIOD, "/", pig_motion_tables.FAST_PERIOD, "s")
else:
    legs = link.DisabledLegs()
next_legs_try_ms = 0
last_legs_mode = None
boot_id = int.from_bytes(os.urandom(2), "little")
status_seq = 0
last_status_ms = -link.STATUS_PERIOD_MS
last_print_ms = -PRINT_PERIOD_MS
last_line_key = None
rssi = None
send_errors = 0
read_errors = 0

# ---- radio updates (ota.py): needs /ota_on so boot.py made the drive writable for this program
ota_fs = ota.BoardFS()
ota_rx = ota.Receiver(ota_fs)
ota_pending = ota.pending(ota_fs) is not None
ota_writable = ota.writable()
if ota_writable and ota_fs.exists("/usb_edit.txt"):
    # "python ota_push.py COMx usb_edit.txt" = give the drive back to USB editing (radio updates off)
    print("PIG  usb_edit.txt received: radio updates OFF, the drive is USB-writable after this restart")
    ota_fs.remove("/usb_edit.txt")
    ota_fs.remove("/ota_on")
    time.sleep(0.5)
    microcontroller.reset()
heard_handset = False
started_ok = False
program_start_ms = now_ms()
print("PIG  radio updates:", "ON" if ota_writable else "OFF (no /ota_on file, drive is USB-writable)",
      "| a fresh update is waiting for confirmation" if ota_pending else "")
print("PIG  watchdog:", "ON (8 s, set by the loader)" if microcontroller.watchdog.mode is not None else "off")

while True:
    try:
        microcontroller.watchdog.feed()
    except Exception:  # noqa: BLE001
        pass
    # 1. Take in everything the radio has received (bounded so the loop never starves).
    for _ in range(MAX_PACKETS_PER_LOOP):
        try:
            packet = radio.read()
        except (ValueError, RuntimeError):
            # Seen on the bench: "Invalid buffer" while the CIRCUITPY drive was being
            # written. Drop it; missing packets are already handled by the link timeout.
            read_errors += 1
            break
        if packet is None:
            break
        if ota.is_ota(packet.msg):
            if packet.mac is not None and bytes(packet.mac) == handset_mac:
                if touch_in is not None:  # touch sensing + flash writes froze the pig (Dec 9): pause touch
                    touch_in.deinit()
                    touch_in = None
                    print("PIG  update arriving: touch sensing paused until the next restart")
                reply = ota_rx.handle(packet.msg, stopped=safety.latched)
                if reply is not None:
                    try:
                        radio.send(reply, peer)
                    except Exception:  # noqa: BLE001
                        send_errors += 1
                if ota_rx.commit_requested:
                    print("PIG  update installed - restarting")
                    time.sleep(0.5)
                    microcontroller.reset()
            continue
        if safety.on_packet(now_ms(), packet.mac, packet.msg):
            rssi = packet.rssi

    # 2. Link watchdog: no valid packet for LINK_TIMEOUT_MS -> STOP (latched).
    now = now_ms()
    safety.update(now)
    fresh = safety.fresh(now)
    heard_handset = heard_handset or fresh
    if ota_pending and heard_handset and now - program_start_ms >= ota.CONFIRM_MS:
        try:
            ota.confirm(ota_fs)
            print("PIG  update confirmed: running fine and linked, keeping it")
        except Exception as exc:  # noqa: BLE001
            print("PIG  update confirm failed:", exc)
        ota_pending = False
    if not started_ok and now - program_start_ms >= 20000:
        started_ok = True  # tell the loader (code.py) this start worked: clear its bad-start counter
        try:
            microcontroller.nvm[0] = 0
        except Exception:  # noqa: BLE001
            pass
    walk = safety.walk_intent(now)

    # 3. Motion: the handset drives the legs (MOTION), otherwise a stub that moves nothing.
    if MOTION:
        if legs.pca is None and now >= next_legs_try_ms and sensors.i2c is not None                 and pig_sensors.PCA9685_ADDR in sensors.found:
            next_legs_try_ms = now + 2000
            try:
                legs.attach(sensors.i2c)
                _SAFE_PINS[0].value = False  # PCA9685 OE LOW: outputs allowed (no pulses until the first stand)
                print("PIG  legs: PCA9685 ready on channels", pig_motion_tables.CHANNELS)
            except Exception as exc:  # noqa: BLE001
                print("PIG  legs: PCA9685 start failed:", exc)
        mode = legs.update(now / 1000.0, not safety.latched, walk, safety.x, safety.y)
        if mode != last_legs_mode:
            print("PIG  legs:", mode, "" if legs.error is None else legs.error)
            last_legs_mode = mode
    else:
        legs.request(walk, safety.x, safety.y)

    for event in safety.pop_events():
        if MOTION and not safety.latched:
            print("PIG  request:", event, "->", "playing" if legs.request(event) else "ignored (busy, lying, or legs not standing yet)")
        else:
            print("PIG  request:", event, "-> ignored (motion off or STOPPED)")

    # 3b. Touch electrode.
    if touch_in is not None:
        touch.update(now, touch_in.raw_value)
        for event in touch.pop_events():
            print("PIG  touch:", event, "(delta={}, baseline={})".format(touch.delta, touch.baseline))
            if event == "touch" and MOTION:
                legs.head_shake()  # no sound any more: the pig answers a touch by shaking its head

    # 3b'. Activity core (software/behavior.py): touch and the children's switch ports give one
    # partner cue per press, with debounce and a quiet period. Runs whether or not the handset is
    # linked (tray mode works without it) and is NOT tied to the radio STOP latch. Text cues only.
    if activity is not None:
        port_closed = fresh and bool(safety.flags & (link.F_STAND | link.F_OINK | link.F_DANCE))
        try:
            cue = activity.step(now, touch=bool(touch.touched), switch=port_closed)
        except Exception as exc:  # noqa: BLE001 - never let the cue logic stop the pig loop
            print("PIG  activity error:", exc)
            activity = None
            cue = None
        if cue:
            print("PIG  activity[{}]: {} (from {})".format(ACTIVITY, cue[0], cue[1]))

    # 3c. Sensors (I2C scan / PCA9685 read-only check / IMU). Never raises.
    if now >= next_sensor_ms:
        sensors.poll(now)
        next_sensor_ms = now + SENSOR_PERIOD_MS
    if sensors.note != last_sensor_note:
        print("PIG  sensors:", sensors.note)
        if sensors.pca is not None:
            print("PIG  PCA9685 (read-only): MODE1=0x{:02X} {} prescale={} (~{} Hz)".format(
                sensors.pca["mode1"], "asleep, outputs inert" if sensors.pca["sleeping"] else "AWAKE",
                sensors.pca["prescale"], sensors.pca["pwm_hz"]))
        last_sensor_note = sensors.note
    if sensors.accel is not None and now >= next_sensor_print_ms:
        roll, pitch, mag = pig_sensors.tilt_deg(sensors.accel)
        print("PIG  imu: accel_g=({:+.2f},{:+.2f},{:+.2f}) |a|={:.2f} roll={:+.0f} pitch={:+.0f} "
              "gyro_dps=({:+.0f},{:+.0f},{:+.0f}) [sensor axes; body signs unverified]".format(
                  sensors.accel[0], sensors.accel[1], sensors.accel[2], mag, roll, pitch,
                  sensors.gyro[0], sensors.gyro[1], sensors.gyro[2]))
        next_sensor_print_ms = now + SENSOR_PRINT_MS

    # 4. Reply to the handset while the link is up.
    if fresh and now - last_status_ms >= link.STATUS_PERIOD_MS:
        status_seq += 1
        msg = link.encode_status(boot_id, status_seq, safety.last_seq or 0, safety.state(),
                                 safety.reason, safety.status_flags(now, legs.enabled) |
                                 (link.S_TOUCH if touch.touched else 0))
        try:
            radio.send(msg, peer)
        except Exception:  # noqa: BLE001 - a failed reply must never stop the loop
            send_errors += 1
        last_status_ms = now

    # 5. Serial echo: on any change, and at least every PRINT_PERIOD_MS.
    f = safety.flags
    line_key = (safety.state(), safety.reason, fresh, walk, f, safety.x // 10, safety.y // 10, touch.touched)
    if line_key != last_line_key or now - last_print_ms >= PRINT_PERIOD_MS:
        age = "-" if safety.last_rx_ms is None else str(now - safety.last_rx_ms) + "ms"
        print("PIG {:>8}ms {}({}) link={} age={} seq={} | stop={} reset={} joy_sw={} x={:+4d} y={:+4d} "
              "joy_fault={} | stand={} oink={} dance={} | walk_intent={} legs={} | rssi={} ok={} bad={}".format(
                  now, link.STATE_NAMES[safety.state()], link.REASON_NAMES[safety.reason],
                  "FRESH" if fresh else "LOST", age, safety.last_seq,
                  int(bool(f & link.F_STOP)), int(bool(f & link.F_RESET)), int(bool(f & link.F_JOY_SW)),
                  safety.x, safety.y, int(bool(f & link.F_JOY_FAULT)),
                  int(bool(f & link.F_STAND)), int(bool(f & link.F_OINK)), int(bool(f & link.F_DANCE)),
                  "YES" if walk else "no", legs.mode if MOTION else "DISABLED", rssi, safety.accepted, safety.rejected) +
              (" read_err={}".format(read_errors) if read_errors else "") +
              (" | touch=OFF(power-cycle to enable)" if touch_in is None else
               " | touch={} d={}".format("YES" if touch.touched else "no", touch.delta)))
        last_print_ms = now
        last_line_key = line_key

    # 6. On-board LED: red = STOPPED, green = READY, blue = READY and would walk.
    if safety.latched:
        pixel.show(24, 0, 0)
    elif walk:
        pixel.show(0, 0, 24)
    else:
        pixel.show(0, 24, 0)

    time.sleep(0.005)
