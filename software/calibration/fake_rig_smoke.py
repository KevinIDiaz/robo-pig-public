"""Run calibration/code.py on the PC against fake CircuitPython modules and a scripted dashboard.
Usage: python -I software/calibration/fake_rig_smoke.py"""
import sys, types, runpy, pathlib, io, contextlib
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
clock = {"ns": 0}
script = [(0, "SEL 0"), (100, "SPEED 300"), (200, "SET 1500"), (300, "SET 1800"), (2000, "SWEEP 1300 1700 1"), (9000, "STOP")]
pending = []
class Stop(Exception): pass
def sleep(s):
    clock["ns"] += int(s * 1e9)
    ms = clock["ns"] // 1_000_000
    while script and script[0][0] <= ms:
        pending.extend(script.pop(0)[1] + "\n")
    if ms % 250 < 10:
        pending.extend("PING\n")
    if ms > 10000:
        raise Stop
t = types.ModuleType("time"); t.sleep = sleep; t.monotonic_ns = lambda: clock["ns"]; sys.modules["time"] = t
sv = types.ModuleType("supervisor")
class RT:
    @property
    def serial_bytes_available(self): return len(pending)
sv.runtime = RT(); sys.modules["supervisor"] = sv
class Stdin:
    def read(self, n): return pending.pop(0)
sys.stdin = Stdin()
mc = types.ModuleType("microcontroller"); mc.pin = types.SimpleNamespace(GPIO4=4, GPIO5=5, GPIO7=7, GPIO8=8, GPIO9=9); sys.modules["microcontroller"] = mc
bu = types.ModuleType("busio"); bu.I2C = lambda scl, sda, frequency=0: object(); sys.modules["busio"] = bu
class DIO:
    def __init__(s, p): s.value = None
    def switch_to_output(s, value=False): s.value = value
dg = types.ModuleType("digitalio"); dg.DigitalInOut = DIO; sys.modules["digitalio"] = dg
writes = []
class Ch:
    def __init__(s, i): s.i = i
    @property
    def duty_cycle(s): return 0
    @duty_cycle.setter
    def duty_cycle(s, v): writes.append((s.i, v))
class PCA:
    def __init__(s, i2c): s.channels = [Ch(i) for i in range(16)]; s.frequency = 0
pm = types.ModuleType("adafruit_pca9685"); pm.PCA9685 = PCA; sys.modules["adafruit_pca9685"] = pm
out = io.StringIO()
try:
    with contextlib.redirect_stdout(out):
        runpy.run_path(str(HERE / "code.py"), run_name="__main__")
except Stop:
    pass
lines = out.getvalue().splitlines()
print("\n".join(l for l in lines if not l.startswith("POS")))
ch0 = [v for c, v in writes if c == 0 and v]
us = [v * 1_000_000 // (65535 * 50) for v in ch0]
print("ch0 pulses: first", us[:1], "min", min(us), "max", max(us), "last write", writes[-1])
print("largest step between writes (us):", max(abs(b - a) for a, b in zip(us, us[1:])))
