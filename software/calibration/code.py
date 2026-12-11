"""Robo-Pig SERVO CALIBRATION firmware (spare ESP32-S3, CircuitPython 10.x). NOT the pig firmware.

Copy to the calibration board's CIRCUITPY drive with calib_core.py and these libraries in lib/:
adafruit_pca9685, adafruit_bus_device, adafruit_register (CircuitPython bundle 10.x).
Then open software/calibration/dashboard.html (Open Calibration.cmd) in Chrome or Edge and press Connect.

Safety built in (see calib_core.py): nothing moves until the dashboard says so; one servo at a
time; every move ramped (default about 13 deg/s); pulses clamped to 500-2500 us; if the dashboard
stops sending its heartbeat for 1 s, every servo is released (limp).
Servo power comes ONLY from the 8 A UBEC at 6.0 V (metered), never from this board.
"""

import sys
import time

import busio
import digitalio
import microcontroller
import supervisor

import calib_core

# ---- Wiring of the calibration rig: the same pins as the pig (SDA GPIO8, SCL GPIO9, OE GPIO7).
# Change here if your rig is wired differently; set PIN_OE = None if the PCA9685 OE pin is not connected.
PIN_SDA = microcontroller.pin.GPIO8
PIN_SCL = microcontroller.pin.GPIO9
PIN_OE = microcontroller.pin.GPIO7
PWM_FREQ = 50

oe = None
if PIN_OE is not None:
    oe = digitalio.DigitalInOut(PIN_OE)
    oe.switch_to_output(value=True)  # outputs OFF until a servo is commanded


def now_ms():
    return time.monotonic_ns() // 1_000_000


def say(line):
    print(line)


i2c = busio.I2C(PIN_SCL, PIN_SDA, frequency=400000)
try:
    from adafruit_pca9685 import PCA9685
    pca = PCA9685(i2c)
    pca.frequency = PWM_FREQ
except Exception as exc:  # noqa: BLE001
    while True:
        say("ERR PCA9685 not found on the I2C pins set at the top of code.py: {}".format(exc))
        time.sleep(2)

for ch in range(16):
    pca.channels[ch].duty_cycle = 0
cal = calib_core.Calibrator()

# ---- Optional IMU (Modulino Movement / LSM6DSOX at 0x6A or 0x6B on the same I2C bus) for the guard
imu = None
imu_addr = None
try:
    import struct
    from adafruit_bus_device.i2c_device import I2CDevice
    for addr in (0x6A, 0x6B):
        try:
            dev = I2CDevice(i2c, addr)
            buf = bytearray(1)
            with dev:
                dev.write_then_readinto(bytes([0x0F]), buf)  # WHO_AM_I
            if buf[0] == 0x6C:
                imu_addr = addr
                with dev:
                    dev.write(bytes([0x12, 0x44]))  # CTRL3_C: block data update, auto-increment
                    dev.write(bytes([0x10, 0x48]))  # CTRL1_XL: accel 104 Hz, +/-4 g
                    dev.write(bytes([0x11, 0x40]))  # CTRL2_G: gyro 104 Hz, 250 dps
                imu = dev
                break
        except (OSError, ValueError):
            pass
except ImportError:
    pass
IMU_BUF = bytearray(12)


def read_accel():
    """Accel (g) and gyro (deg/s): 12 bytes from OUTX_L_G (gyro x,y,z then accel x,y,z)."""
    with imu:
        imu.write_then_readinto(bytes([0x22]), IMU_BUF)
    gx, gy, gz, x, y, z = struct.unpack("<hhhhhh", IMU_BUF)
    k, kg = 0.000122, 0.00875  # g per LSB at +/-4 g, deg/s per LSB at 250 dps
    return x * k, y * k, z * k, gx * kg, gy * kg, gz * kg


if imu is not None:
    cal.info = "IMU: LSM6DSOX found at 0x{:02X} on SDA4/SCL5".format(imu_addr)
say("OK READY calibration rig: PCA9685 found, all servos released")
say(cal.info)

buf = ""
next_pos_ms = 0
next_imu_ms = 0
next_check_ms = 0
next_err_ms = 0
pending = {}  # channel -> us still to write (kept when an I2C write fails)


def complain(now, text):
    global next_err_ms
    if now >= next_err_ms:  # at most one error line a second
        say(text)
        next_err_ms = now + 1000


while True:
    now = now_ms()
    try:
        while supervisor.runtime.serial_bytes_available:
            c = sys.stdin.read(1)
            if c in "\r\n":
                if buf:
                    try:
                        for reply in cal.handle(buf, now):
                            say(reply)
                    except Exception as exc:  # noqa: BLE001  never let one bad line stop the rig
                        say("ERR command failed: {}".format(exc))
                buf = ""
            elif len(buf) < 200:  # a POSE line for 8 channels is about 70 characters
                buf += c
        if imu is not None:
            try:
                for line in cal.imu(now, *read_accel()):
                    say(line)
            except OSError:
                pass
            if now >= next_imu_ms:
                say("IMU {:.1f} {:.2f} {} {:.2f}".format(cal.guard.last_tilt, cal.guard.last_mag, "A" if cal.guard.armed else "-", cal.guard.yaw))
                next_imu_ms = now + 100
        out, lines = cal.tick(now)
        for line in lines:
            say(line)
        pending.update(out)
        for ch in list(pending):
            us = pending[ch]
            try:
                pca.channels[ch].duty_cycle = 0 if us <= 0 else int(us * 65535 * PWM_FREQ // 1_000_000)
                del pending[ch]
            except OSError:
                complain(now, "ERR I2C write to PCA9685 failed (power dip or loose wire?); retrying")
                break
        if now >= next_check_ms:  # a PCA9685 that reset (power dip) wakes up asleep: restart it
            next_check_ms = now + 500
            try:
                if pca.mode1_reg & 0x10:
                    pca.frequency = PWM_FREQ
                    say("ERR PCA9685 had reset (power dip?); restarted it")
                    for ch, pt in cal.multi.items():
                        pending[ch] = int(pt[0])
                    if cal.active is not None and cal.pos is not None:
                        pending[cal.active] = int(cal.pos)
            except OSError:
                complain(now, "ERR PCA9685 not answering on I2C (power dip or loose wire?)")
        if oe is not None:
            oe.value = not cal.holding()  # HIGH (off) whenever no servo is held
        if cal.pos is not None and now >= next_pos_ms:
            say("POS {} {}".format(cal.active, int(cal.pos)))
            next_pos_ms = now + 100
        elif cal.multi and now >= next_pos_ms:
            say("POSES " + " ".join("{}:{}".format(c, int(p[0])) for c, p in cal.multi.items()))
            next_pos_ms = now + 200
    except Exception as exc:  # noqa: BLE001  report and keep running instead of dropping to the REPL
        complain(now, "ERR loop: {}".format(exc))
    time.sleep(0.01)
