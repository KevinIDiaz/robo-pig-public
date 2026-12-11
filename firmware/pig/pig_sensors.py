"""Robo-Pig pig-board sensor bring-up: I2C scan, PCA9685 presence check, Modulino IMU.

READ-ONLY toward the servo driver: this module never writes to the PCA9685
(address 0x40). It only reads registers, so it cannot wake the PCA9685 or
produce a servo pulse. The leg outputs are also held off in hardware by
driving PCA9685 OE (GPIO7) HIGH in the pig's code.py.

The IMU (Arduino Modulino Movement, LSM6DSOX at 0x6A) is configured by writing
its own control registers (sample rate and range). That is a sensor setting,
not a motion output.

No CircuitPython libraries are needed: works on any object with the busio.I2C
methods try_lock / unlock / scan / writeto / writeto_then_readfrom, so the host
tests can use a fake bus.
"""

import math

PCA9685_ADDR = 0x40
PCA9685_ALLCALL = 0x70  # PCA9685 power-on "all call" address; shows up in scans too
LSM6DSOX_ADDR = 0x6A
LSM6DSOX_ALT_ADDR = 0x6B
LSM6DSOX_WHO_AM_I = 0x6C

# PCA9685 registers (read only here)
PCA_MODE1 = 0x00
PCA_MODE2 = 0x01
PCA_PRESCALE = 0xFE
PCA_MODE1_SLEEP = 0x10

# LSM6DSOX registers
REG_WHO_AM_I = 0x0F
REG_CTRL1_XL = 0x10
REG_CTRL2_G = 0x11
REG_CTRL3_C = 0x12
REG_STATUS = 0x1E
REG_OUTX_L_G = 0x22  # gyro X/Y/Z then accel X/Y/Z, 12 bytes, little-endian int16

CTRL1_XL_104HZ_2G = 0x40  # accel 104 Hz, +/-2 g
CTRL2_G_104HZ_250DPS = 0x40  # gyro 104 Hz, 250 dps
CTRL3_C_BDU_IFINC = 0x44  # block data update + register auto-increment
ACCEL_G_PER_LSB = 0.000061  # +/-2 g range
GYRO_DPS_PER_LSB = 0.00875  # 250 dps range


class BusLocked(Exception):
    pass


class _Locked:
    def __init__(self, i2c, tries=200):
        self.i2c, self.tries = i2c, tries

    def __enter__(self):
        for _ in range(self.tries):
            if self.i2c.try_lock():
                return self.i2c
        raise BusLocked("I2C bus busy")

    def __exit__(self, *exc):
        self.i2c.unlock()
        return False


def read_regs(i2c, addr, reg, n):
    buf = bytearray(n)
    with _Locked(i2c) as bus:
        bus.writeto_then_readfrom(addr, bytes([reg]), buf)
    return buf


def write_reg(i2c, addr, reg, value):
    if addr in (PCA9685_ADDR, PCA9685_ALLCALL):
        raise RuntimeError("refusing to write to the PCA9685: outputs are disabled")
    with _Locked(i2c) as bus:
        bus.writeto(addr, bytes([reg, value & 0xFF]))


def scan(i2c):
    with _Locked(i2c) as bus:
        return sorted(bus.scan())


def int16(lo, hi):
    v = lo | (hi << 8)
    return v - 65536 if v >= 32768 else v


def describe_scan(found):
    names = {PCA9685_ADDR: "PCA9685 servo driver", PCA9685_ALLCALL: "PCA9685 all-call",
             LSM6DSOX_ADDR: "Modulino Movement IMU", LSM6DSOX_ALT_ADDR: "IMU (alt address)"}
    if not found:
        return "nothing answered"
    return ", ".join("0x{:02X} {}".format(a, names.get(a, "unknown")) for a in found)


def pca9685_check(i2c):
    """Read-only. -> dict with mode1, mode2, prescale, sleeping, pwm_hz (estimate)."""
    mode = read_regs(i2c, PCA9685_ADDR, PCA_MODE1, 2)
    pre = read_regs(i2c, PCA9685_ADDR, PCA_PRESCALE, 1)[0]
    return {
        "mode1": mode[0],
        "mode2": mode[1],
        "prescale": pre,
        "sleeping": bool(mode[0] & PCA_MODE1_SLEEP),
        "pwm_hz": round(25_000_000 / (4096 * (pre + 1))),
    }


class LibraryIMU:
    """LSM6DSOX through the Adafruit library (adafruit_lsm6ds), used on the board."""

    def __init__(self, i2c, addr=LSM6DSOX_ADDR):
        from adafruit_lsm6ds.lsm6dsox import LSM6DSOX  # pylint: disable=import-outside-toplevel
        self.dev = LSM6DSOX(i2c, address=addr)

    def read(self):
        ax, ay, az = self.dev.acceleration  # m/s^2
        gx, gy, gz = self.dev.gyro  # rad/s
        return (ax / 9.80665, ay / 9.80665, az / 9.80665), (
            math.degrees(gx), math.degrees(gy), math.degrees(gz))


def make_imu(i2c, addr):
    """Prefer the Adafruit library; fall back to the built-in minimal reader."""
    try:
        return LibraryIMU(i2c, addr), "adafruit_lsm6ds"
    except ImportError:
        return IMU(i2c, addr), "built-in reader"


class IMU:
    """Minimal LSM6DSOX reader (Modulino Movement). Fallback when the library is missing."""

    def __init__(self, i2c, addr=LSM6DSOX_ADDR):
        self.i2c, self.addr = i2c, addr
        who = read_regs(i2c, addr, REG_WHO_AM_I, 1)[0]
        if who != LSM6DSOX_WHO_AM_I:
            raise ValueError("WHO_AM_I is 0x{:02X}, expected 0x6C (LSM6DSOX)".format(who))
        write_reg(i2c, addr, REG_CTRL3_C, CTRL3_C_BDU_IFINC)
        write_reg(i2c, addr, REG_CTRL1_XL, CTRL1_XL_104HZ_2G)
        write_reg(i2c, addr, REG_CTRL2_G, CTRL2_G_104HZ_250DPS)

    def read(self):
        """-> (accel_g (x,y,z), gyro_dps (x,y,z)) in the SENSOR's axes."""
        b = read_regs(self.i2c, self.addr, REG_OUTX_L_G, 12)
        g = tuple(int16(b[i], b[i + 1]) * GYRO_DPS_PER_LSB for i in (0, 2, 4))
        a = tuple(int16(b[i], b[i + 1]) * ACCEL_G_PER_LSB for i in (6, 8, 10))
        return a, g


def tilt_deg(accel):
    """Sensor-frame roll and pitch from gravity, in degrees. -> (roll, pitch, |a| in g).
    The board-to-body axis signs are NOT verified yet (photograph the axis arrows at install)."""
    ax, ay, az = accel
    roll = math.degrees(math.atan2(ay, az))
    pitch = math.degrees(math.atan2(-ax, math.sqrt(ay * ay + az * az)))
    return roll, pitch, math.sqrt(ax * ax + ay * ay + az * az)


class SensorBus:
    """Owns the bring-up state so code.py stays simple. Never raises from poll()."""

    RETRY_MS = 5000

    def __init__(self, make_i2c):
        self.make_i2c = make_i2c  # callable -> busio.I2C (raises if no pull-ups)
        self.i2c = None
        self.imu = None
        self.found = []
        self.pca = None
        self.note = "not started"
        self.next_try = 0
        self.accel = None
        self.gyro = None

    def poll(self, now):
        """Call every loop. (Re)connects every RETRY_MS while something is missing."""
        if self.imu is not None:
            try:
                self.accel, self.gyro = self.imu.read()
            except Exception as exc:  # noqa: BLE001 - a loose Qwiic plug must not stop the pig
                self.note = "IMU read failed: {}".format(exc)
                self.imu = None
                self.accel = self.gyro = None
            return
        if now < self.next_try:
            return
        self.next_try = now + self.RETRY_MS
        try:
            if self.i2c is None:
                self.i2c = self.make_i2c()
            self.found = scan(self.i2c)
            self.pca = pca9685_check(self.i2c) if PCA9685_ADDR in self.found else None
            addr = LSM6DSOX_ADDR if LSM6DSOX_ADDR in self.found else (
                LSM6DSOX_ALT_ADDR if LSM6DSOX_ALT_ADDR in self.found else None)
            self.imu = None
            self.note = "I2C: " + describe_scan(self.found)
            if addr is not None:
                self.imu, how = make_imu(self.i2c, addr)
                self.note += " | IMU via " + how
        except Exception as exc:  # noqa: BLE001
            self.note = "I2C not available: {}".format(exc)
            if self.i2c is not None and not self.found:
                try:
                    self.i2c.deinit()
                except Exception:  # noqa: BLE001
                    pass
                self.i2c = None
