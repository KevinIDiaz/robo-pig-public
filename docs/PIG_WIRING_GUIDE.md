# Robo-Pig pig: electronics and wiring guide (as built, Dec 2026)

This covers everything electrical inside the pig: power from the wall, the two converters, the ESP32 board, the PCA9685 servo board, the nine servos and the touch spot. Where the parts physically mount, and how the body goes together, is covered by the pig assembly instructions (see the main README).

Figures: [`images/pig_power.png`](images/pig_power.png) and [`images/pig_signals_and_servo_channels.png`](images/pig_signals_and_servo_channels.png).

**Safety rules**

1. **Meter the leg converter at 6.0 V before any servo is plugged in.** Its jumper also offers 7.4 and 8.4 V, which damage MG996R servos.
2. **Never connect the pig board's USB while the tether is plugged in.**
3. Power the legs for the first time with the pig **lifted off the table** (legs free), a hand on the leg-power switch.
4. An adult supervises all walking. Hands off the legs while they move.

---

## 1. Parts

| Qty | Part | Notes |
| ---: | --- | --- |
| 1 | YD-ESP32-S3 N16R8 board | The pig's brain. A screw-terminal breakout board under it makes the power wiring easier. |
| 1 | PCA9685 16-channel servo board (Adafruit 815 layout or clone) | I2C address 0x40 |
| 8 | MG996R servos | Legs: a hip and a knee on each leg |
| 1 | MS60 small servo | Head turn |
| 1 | Nuofany UBEC-8A (6 to 36 V in; 5.2 / 6.0 / 7.4 / 8.4 V out; 8 A continuous, 16 A peak; two output pairs; built-in rocker switch) | Leg and head supply, **jumper on 6.0 V** |
| 1 | 5 V 5 A UBEC (5.5 to 35 V in) | ESP32 supply |
| 1 | 12 V 6 A wall adapter, Class 2 (ETL listed), 5.5 × 2.1 mm plug, supplied with a 5.5 × 2.1 mm screw-terminal female jack (BTF-LIGHTING) | The jack goes in the pig |
| 1 | 4.6 m (15 ft) 18 AWG 5.5 × 2.1 mm extension, male to female | The tether |
| 1 | Inline blade-fuse holder + 7.5 A blade fuse | In the + lead right after the jack |
| 1 | Switched power strip | At the wall: the adult's master OFF |
| | 18 AWG wire (jack, fuse, converter inputs), 22 AWG (5 V to the ESP32), jumper wire (signals) | |
| | Servo extension leads (300 mm) where a servo lead is too short | |
| | Conductive PLA touch spot (on the pig's back) + one wire, copper tape, hot glue | |

Not fitted in this version (the design and the firmware have places for them): MAX98357A amplifier and speaker, Modulino IMU (tilt sensor).

---

## 2. Power (figure `pig_power.png`)

```
Wall outlet ─ power strip (adult master OFF)
  └─ 12 V 6 A adapter ─ 4.6 m tether ─ screw-terminal jack in the pig
       └─ + through a 7.5 A blade fuse, then split to both converters:
            ├─ 5 V 5 A UBEC ─────────────── ESP32 board 5V and GND
            └─ UBEC-8A at 6.0 V (its rocker = LEG POWER)
                 ├─ OUT pair 1 ─ PCA9685 V+ / GND screw terminal
                 └─ OUT pair 2 ─ PCA9685 channel 0 header (V+ and GND pins only)
```

1. **Jack:** + and − to the screw terminals of the female jack that came with the adapter. Tie the tether to the pig's body near the jack (strain relief) so a pull on the cable never pulls on the terminals.
2. **Fuse:** in the + lead, as close to the jack as possible.
3. **Split** the fused + and the − to both converters' inputs (18 AWG).
4. **5 V UBEC:** cut off its servo-style output plug, strip the red and black leads and screw (or solder) them to the ESP32's **5V** and **GND**.
5. **UBEC-8A:** set its jumper to **6.0 V** and **meter its output** with nothing connected. Its rocker switch is the **LEG POWER** switch: OFF = legs and head unpowered, the ESP32 stays on. Mount it so the switch can be reached without opening the pig.
6. **Feed the servo board from both ends.** Eight MG996Rs can draw about 11 A in short peaks, which is too much for the board's input terminal and thin traces alone.
   - **OUT pair 1:** cut off the plug, strip, screw into the PCA9685's **V+ / GND** terminal block.
   - **OUT pair 2:** plug straight onto the **channel 0** servo header: red on the middle (V+) pin, black on the GND pin at the board edge, the signal pin empty. This path skips the board's reverse-polarity protection, so **check the plug's orientation with a meter before powering it**.
   - Keep both output leads short (under 15 cm) and about the same length.
7. All grounds are common: jack −, both converters' −, the ESP32 GND and the PCA9685 GND. Servo current returns through the UBEC-8A leads, never through the ESP32.

**Rough current budget** (from datasheets, not measured): 6 V rail about 5 A while walking, 11 A peaks; 5 V rail under 1 A; 12 V input about 3 A walking, 7 A peaks (the 6 A adapter sags briefly but both converters keep regulating). The tether drops about 1 V while walking, so about 11 V reaches the pig.

**Cutoffs:** power strip (everything) · unplugging the tether (everything) · UBEC-8A rocker (legs and head). The controller's Stop button is a software stop: it freezes the legs but does not cut their power.

---

## 3. Signals (figure `pig_signals_and_servo_channels.png`)

### 3a. ESP32 to PCA9685 control header

| PCA9685 pin | ESP32 pin | Note |
| --- | --- | --- |
| VCC | **3V3** | Never 5V: the board's I2C pull-ups go to VCC |
| GND | GND | |
| SDA | GPIO8 | |
| SCL | GPIO9 | |
| OE | GPIO7 | The firmware holds it HIGH (all servo outputs off) from power-up until it is ready. After that, STOP **freezes** the legs where they are (still powered); only LEG POWER OFF makes them limp. |
| V+ (on the control header) | nothing | Servo power comes in on the terminal block and channel 0 |

### 3b. Servo channels

Servo plugs: **brown** on the GND row (the board edge), **red** on V+, **orange** on the signal row.

| Channel | Servo |
| --- | --- |
| 0 | power feed (UBEC-8A OUT pair 2, no servo) |
| 1 | front-left hip |
| 2 | front-left knee |
| 3 | rear-left hip |
| 4 | rear-left knee |
| 5 | front-right hip |
| 6 | front-right knee |
| 7 | rear-right hip |
| 8 | rear-right knee |
| 9 | head (MS60) |
| 10 to 15 | empty |

Label each servo lead with its joint name before you route it: "left" and "right" are the pig's own left and right, seen from behind it.

### 3c. Touch spot

One wire from **GPIO14** to the conductive-PLA spot on the pig's **back**. Strip the end, lay it flat on the conductive PLA, tape it down with copper tape, then cover the joint with hot glue: this insulates it and holds it to the printed piece. Keep the wire away from the leg servo leads. When the spot is touched, the pig looks left and right and does a small wiggle (and a slow body sway when standing). The touch thresholds live in `touch.txt` on the pig; see the main README.

---

## 4. Servo calibration values (our pig)

Every servo is slightly different, so each joint's safe range was measured on the calibration rig (see [`software/calibration/`](../software/calibration/)). Pulse widths in microseconds (µs). "Back" moves the hoof backward, "fwd" moves it forward. "Zero" is the pulse the software computes for the CAD neutral pose (knee about 20 mm behind the hip, hoof under the hip axis): it puts the measured limits on the CAD stops (hip −38° to +28°, knee −28° to +28°).

| Joint | Channel | Back limit (µs) | Forward limit (µs) | Zero (µs) |
| --- | ---: | ---: | ---: | ---: |
| FL hip | 1 | 2037 | 1070 | 1609 |
| FL knee | 2 | 1816 | 1096 | 1456 |
| FR hip | 5 | 1040 | 1980 | 1454 |
| FR knee | 6 | 1184 | 1920 | 1552 |
| RL hip | 3 | 1744 | 951 | 1403 |
| RL knee | 4 | 1930 | 1179 | 1554 |
| RR hip | 7 | 1219 | 2051 | 1579 |
| RR knee | 8 | 1162 | 1900 | 1531 |

Head (channel 9): left end 2300 µs, right end 1070 µs, centre 1640 µs. (We first used 1670 µs, but our head servo buzzed there: a worn spot inside the servo. 1640 µs is quiet.)

**Your servos will differ, and these numbers only fit our pig.** Before the legs are powered on the pig:

1. **Fitting the horns:** centre each servo at 1500 µs (calibration rig, one servo at a time), then fit the leg on the spline that puts it closest to the neutral pose. A few degrees off is fine: calibration absorbs it.
2. **Measure** each joint's back and forward limits on the calibration rig and save `servo_calibration.json`.
3. **Regenerate** the pig's motion tables from your file (`software/sim/make_installed_tables.py`, see the main README) and load the new `pig_motion_tables.py`. Our tables on your servos can drive joints past their limits.
4. If the pig then stands slightly crooked, the quickest fix is a **trim**: a small text file `trim.txt` on the pig that adds a few µs to one joint (about 11 µs per degree), and it can be sent over the radio without a restart. See "Fine-tuning" in the main README. Our final trims are in `firmware/pig/our_pig_settings/trim.txt`.

**Our build's quirk:** after reassembly we found the two right-side legs plugged in swapped (front-right servos on channels 7/8, rear-right on 5/6). Instead of opening the pig, we fixed it in software with `channels.txt` (also in `our_pig_settings/`). If you plug your servos in as the table above says, you do not need that file.

---

## 5. First power-up order

1. Leg power (UBEC-8A rocker) **OFF**. Tether unplugged. Servos unplugged.
2. Meter the UBEC-8A output: 6.0 V. Meter the 5 V UBEC: 5 V.
3. Plug in the tether: the ESP32 starts (its LED lights). With the controller on and paired, the controller shows green blinking (pig in STOP).
4. Plug in the servos, pig lifted off the table, legs free.
5. Leg power **ON**. Then press and release Stop on the controller (stick centred): the legs move to their standing pose. Always in this order: servos powered while the pig is still in STOP, then release STOP.
6. Only then put the pig on the floor.

---

## 6. Checklist

- [ ] UBEC-8A jumper on 6.0 V, metered
- [ ] 7.5 A fuse in the + lead
- [ ] PCA9685 VCC on 3V3
- [ ] Servo board fed at the V+ terminal **and** channel 0
- [ ] Servos on channels 1 to 8 in the order above, head on 9
- [ ] Tether strain relief fitted
- [ ] Leg power switch reachable from outside
- [ ] USB never connected while the tether is plugged in
