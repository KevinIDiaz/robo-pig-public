# Servo calibration rig (spare ESP32-S3 + PCA9685)

For finding each leg servo's safe back / forward limits and neutral, then test-sweeping between them.
This is NOT the pig firmware and runs only on the spare calibration board.

## Before powering servos
- 8 A UBEC jumper on **6.0 V**, checked with a meter (never 7.4 / 8.4 V).
- Servo power from the UBEC's own leads into the PCA9685 V+ terminal, **not** a Dupont jumper.
- PCA9685 VCC from the ESP32 **3V3**; nothing powers the servos from the ESP32 or USB.
- Legs free to move; hand near STOP and the UBEC rocker.

## Set up the board (once)
1. Calibration board on CircuitPython 10.x (same as the pig). Copy `code.py` and `calib_core.py` to CIRCUITPY,
   and `adafruit_pca9685`, `adafruit_bus_device`, `adafruit_register` into `CIRCUITPY/lib/`.
2. Pins: SDA GPIO8, SCL GPIO9, OE GPIO7 (edit the top of `code.py` if the rig is wired differently,
   or set `PIN_OE = None` if OE is not connected).
3. Close any serial monitor (Mu, Thonny, PuTTY): only one program can hold the port.

## Use
Double-click `Open Calibration.cmd` (opens http://127.0.0.1:8791/dashboard.html in Edge), press **Connect board**,
pick the board's COM port. Then follow the steps on the page. STOP button or the Space bar releases everything;
closing the page or unplugging USB does too (1 s heartbeat).

Results: "Save .json" → keep it here as `servo_calibration.json` for the gait work.

Safety logic (tested on the PC: `python -B -m unittest software.test_calibration`, `python -I software/calibration/fake_rig_smoke.py`):
one servo at a time, ramped moves (default ≈13°/s), pulses clamped to 500–2500 µs, release on lost heartbeat.
