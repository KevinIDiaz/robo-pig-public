"""Robo-Pig HANDSET board (YD-ESP32-S3, CircuitPython 10.x) - radio link bench firmware.

Copy to the handset board's CIRCUITPY drive together with robopig_link.py and
pair_config.py. See software/radio_link/SETUP_GUIDE.md for the wiring table.

What it does:
- reads the joystick, Stop button and the three switch ports
- sends a heartbeat command to its paired pig every 40 ms over ESP-NOW
- drives the three status lamps from the pig's replies
- prints what it sends and what the pig reports on the USB serial console

Reset after a STOP (Dec 9): with the stick centred, release the Stop button.
After power-up or a lost link: press and release Stop once.
"""

import os
import time

import analogio
import digitalio
import espnow
import microcontroller
import wifi

import robopig_link as link
import ota
import sys
import supervisor

try:
    import pair_config
except ImportError:
    pair_config = None

P = microcontroller.pin
# ---- Pin map (proposal SOFTWARE 2026-12-05; ADC1 for the joystick; avoids GPIO 0/3/45/46 and 26-37)
PIN_JOY_X = P.GPIO6  # KY-023 VRx  (ADC1 ch5; moved Dec 9). Joystick +5V pin goes to 3V3, NEVER 5V.
PIN_JOY_Y = P.GPIO7  # KY-023 VRy  (ADC1 ch6; moved Dec 9)
PIN_JOY_SW = P.GPIO4  # KY-023 SW   (to GND when pressed; internal pull-up)
PIN_STOP = P.GPIO5  # Stop NC contact; C to GND. HIGH (pressed OR broken wire) = STOP
PIN_DANCE = P.GPIO1  # 3.5 mm jack "Dance" (circle): tip here, sleeve to GND (Dec 9: jacks on the back pin row for reach)
PIN_OINK = P.GPIO2  # triangle jack sends "Oink" (Dec 10: its GPIO2 joint looks broken again)
PIN_STAND = P.GPIO42  # square jack sends "Stand/Lie" (lie down / stand up), Dec 10
PIN_LAMP_GREEN = P.GPIO11  # ready
PIN_LAMP_AMBER = P.GPIO12  # enabled (pig would be walking)
PIN_LAMP_RED = P.GPIO13  # unknown / stale link
STATUS_LED_PIN = P.GPIO48  # on-board RGB LED, mirrors the lamps for bench tests

PRINT_PERIOD_MS = 250


def now_ms():
    return time.monotonic_ns() // 1_000_000


def pulled_up_input(pin):
    io = digitalio.DigitalInOut(pin)
    io.direction = digitalio.Direction.INPUT
    io.pull = digitalio.Pull.UP
    return io


def output(pin):
    io = digitalio.DigitalInOut(pin)
    io.direction = digitalio.Direction.OUTPUT
    io.value = False
    return io


class StatusPixel:
    """On-board RGB LED. Optional: if it fails, the firmware carries on without it."""

    def __init__(self, pin):
        self.ok = False
        try:
            import neopixel_write
            self._write = neopixel_write.neopixel_write
            self._pin = output(pin)
            self._last = None
            self.ok = True
        except Exception as exc:  # noqa: BLE001 - LED is cosmetic
            print("note: on-board LED unavailable:", exc)

    def show(self, r, g, b):
        if self.ok and (r, g, b) != self._last:
            self._write(self._pin, bytearray((g, r, b)))
            self._last = (r, g, b)


def halt(pixel, message):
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
print("ROBO-PIG  HANDSET BOARD   radio link bench firmware")
print("This board's MAC address:", link.format_mac(my_mac))
print("=" * 60)

try:
    pig_mac, handset_mac, encrypt, pmk, lmk = link.pairing_from(pair_config)
except ValueError as exc:
    halt(pixel, "NOT PAIRED: {}. This board's MAC is {} - put it in HANDSET_MAC.".format(
        exc, link.format_mac(my_mac)))

if my_mac != handset_mac:
    halt(pixel, "WRONG BOARD: this is {}, but pair_config.py says the handset is {}. "
                "Is the pig code on this board, or are the MACs swapped?".format(
                    link.format_mac(my_mac), link.format_mac(handset_mac)))

# ---- Inputs and lamps
joy_x = analogio.AnalogIn(PIN_JOY_X)
joy_y = analogio.AnalogIn(PIN_JOY_Y)
joy_sw = pulled_up_input(PIN_JOY_SW)
stop_in = pulled_up_input(PIN_STOP)
stand_in = pulled_up_input(PIN_STAND)
oink_in = pulled_up_input(PIN_OINK)
dance_in = pulled_up_input(PIN_DANCE)
lamp_green = output(PIN_LAMP_GREEN)
lamp_amber = output(PIN_LAMP_AMBER)
lamp_red = output(PIN_LAMP_RED)
lamp_red.value = True  # unknown until the pig answers

# ---- Joystick centre: leave the stick alone while the board starts
print("Calibrating joystick centre - do not touch the stick...")
xs, ys = [], []
for _ in range(32):
    xs.append(joy_x.value)
    ys.append(joy_y.value)
    time.sleep(0.005)
cx, x_ok = link.calibrate_axis(xs)
cy, y_ok = link.calibrate_axis(ys)
calib_fault = not (x_ok and y_ok)
joy_fault = calib_fault
print("Joystick centre x={} y={} (spread x={} y={}) -> {}".format(
    cx, cy, max(xs) - min(xs), max(ys) - min(ys),
    "FAULT: stick ignored (not wired, wrong supply, or touched during start-up)" if calib_fault else "OK"))
joy_monitor = link.JoystickMonitor()  # runtime wiring check, see robopig_link.JoystickMonitor
probe = link.WiperProbe()  # loose VRx/VRy signal-wire check, see robopig_link.WiperProbe
next_probe_ms = 0
probe_axis = 0
reported_probe_fault = None


def probe_pin(pin, analog):
    """Release the axis' AnalogIn, read it after a pull-up and after a pull-down, give back a new AnalogIn."""
    analog.deinit()
    readings = []
    for pull in (digitalio.Pull.UP, digitalio.Pull.DOWN):
        d = digitalio.DigitalInOut(pin)
        d.switch_to_input(pull=pull)
        time.sleep(0.0005)
        d.deinit()
        a = analogio.AnalogIn(pin)
        readings.append(a.value)
        a.deinit()
    return readings[0], readings[1], analogio.AnalogIn(pin)


reported_monitor_fault = None
BURST = 5  # quick readings per axis per cycle (about 3 ms in total)

# ---- Radio
def start_radio(first=False):
    """Create the ESP-NOW link. Also used to recover (Dec 10): after a while on the bench the link
    went silent until the controller was restarted; now the controller restarts its radio by itself."""
    if not first:
        try:
            wifi.radio.enabled = False
            wifi.radio.enabled = True
        except Exception:  # noqa: BLE001
            pass
    r = espnow.ESPNow()
    try:  # Dec 9: lower transmit power = smaller current spikes, so AA batteries hold up (the pig is close by)
        wifi.radio.tx_power = 11
        if first:
            print("Radio transmit power:", wifi.radio.tx_power, "dBm")
    except Exception as exc:  # noqa: BLE001
        print("Radio transmit power unchanged:", exc)
    if encrypt:
        r.set_pmk(pmk)
        pr = espnow.Peer(mac=pig_mac, lmk=lmk, encrypted=True)
    else:
        pr = espnow.Peer(mac=pig_mac)
    r.peers.append(pr)
    return r, pr


radio, peer = start_radio(first=True)
RADIO_RESTART_MS = 4000  # no reply from the pig this long: restart the controller's radio
next_radio_restart_ms = 0
print("Paired with pig", link.format_mac(pig_mac), "| encrypted:", encrypt)

hl = link.HandsetLink(pig_mac, int.from_bytes(os.urandom(2), "little"))
gesture = link.StopReleaseReset()  # releasing Stop clears STOP (Dec 9)
STICK_MODE = os.getenv("ROBOPIG_STICK_MODE") or "direction"  # settings.toml: "direction" or "any"
shaper = link.StickShaper(link.stick_profile(STICK_MODE))  # gentle settings for everyone (Dec 6)
print("Joystick mode:", "any direction = forward (cause and effect)" if STICK_MODE == "any" else "directional")
send_errors = 0
next_send_ms = now_ms()
last_print_ms = -PRINT_PERIOD_MS
last_key = None
serial_buf = ""
bridge_seen_ms = 0
bridge = False  # radio-update bridge (PC -> this board over USB -> pig): drive commands paused
stand_filter, oink_filter, dance_filter = link.PressFilter(), link.PressFilter(), link.PressFilter()

while True:
    now = now_ms()
    # 0. Radio-update bridge: lines from the PC on the USB serial console (software/radio_link/ota_push.py)
    # Never block here (Dec 10): readline() waited forever when a program on the laptop sent a few bytes
    # without a newline (port probes), which froze the controller and dropped the link after a while.
    line = None
    n = supervisor.runtime.serial_bytes_available
    if n:
        serial_buf += sys.stdin.read(n)
        if len(serial_buf) > 4096:
            serial_buf = serial_buf[-4096:]
        if "\n" in serial_buf or "\r" in serial_buf:
            cut = max(serial_buf.rfind("\n"), serial_buf.rfind("\r"))
            lines = serial_buf[:cut].replace("\r", "\n").split("\n")
            serial_buf = serial_buf[cut + 1:]
            for x in lines:  # keep the last non-empty line (CircuitPython's next() has no default)
                if x.strip():
                    line = x.strip()
    if line is not None:
        bridge_seen_ms = now
        if line == "OTA ON":
            bridge = True
            print("OTA-READY bridge on: drive commands paused, the pig will STOP")
        elif line == "OTA OFF":
            bridge = False
            print("OTA-OFF bridge off: press and release Stop to clear the pig's STOP")
        elif line.startswith("OTA ") and bridge:
            try:
                res = ota.send_wait(radio, peer, pig_mac, bytes.fromhex(line[4:]), now_ms, time.sleep)
            except Exception as exc:  # noqa: BLE001
                res = (ota.ERR_STATE, "bad line: " + str(exc))
            if res is None:
                print("OTA-FAIL no answer from the pig")
            else:
                print("OTA-ACK", ota.STATUS_NAMES.get(res[0], res[0]), res[1])
    if bridge and now - bridge_seen_ms > 60000:
        bridge = False  # the laptop went quiet mid-update: never leave the pig without its driver
        print("OTA-OFF bridge timed out after 60 s without a line")
    if bridge:
        lamp_green.value = False
        lamp_amber.value = True
        lamp_red.value = False
        time.sleep(0.005)
        continue

    # 1. Pig replies
    for _ in range(20):
        try:
            packet = radio.read()
        except (ValueError, RuntimeError):
            break  # garbled read (seen during flash writes): drop it, the next status will come
        if packet is None:
            break
        hl.on_packet(now, packet.mac, packet.msg)

    # 2. Read the controls (all switches are active-low; Stop is fail-safe HIGH)
    stop = stop_in.value  # HIGH = pressed or wire broken = STOP
    sw = not joy_sw.value
    stand = stand_filter.update(now, not stand_in.value)  # jacks: ignore blips under 50 ms (plug in/out)
    oink = oink_filter.update(now, not oink_in.value)
    dance = dance_filter.update(now, not dance_in.value)
    if not calib_fault and now >= next_probe_ms:
        if probe_axis == 0:
            up, down, joy_x = probe_pin(PIN_JOY_X, joy_x)
            probe.check("x", up, down)
        else:
            up, down, joy_y = probe_pin(PIN_JOY_Y, joy_y)
            probe.check("y", up, down)
        probe_axis ^= 1
        next_probe_ms = now + link.PROBE_PERIOD_MS
    if probe.fault is not None and reported_probe_fault is None:
        reported_probe_fault = probe.fault
        print("JOYSTICK FAULT (signal): the {} wire (VR{}) is loose - stick ignored until the handset restarts".format(
            probe.fault.upper(), probe.fault))
    raw_x, raw_y, suspect = joy_monitor.check([joy_x.value for _ in range(BURST)],
                                              [joy_y.value for _ in range(BURST)])
    if joy_monitor.fault is not None and reported_monitor_fault is None:
        reported_monitor_fault = joy_monitor.fault
        print("JOYSTICK FAULT ({}): {} - stick ignored until the handset restarts".format(
            joy_monitor.fault,
            "both axes at the same end: joystick 3V3 or GND wire loose" if joy_monitor.fault == "supply"
            else "readings jumping: loose or bad joystick wire"))
    joy_fault = calib_fault or joy_monitor.fault is not None or probe.fault is not None
    if joy_fault or suspect or probe.any_suspect():
        x = y = 0  # never trust a suspect reading: send a centred stick
    else:
        x = link.scale_axis(raw_x, cx)
        y = link.scale_axis(raw_y, cy)
    centered = abs(x) <= link.CENTER and abs(y) <= link.CENTER  # reset uses the real stick position
    reset = gesture.update(now, stop, centered)
    x, y = shaper.update(now, x, y)  # gentle mode: firm push held 0.3 s, smooth start, 60 % top, instant stop
    flags = link.handset_flags(stop, reset, stand, oink, dance, sw, joy_fault)

    # 3. Heartbeat
    if now >= next_send_ms:
        try:
            radio.send(hl.next_cmd(flags, x, y), peer)
        except Exception:  # noqa: BLE001 - the pig treats missing packets as STOP
            send_errors += 1
        next_send_ms = now + link.SEND_PERIOD_MS

    # 4. Lamps (and the on-board LED mirrors them)
    green, amber, red = hl.lamps(now)
    lamp_green.value, lamp_amber.value, lamp_red.value = green, amber, red
    if red:
        pixel.show(24, 0, 0)
    elif amber:
        pixel.show(24, 10, 0)
    elif green:
        pixel.show(0, 24, 0)
    else:
        pixel.show(0, 0, 0)

    # 5. Serial echo
    key = (stop, reset, sw, stand, oink, dance, x // 10, y // 10, hl.pig_state, hl.pig_reason, red,
           hl.pig_flags & link.S_TOUCH)
    if key != last_key or now - last_print_ms >= PRINT_PERIOD_MS:
        if hl.stale(now) and now >= next_radio_restart_ms:
            next_radio_restart_ms = now + RADIO_RESTART_MS
            if now > RADIO_RESTART_MS * 2:
                try:
                    radio.deinit()
                except Exception:  # noqa: BLE001
                    pass
                radio, peer = start_radio()
                print("No reply from the pig: radio restarted")
        if hl.stale(now):
            pig = "pig=NO REPLY (red)"
        else:
            pig = "pig={}({}) walk_intent={} touch={} acked={}".format(
                link.STATE_NAMES[hl.pig_state], link.REASON_NAMES[hl.pig_reason],
                "YES" if hl.pig_flags & link.S_WALK else "no",
                "YES" if hl.pig_flags & link.S_TOUCH else "no", hl.pig_ack)
        print("HANDSET {:>8}ms sent={} | stop={} reset={} joy_sw={} x={:+4d} y={:+4d} joy_fault={} | "
              "stand={} oink={} dance={} | {} | lamps G{}A{}R{} | send_err={}".format(
                  now, hl.seq, int(stop), int(reset), int(sw), x, y, int(joy_fault),
                  int(stand), int(oink), int(dance), pig, int(green), int(amber), int(red), send_errors))
        last_print_ms = now
        last_key = key

    time.sleep(0.005)
