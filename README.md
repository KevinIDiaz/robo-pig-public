# Robo-Pig 🐷

**A walking, dancing robot pig with an accessible controller, built so students with complex and multiple disabilities can make something big happen with one press.**

![Simulated Robo-Pig standing](docs/images/sim_neutral_pose.png)

Robo-Pig has two parts that talk over radio:

- **The pig.** A 3D-printed four-legged pig with eight leg servos (a hip and a knee per leg) and a head servo, driven by an ESP32-S3 board running CircuitPython. It is **tethered** to a wall adapter, so there is no battery inside a toy that children touch.
- **The controller.** A flat console that sits on a wheelchair or activity-chair tray. It has a big joystick that takes swappable grips, a large red Stop button, three status lamps, and three 3.5 mm ports where a student's own accessibility switches plug in. It runs on 3 AA batteries.

Push the joystick and the pig walks. Press a switch and it dances, wiggles, or lies down. Pet its back and it looks around. Let go and it stops.

This repository has **everything you need to build your own**: the code for both boards, the controller's 3D print files, wiring diagrams, a parts list, the calibration tools, and a physics simulation. This README walks you through it from start to finish. You do not need to be a programmer.

---

## Contents

1. [What's in this repository](#1-whats-in-this-repository)
2. [Before you start: time, cost, skills, tools](#2-before-you-start)
3. [Parts](#3-parts)
4. [How it works (the short version)](#4-how-it-works)
5. [Step 1: Print the parts](#step-1-print-the-parts)
6. [Step 2: Build and wire the controller](#step-2-build-and-wire-the-controller)
7. [Step 3: Wire the pig](#step-3-wire-the-pig)
8. [Step 4: Put CircuitPython on both boards](#step-4-put-circuitpython-on-both-boards)
9. [Step 5: Copy the code onto the boards](#step-5-copy-the-code-onto-the-boards)
10. [Step 6: Pair the two boards](#step-6-pair-the-two-boards)
11. [Step 7: Bench test (no servo power yet)](#step-7-bench-test-no-servo-power-yet)
12. [Step 8: Calibrate your servos and make your motion tables](#step-8-calibrate-your-servos-and-make-your-motion-tables)
13. [Step 9: First power-up with the legs](#step-9-first-power-up-with-the-legs)
14. [Step 10: Fine-tune (trims, head, touch)](#step-10-fine-tune-trims-head-touch)
15. [Step 11: Update the closed pig over the radio](#step-11-update-the-closed-pig-over-the-radio)
16. [Using Robo-Pig](#using-robo-pig)
17. [Safety rules](#safety-rules)
18. [Troubleshooting](#troubleshooting)
19. [Simulation and the development dashboard](#simulation-and-the-development-dashboard)
20. [Credits and license](#credits-and-license)

---

## 1. What's in this repository

| Folder | What it is | Where it goes |
| --- | --- | --- |
| [`firmware/pig/`](firmware/pig/) | The program that runs on the pig | Copied onto the **pig** board |
| [`firmware/pig_final/`](firmware/pig_final/) | The tuned program and settings on **our** finished pig (Dec 15), and what to re-measure before using it on yours | Reference, or your pig after calibration |
| [`firmware/controller/`](firmware/controller/) | The program that runs on the controller | Copied onto the **controller** board |
| [`software/radio_link/`](software/radio_link/) | PC tools: make pairing keys, send updates to the pig over the radio, head calibration page | Your PC |
| [`software/calibration/`](software/calibration/) | Servo calibration rig (spare board + web page) to measure each servo's safe range | A spare ESP32 board + your PC |
| [`software/sim/`](software/sim/) | MuJoCo physics model of the pig, gait and animation tools, and the script that makes the pig's motion tables | Your PC |
| [`software/dashboard/`](software/dashboard/) | All-in-one development dashboard (3D view, calibrate, pose, animate, walk) | Your PC |
| [`cad/controller/`](cad/controller/) | Controller print files (STL) and the Fusion 360 source | Your 3D printer |
| [`docs/`](docs/) | Detailed guides: [controller build](docs/CONTROLLER_BUILD_GUIDE.md), [pig wiring](docs/PIG_WIRING_GUIDE.md), [bill of materials](docs/BOM.md), wiring figures | Read these |

**Words used in this guide**

- **ESP32-S3 board:** the small computer on each side. We used the *YD-ESP32-S3 N16R8* (by VCC-GND Studio).
- **CircuitPython:** a version of Python that runs on small boards. When the board is plugged in by USB it shows up as a USB drive called **CIRCUITPY**. You install a program by copying files onto that drive.
- **PCA9685:** a small "servo board" that can drive 16 servos. The ESP32 tells it what to do over two wires (I2C).
- **Servo:** a motor that turns to a position you ask for. The position is set by a pulse width in microseconds (**µs**): about 1000 µs at one end, 1500 µs in the middle, 2000 µs at the other end.
- **UBEC:** a small power converter that turns 12 V into a lower voltage (6 V for the servos, 5 V for the board).
- **GPIO:** a numbered pin on the ESP32 board (GPIO5 = pin "5").
- **ESP-NOW:** the radio link between the two boards. It is built into the ESP32, needs no Wi-Fi network, and recovers instantly after a dropout.

---

## 2. Before you start

- **Time:** about 77 hours of 3D printing, plus 2 to 3 days of building, wiring and tuning.
- **Cost:** most of the parts came from one Amazon order of about $127 (USD, Dec 2026), plus screws, heat-set inserts, a joystick and two ESP32 boards from a maker space. See [docs/BOM.md](docs/BOM.md).
- **Skills:** basic soldering, using a multimeter, copying files, running a Python script from a command window. Every step is spelled out below.
- **Tools:** 3D printer (we used 0.4 mm nozzle, PLA, 0.2 mm layers; about 1.6 kg of PLA), soldering iron (+ heat-set insert tip), **multimeter (required)**, small screwdrivers, hot glue gun, a Windows PC with **Chrome or Edge** and **Python 3** (from [python.org](https://www.python.org/downloads/); tick "Add Python to PATH" when installing).

The PC tools are written for Windows (`.cmd` double-click files). On a Mac or Linux, run the same Python scripts from a terminal with `python3` instead of `py -3`.

---

## 3. Parts

The full list with links, prices and quantities is in **[docs/BOM.md](docs/BOM.md)** (also as [BOM.csv](docs/BOM.csv)). The main parts:

**Pig**

- 1 × YD-ESP32-S3 N16R8 board
- 1 × PCA9685 16-channel servo board (Adafruit 815 layout or a clone)
- 8 × MG996R servos (legs) and 1 × small servo for the head (we used an MS60)
- 1 × 8 A UBEC set to **6.0 V** (servos; its built-in switch is the leg-power switch)
- 1 × 5 V 5 A UBEC (ESP32 board)
- 1 × 12 V 6 A Class 2 wall adapter, a 4.6 m (15 ft) 18 AWG extension cable (the tether), a 7.5 A blade fuse and holder
- Conductive PLA for the touch spot on the pig's back, copper tape, hot glue
- Bearings, clevis pins, screws and heat-set inserts for the legs (see the BOM)

**Controller**

- 1 × YD-ESP32-S3 N16R8 board
- 1 × KY-023 analog joystick module
- 1 × 19 mm latching push button with a normally-closed (NC) contact (the Stop button)
- 3 × 3.5 mm panel jacks (switch ports), 3 × 8 mm LED lamps (green, amber, red)
- 1 × KCD1 rocker switch, 1 × 3 × AA battery holder, **3 alkaline AA cells**
- 3 × WAGO 221-415 lever connectors (ground bus), female-female jumper wires
- Screws, heat-set inserts, latex-free non-slip pads and hook-and-loop

You do **not** need to buy accessibility switches: any standard 3.5 mm mono switch the student already uses plugs straight in.

---

## 4. How it works

```
 CONTROLLER (3 x AA)                                PIG (12 V tether)
 joystick, Stop, 3 switch ports  --- radio --->  ESP32-S3 --I2C--> PCA9685 --> 8 leg servos + head
 3 lamps  <---------------------- status ------  touch spot on the back (GPIO14)
```

- The controller sends a small, encrypted command packet **25 times a second**. The pig answers 10 times a second, and the lamps show its state.
- The two boards are locked to each other (by their MAC addresses and a shared encryption key), so another controller in the room cannot drive your pig.
- **The pig stops by itself** (latches into STOP) at power-up, when the Stop button is pressed **or its wire breaks**, when it hears nothing for **0.5 s**, and when the controller restarts.
- The pig only walks while the stick is **held** pushed. Let go and it stops.
- Every movement (stand, walk, dance, wiggle, lie down) is a pre-computed table of servo pulses in `pig_motion_tables.py`. The tables are made on the PC by the simulation, from **your** servos' calibration, so the pig never drives a joint past its measured limits.

---

## Step 1: Print the parts

**Controller:** print everything in [`cad/controller/`](cad/controller/). The files are numbered in build order and already oriented for printing (don't rotate them). Matte PLA, 0.4 mm nozzle, 0.2 mm layers, 15 to 20 % infill, no supports. Print the shell with **5 walls**. Details and per-part notes: [Controller build guide, section 2a](docs/CONTROLLER_BUILD_GUIDE.md).

| File | Part |
| --- | --- |
| `01_Console_shell_v2.stl` | Top shell (56 mm tall) |
| `02_Bottom_plate.stl` + `02b_Board_riser_12mm.stl` | Bottom plate and board riser |
| `03_Battery_door_v2.stl` | Battery door |
| `04_Stick_stop_ring.stl` | Stops the joystick at about 23° so a hard push can't break it |
| `05_Grip_hub.stl` + `06_Grip_dome_56mm.stl` | Grip hub and the main dome grip |
| `07_OPTIONAL_Grip_goalpost.stl`, `08_OPTIONAL_Grip_tall_strap_post.stl` | Other grips |

**Pig body:** the pig's body, legs and head were designed by the other half of our team. Their print files and mechanical assembly steps are on the project's Instructables page. The simulation folder contains simplified meshes of the pig (`software/sim/meshes/`) that show its shape and joints. A few rules from the software side:

- Fit each servo horn with the servo centred at **1500 µs**, on the spline that puts the leg closest to its neutral pose (knee about 20 mm behind the hip, hoof under the hip axis). Calibration absorbs the last few degrees.
- Print the touch spot on the pig's back in **conductive PLA**, and leave a path for its wire to the ESP32.

---

## Step 2: Build and wire the controller

Follow the **[Controller build guide](docs/CONTROLLER_BUILD_GUIDE.md)**: it covers inserts, mounting each part, wiring, the battery, testing and closing the case. The wiring at a glance:

![Controller wiring](docs/images/controller_wiring.png)

| Part | Connects to (controller board) |
| --- | --- |
| Joystick GND | Ground bus (WAGO) |
| Joystick **+5V** pin | **3V3** pin (never 5V: the ESP32's inputs are 3.3 V) |
| Joystick VRx | GPIO6 |
| Joystick VRy | GPIO7 |
| Joystick SW (push) | GPIO4 |
| Stop button C (common) | GND |
| Stop button **NC** (normally closed) | GPIO5 |
| Circle port (jack tip) | GPIO1 → **dance** |
| Triangle port (jack tip) | GPIO2 → **happy wiggle** |
| Square port (jack tip) | GPIO42 → **lie down / stand up** |
| Each jack's sleeve | Ground bus |
| Green / amber / red lamp + | GPIO11 / GPIO12 / GPIO13 (lamp − to ground bus; check each draws 10 mA or less) |
| Battery holder **+** | **5V** pin |
| Battery holder **−** | KCD1 switch → straight to a board **GND** pin |

Things we learned the hard way:

- **Use exactly 3 alkaline AA cells.** The board's regulator takes at most 6 V. Four fresh alkalines (6.4 V) are too much, three rechargeable NiMH (3.6 V) too little.
- **Meter the battery holder's polarity before wiring.** Ours had its wire colours reversed (black was +).
- Run the switched battery ground **straight to a board GND pin**, not through the WAGO bus. Going through the bus gave us random resets.
- **Battery switch OFF before plugging in USB.** There is no diode, so USB could push current into the cells. Put a "Switch OFF before USB" label next to the USB slot.
- The board uses the **USB** port (not the one marked COM) for everything except the first flash.
- The controller's ESP32 runs warm (45 to 55 °C) because the radio is always on. That's normal.

---

## Step 3: Wire the pig

Follow the **[Pig wiring guide](docs/PIG_WIRING_GUIDE.md)**. Summary:

![Pig power](docs/images/pig_power.png)

**Power**

1. Wall outlet → switched power strip (the adult's master OFF) → 12 V 6 A adapter → 4.6 m tether → jack in the pig.
2. Jack + → **7.5 A fuse** → both converters.
3. **8 A UBEC set to 6.0 V** → PCA9685 servo power. **Meter it at 6.0 V before connecting anything**: its other settings (7.4 / 8.4 V) would damage the servos. Its rocker switch is the **LEG POWER** switch.
4. Feed the servo board **from both ends**: UBEC output pair 1 into the PCA9685's V+ screw terminal, output pair 2 onto the **channel 0** servo header (red on the middle pin, black on GND, signal pin empty). Eight MG996Rs can pull 11 A in peaks.
5. **5 V 5 A UBEC** → the ESP32 board's 5V and GND pins.
6. All grounds are shared.

![Pig signals and servo channels](docs/images/pig_signals_and_servo_channels.png)

**Signals (pig board)**

| From | To |
| --- | --- |
| PCA9685 VCC | ESP32 **3V3** (never 5V) |
| PCA9685 GND | ESP32 GND |
| PCA9685 SDA | GPIO8 |
| PCA9685 SCL | GPIO9 |
| PCA9685 OE | GPIO7 (keeps all servo outputs off until the program is ready) |
| Touch spot wire | GPIO14 (tape the bare end flat onto the conductive PLA with copper tape, then hot glue over it) |

**Servo channels on the PCA9685**

| Channel | Servo |
| ---: | --- |
| 0 | (power feed from UBEC pair 2, no servo) |
| 1 | front-left hip |
| 2 | front-left knee |
| 3 | rear-left hip |
| 4 | rear-left knee |
| 5 | front-right hip |
| 6 | front-right knee |
| 7 | rear-right hip |
| 8 | rear-right knee |
| 9 | head |

Label every servo lead before you route it. Brown wire = GND row (board edge), red = V+, orange = signal.

> **Our build's quirk:** after reassembly we found our two right legs plugged in swapped (front-right on 7/8, rear-right on 5/6). Rather than open the pig, we told the software with a small file, `channels.txt`. Our copy is in [`firmware/pig/our_pig_settings/`](firmware/pig/our_pig_settings/). If you follow the table above, you don't need it. If you discover the same mistake, copy that file onto the pig.

**Never connect the pig board's USB while the tether is plugged in.** Unplug one before connecting the other.

---

## Step 4: Put CircuitPython on both boards

Do this once per board, with bare boards on USB (nothing else connected). About 15 minutes each.

1. **Find the two USB-C ports.** The YD-ESP32-S3 has two: **COM** (only for this flashing step) and **USB** (for everything else). Check that the metal can on the module says **N16R8**.
2. **Download CircuitPython.** Go to [circuitpython.org](https://circuitpython.org/downloads), search for **"YD-ESP32-S3 N16R8"** and download the **.bin** file. We used **10.3.2**; a newer 10.x should also work.
3. **Flash it.** Plug the board's **COM** port into the PC. In **Chrome or Edge**, open the [Adafruit WebSerial ESPTool](https://adafruit.github.io/Adafruit_WebSerial_ESPTool/). Click **Connect** and pick the board's port, click **Erase**, then **Program** the .bin file at offset **0x0**.
   - If it won't connect: hold the **BOOT** button, tap **RST**, let go of BOOT, and try again.
4. **Replug on the USB port.** A drive called **CIRCUITPY** appears.
5. **Label the boards.** Put tape on one saying **PIG** and the other **CONTROLLER**. You can also rename each CIRCUITPY drive in File Explorer so you never mix them up.
6. **Open a serial console** so you can see what the board says: go to [code.circuitpython.org](https://code.circuitpython.org) in Chrome or Edge, choose **USB**, **Connect**, then open the **Serial** panel. (Thonny or Mu work too.)

---

## Step 5: Copy the code onto the boards

### The controller

Copy **every file** in [`firmware/controller/`](firmware/controller/) to the root of the controller's CIRCUITPY drive (replace the `code.py` that is already there):

`code.py`, `robopig_link.py`, `ota.py`, `settings.toml`

The controller needs no extra libraries.

### The pig

1. Copy **every file** in [`firmware/pig/`](firmware/pig/) (not the `our_pig_settings` folder) to the root of the pig's CIRCUITPY drive:
   `code.py`, `boot.py`, `pig_main.py`, `robopig_link.py`, `ota.py`, `pig_legs.py`, `pig_motion_tables.py`, `pig_sensors.py`, `behavior.py`, `safemode.py`, `settings.toml`, `touch.txt`
2. **Libraries:** download the **Adafruit CircuitPython Bundle** for version 10.x from [circuitpython.org/libraries](https://circuitpython.org/libraries) and unzip it. From its `lib` folder, copy these three into the `lib` folder on the pig's CIRCUITPY drive:
   - `adafruit_pca9685.mpy`
   - `adafruit_bus_device` (folder)
   - `adafruit_register` (folder)
3. **Wait** before you turn on radio updates (the `ota_on` file, Step 11): first finish pairing and the bench test, while you can still edit the drive over USB.

What the pig files do:

| File | Job |
| --- | --- |
| `code.py` | A small, safe **loader**. It runs `pig_main.py`, watches for crashes and freezes, and rolls back a bad radio update. Never sent over the radio. |
| `boot.py` | If a file named `ota_on` exists, makes the drive writable for radio updates (and read-only over USB). |
| `pig_main.py` | The main pig program: radio link, safety (STOP), touch sensing, buttons. |
| `robopig_link.py` | The radio protocol and safety rules, shared with the controller. |
| `ota.py` | Receives radio updates. |
| `pig_legs.py` | Turns joystick and button requests into servo movement; reads `head.txt`, `trim.txt`, `touch.txt`, `channels.txt`. |
| `pig_motion_tables.py` | All poses and moves as servo pulses (made for **our** servos; you'll make your own in Step 8). |
| `pig_sensors.py`, `behavior.py` | I2C bus check and the activity logic for touch and switches. |
| `safemode.py` | If the pig ever falls into CircuitPython's safe mode (a power dip, say), restart it automatically. |
| `settings.toml` | `ROBOPIG_MOTION = "on"` lets the legs move. Change it to `"off"` to test with the legs never driven. |
| `touch.txt` | Touch sensitivity and reaction (see Step 10). |

---

## Step 6: Pair the two boards

The boards only listen to each other once they share a `pair_config.py` file containing both MAC addresses and fresh secret keys.

1. With the files copied, open the serial console for each board in turn. Unplug and replug the board: near the top it prints its **MAC address** (six pairs like `aa:bb:cc:dd:ee:ff`). It will also say it is **not paired** yet; that's expected. Write both MACs down.
2. On the PC, open a command window in `software/radio_link/` (in File Explorer, click the address bar, type `cmd`, press Enter) and run:

   ```
   py -3 make_pair_config.py --pig <PIG MAC> --handset <CONTROLLER MAC>
   ```

   It writes `pair_config.py` next to the script.
3. Copy that **same** `pair_config.py` onto **both** boards (root of CIRCUITPY), and also leave it in `software/radio_link/` (the PC tools use it).
4. Unplug and replug both boards.

**Keep `pair_config.py` private.** It holds your encryption keys. This repository's `.gitignore` stops it being uploaded by accident.

---

## Step 7: Bench test (no servo power yet)

Leave the leg-power switch OFF (or the servos unplugged) for this whole step.

1. Controller on USB (**battery switch OFF**), serial console open. It prints a status line a few times a second, for example:
   `HANDSET ... stop=0 ... x= +0 y= +0 joy_fault=0 | stand=0 oink=0 dance=0 | ...`
2. Check every input:

   | Do this | You should see |
   | --- | --- |
   | Push the stick forward / back / left / right | `y` and `x` change sign and size |
   | Press the joystick | `joy_sw=1` |
   | Press Stop | `stop=1` |
   | Pull the Stop button's wire off GPIO5 | `stop=1` (a broken wire must look like Stop) |
   | Close a switch in the circle port | `dance=1` |
   | Close a switch in the triangle port | `oink=1` |
   | Close a switch in the square port | `stand=1` |

3. Power the pig board too (USB is fine for this test, with the tether unplugged). Watch the controller's lamps:
   - **red** = no link → **green blinking** = linked, pig in STOP.
   - Centre the stick, then **press and release Stop once** → **green steady** = ready.
   - Push the stick → **amber** lights (walk request).
4. Unplug the controller. The pig's console must report STOP within half a second.

If anything is wrong, see [Troubleshooting](#troubleshooting) and the [controller guide's test section](docs/CONTROLLER_BUILD_GUIDE.md).

---

## Step 8: Calibrate your servos and make your motion tables

**This step is required.** The motion tables in this repository were measured on our servos. Every MG996R is slightly different, and our numbers on your servos could push a joint against its end stop.

### 8a. Measure each servo's limits

You need a **spare** ESP32-S3 board and a PCA9685 (or you can temporarily use the pig's PCA9685 before the pig is closed). Full instructions: [software/calibration/README.md](software/calibration/README.md).

1. Flash CircuitPython on the spare board (Step 4). Copy `software/calibration/code.py` and `calib_core.py` to it, plus the same three libraries as the pig.
2. Wire it like the pig: PCA9685 VCC → 3V3, SDA → GPIO8, SCL → GPIO9, OE → GPIO7. Servo power from the **6.0 V** UBEC into the PCA9685's V+ terminal.
3. Double-click `software/calibration/Open Calibration.cmd`. A page opens in your browser. Click **Connect board**.
4. One joint at a time: jog it slowly, and record its **back** limit, **neutral**, and **forward** limit (where the leg is about to hit the body or its stop). The page moves only one servo at a time, slowly, and releases everything on **Stop**, the **Space** bar, closing the page, or unplugging.
5. Export and save the result as `software/calibration/servo_calibration.json` (replace ours).

### 8b. Make the motion tables for your servos

1. Install the simulation's Python packages (once):

   ```
   py -3 -m pip install mujoco numpy
   ```

2. From the **top folder of this repository**, run:

   ```
   py -3 -B software/sim/make_installed_tables.py
   ```

   It reads your `servo_calibration.json` and writes a new `firmware/pig/pig_motion_tables.py` with the standing pose, walks, turns, dance, wiggle, lie-down and stand-up, all clamped to your measured limits. (With our calibration file, it reproduces our pig's tables exactly.)
3. Copy the new `pig_motion_tables.py` onto the pig.

---

## Step 9: First power-up with the legs

1. **Leg power OFF**, servos unplugged, pig board's **USB unplugged**.
2. Meter both converters: **6.0 V** and **5 V**.
3. Plug in the tether and switch on the controller. The pig stays in STOP.
4. **Lift the pig** off the table (or support its body so the legs hang free). Plug in the servos and switch **leg power ON**.
5. Centre the stick, then **press and release Stop** once. The legs move to the standing pose.
6. Put the pig on the floor. Push the stick gently forward: it walks. Let go: it stops.

If forward makes it walk backward, or left turns it right, edit `settings.toml` on the pig (`ROBOPIG_INVERT_Y = "1"` or `ROBOPIG_INVERT_X = "1"`), then unplug and replug.

---

## Step 10: Fine-tune (trims, head, touch)

These are small text files on the pig. You can edit them over USB, or send them over the radio (Step 11), where they take effect within half a second **without a restart**.

**`trim.txt`: straighten the stance.** If the pig stands a little crooked, add a few microseconds to a joint. One joint per line; about **11 µs = 1 degree**; for hips, `+` moves the hoof back. The limit is ±250 µs. Ours:

```
FL_hip 97
FR_hip -167
RL_hip -89
RR_hip 44
```

Joint names: `FL_hip FL_knee FR_hip FR_knee RL_hip RL_knee RR_hip RR_knee` (FL = front-left, FR = front-right, RL = rear-left, RR = rear-right). Start with no trim file, look at the pig from the side and the front, and adjust one joint at a time. A trim over about 10° usually means a servo horn is one spline tooth off: remounting it is the cleaner fix.

**`head.txt`: the head's rest position.** `hold 1640` holds the head at 1640 µs (ours). Without the file the head rests at 1500 µs. To find your centre, use the head calibration page: double-click `software/radio_link/Open Head Calibration.cmd` (controller on USB, battery OFF, pig powered). Tip: if your head servo buzzes at one position, move the centre 20 to 30 µs; ours had a worn spot at 1670 µs.

**`touch.txt`: the petting reaction.** Ours:

```
press 1400
release 700
hold 80
react look
amp 150
secs 2.0
body 1.5
```

- `press` / `release`: how far above the quiet level the touch reading must rise to count as a touch, and fall to count as released. Raise them if the pig reacts on its own, lower them if it misses touches.
- `hold`: milliseconds a touch must last.
- `react`: `look` (looks left, right, then a happy wiggle), `turn` (one slow head turn), `shake`, or `off`.
- `amp`, `secs`: how far the head turns (µs) and how long the turn takes (seconds).
- `body`: size of the gentle body move that goes with it, a side-to-side sway when standing or a front-hoof knead when lying down (0 = head only; never above 1.5).

The pig's serial console prints the touch readings, which helps you choose thresholds. Note: after any radio update, touch is paused until the next power cycle (it's a precaution: touch sensing during flash writes froze our pig).

---

## Step 11: Update the closed pig over the radio

Once the pig is closed, its USB port is hard to reach. The controller can pass updates to the pig over the radio.

### Turn on radio updates (once, over USB)

1. Pig on USB (tether unplugged). Create an empty file named **`ota_on`** (no extension) in the root of the pig's CIRCUITPY drive. In File Explorer: New → Text Document, name it `ota_on` and remove the `.txt` (turn on View → File name extensions to see it).
2. Unplug and replug. From now on the drive is **read-only over USB**, because the pig itself writes to it. That is normal.

### Send an update

1. Install the serial package on the PC (once): `py -3 -m pip install pyserial`
2. Find the controller's COM port: plug it in, open Device Manager → Ports (COM & LPT). Edit `PORT=COM5` in the `.cmd` files in `software/radio_link/` to match.
3. Controller: **battery switch OFF**, then plug it into the PC by USB. Pig: powered by its tether and linked.
4. **A program file (`.py`):** drag it onto **`Update Pig.cmd`**. It is cut into small checked pieces; if the transfer is interrupted, run it again and it carries on where it stopped. The pig then switches to the new file and keeps holding its pose.
5. **A settings file (`head.txt`, `trim.txt`, `touch.txt`):** drag it onto **`Send Setting.cmd`**. It applies within half a second.

### Safety nets

- Nothing changes on the pig until every piece has arrived and passed its checksum.
- The old file is kept as a backup. If the new program crashes, freezes (8 s watchdog), or doesn't run 20 s linked to the controller within 3 starts, the pig **puts the old file back by itself**.
- If the pig program can't start at all 3 times in a row, the pig goes into **recovery mode**: legs off, only the update listener running, so you can always send a fix.
- `code.py`, `boot.py`, `ota.py`, `pair_config.py` and `settings.toml` can **never** be sent over the radio (so a bad update can't break the updater). Change those over USB.

### Back to USB editing

In a command window in `software/radio_link/`, run `py -3 ota_push.py COM5 usb_edit.txt` (your COM port). The pig deletes `ota_on` and restarts with a USB-writable drive. (Don't copy `usb_edit.txt` onto the pig yourself: it would switch radio updates off at the next start.) Or, from the serial console, type `import os; os.remove("/ota_on")` and press RESET.

---

## Using Robo-Pig

**Print this:** the [one-page quick guide (PDF)](docs/QUICK_GUIDE.pdf) for the people who use the finished pig. On our finished pig the **triangle** port walks forward for 15 seconds (see [`firmware/pig_final/`](firmware/pig_final/)); the table below describes the general version.

**Controls**

| Control | What the pig does |
| --- | --- |
| Joystick forward / back | Walk forward / backward (a gentle push walks, a bigger push walks faster) |
| Joystick left / right | Turn on the spot (forward + sideways = gentle curve) |
| Let go of the joystick | Stop walking at once |
| **Circle** switch port | Dance |
| **Triangle** switch port | Happy wiggle |
| **Square** switch port | Lie down; press again to stand up |
| Pet the touch spot on its back | Looks left and right, then wiggles |
| **Stop** button | Freeze. Release it (stick centred) to carry on |

**Lamps:** red = no link · green blinking = linked, pig stopped · green = ready · amber = walking.

**Starting a session**

1. Pig on the floor with space around it, tether behind it and out of wheel paths.
2. Controller on the student's tray with latex-free hook-and-loop or a non-slip pad. Fit the student's grip, or plug their switch into the port for the action you want.
3. Switch on the controller, then the power strip for the pig. The pig starts in STOP.
4. Stick centred, **press and release Stop once**. The pig stands up and is ready.

**Cause-and-effect mode:** for students who can push the stick but not steer, set `ROBOPIG_STICK_MODE = "any"` in the controller's `settings.toml`: any push in any direction walks forward.

**Grips:** the dome suits open-palm or finger use and is the hardest to tip the controller with. Use the lowest grip that works. Grips swap with one M3 screw.

---

## Safety rules

- **An adult stays within reach of the Stop button** whenever the pig can move.
- **Hands off the legs while they move.** The servos are strong enough to pinch.
- The **power strip** is the master off switch. The pig's **leg-power** rocker cuts the servos only. The Stop button freezes the legs (they hold their position) but doesn't cut their power.
- **Never** connect the pig board's USB while the tether is plugged in.
- **Meter the 8 A UBEC at 6.0 V** before connecting servos. Other settings will damage them.
- Use a **Class 2** wall adapter and the **7.5 A fuse**. There is deliberately no battery in the pig.
- Controller: **exactly 3 alkaline AA**, and **battery switch OFF before USB**.
- Latex-free materials only (feet, pads, straps). Some students have latex allergies.
- Test every new movement on the bench, with the pig lifted or supported, before it runs on the floor.
- Do not show students' faces or names in photos without permission.

---

## Troubleshooting

| Problem | Likely cause / fix |
| --- | --- |
| Controller won't turn on from batteries | Battery polarity reversed (meter it); not 3 alkaline cells; switched ground not going straight to a board GND pin |
| Controller resets randomly | Battery ground running through the WAGO bus: wire it straight to a board GND pin. Weak cells. |
| Red lamp stays on (no link) | Boards not paired with the same `pair_config.py`; wrong MAC typed; Wi-Fi settings in `settings.toml` (remove them); pig not powered |
| Green keeps blinking | Pig is in STOP: centre the stick, press and release Stop once. Check the Stop wire (a broken wire reads as pressed). |
| A switch port does nothing | Check the console shows `dance=1` / `oink=1` / `stand=1` when the switch is closed. If not, re-solder or reseat that jack's jumper (our triangle wire came loose twice). |
| Joystick ignored | The joystick check found a loose wire (`joy_fault=1`): reseat the joystick's 3V3, GND and signal jumpers, then restart the controller. |
| Pig walks backward when pushed forward | `ROBOPIG_INVERT_Y = "1"` in the pig's `settings.toml` |
| Legs don't move at all | `ROBOPIG_MOTION = "on"` missing from `settings.toml`; leg-power switch off; UBEC not at 6.0 V; PCA9685 wiring (VCC to 3V3, SDA 8, SCL 9, OE 7) |
| One leg moves when another should | Servo plugs swapped: replug, or use `channels.txt` (see Step 3) |
| Pig stands crooked | Use `trim.txt` (Step 10) or remount a servo horn one tooth over |
| Head buzzes | Move the head centre a few tens of µs (`head.txt`) |
| Pig reacts to touch by itself | Raise `press` and `release` in `touch.txt` |
| A radio update stops part-way | Run the same command again: it resumes. If the pig froze, power-cycle it and resend. |
| Can't edit the pig's files over USB | Radio-update mode is on (`ota_on`), so the drive is read-only. See "Back to USB editing" in Step 11. |
| CIRCUITPY drive disappears or needs repair after copying files | Unplug and replug the pig after copying files. Don't press Ctrl-C / Ctrl-D in the pig's serial console while it's running: on CircuitPython 10.3.2 a soft reload with touch sensing running can crash the board. |
| Another program "steals" the controller's COM port | Close other serial programs (Thonny, Mu, other monitors). Only one program can hold a port. |

---

## Simulation and the development dashboard

We modelled the pig in **MuJoCo** (a free physics simulator) from its Fusion 360 assembly, with real joint positions, estimated masses (about 1.3 kg) and an MG996R servo model. Every pose, walk and dance was checked there for tipping and servo load before it ran on the real pig.

- Install once: `py -3 -m pip install mujoco numpy`
- **Look at the pig:** double-click `software/sim/Open Pig Sim.cmd`. Drag an animation from `software/sim/anims/` onto it to play it.
- **Development dashboard:** double-click `software/Open Dashboard.cmd` (opens http://127.0.0.1:8792). Tabs for calibration, posing, animation (keyframes, physics check, play on the real legs) and the standing/walk search. See [software/dashboard/README.md](software/dashboard/README.md).
- Details of the model and the tools: [software/sim/README.md](software/sim/README.md).

![Dashboard](docs/images/dashboard_stand_and_walk.jpg)

---

## Credits and license

Robo-Pig was built in December 2026 by a two-person student team: one designed the accessible controller and the software, the other designed the pig's body and mechanics. It was made for students at the Campus School at Boston College, with input from their teachers on how the students move and play. Thank you to the staff who helped us shape it.

The code and design files are released under the [MIT License](LICENSE): use them, change them, and build one for your own school or maker space. If you do, we'd love to hear about it.

Software built with [CircuitPython](https://circuitpython.org), the [Adafruit CircuitPython libraries](https://circuitpython.org/libraries) and [MuJoCo](https://mujoco.org).
