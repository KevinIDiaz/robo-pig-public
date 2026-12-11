# Robo-Pig controller: build guide (as built, Dec 2026)

This guide builds the hand controller ("handset") for Robo-Pig from scratch: print, wire, assemble, load the software and test it. Read it all once before you start. Allow about 2 to 3 hours after printing.

Everything here matches the controller we actually built. Pictures are in `docs/images/`. The wiring figure is [`images/controller_wiring.png`](images/controller_wiring.png).

**Three rules for the whole build**

1. **Battery switch OFF and USB unplugged whenever you move a wire.**
2. **Switch OFF before plugging in USB.** There is no diode between the batteries and USB, so USB power can push current into the AA cells and make them leak.
3. **Latex-free materials only** (feet, pads, straps, hook-and-loop). Some students are allergic.

---

## 1. What the controller is

A flat-topped console, 165 × 112 × 56 mm, that sits on a table or a wheelchair / activity-chair tray.

**Directions used in this guide:** the **front** is the long edge nearest the adult who is operating it; the **back** is the opposite long edge. **Left** and **right** are as the adult sees it from the front. The student's own switches plug into the back wall, so their cables run away from the adult's controls.

| Where | What |
| --- | --- |
| Top, left | Joystick in a raised ring, with a swappable grip (dome grip by default) |
| Top, right | Big red latching **Stop** button |
| Top, near the back edge | Three 8 mm status lamps: green, amber, red from the left, readable by the adult looking down |
| Back wall | Three 3.5 mm switch ports, each under a raised shape: square, triangle, circle (left to right, seen from behind) |
| Left wall | KCD1 rocker switch: battery ON/OFF |
| Right wall | 25 × 7 mm slot for the board's USB-C cable (software updates and bench power) |
| Underside | Bottom plate (4 screws) and a battery door (1 screw) for 3 × AA |

**What each control does (current firmware):**

| Control | Action |
| --- | --- |
| Joystick | Push and hold (about 0.3 s, past roughly a fifth of its travel) to walk; push sideways to turn. Letting go stops at once. |
| Circle port | Dance |
| Triangle port | Happy wiggle |
| Square port | Lie down; press again to stand up |
| Stop | Press: the pig freezes and ignores the joystick. Release it **with the stick centred** to carry on. |

After power-up or a lost link the pig starts in STOP: press and release Stop once (stick centred) to begin.

---

## 2. Parts

### 2a. Printed parts (folder [`cad/controller/`](../cad/controller/))

All in matte PLA, 0.4 mm nozzle, 0.2 mm layers, 15 to 20 % infill, no supports. Every STL is already oriented for printing: do not rotate.

| File | Part | Notes |
| --- | --- | --- |
| `01_Console_shell_v2.stl` | Console shell, 56 mm tall | Prints top face down. Use **5 walls** so the joystick posts print solid. About 3 to 4 h. |
| `02_Bottom_plate.stl` | Bottom plate | Includes the board block and the battery-door post. |
| `02b_Board_riser_12mm.stl` | 12 mm riser | Raises the ESP32 board so its USB-C port lines up with the side slot. |
| `03_Battery_door_v2.stl` | Battery door | Flat side down. Has slotted holes for the holder and slotted nut pockets underneath. |
| `04_Stick_stop_ring.stl` | Stop ring | Glued round the joystick opening; the stick lands on it at about 23 to 24°. Print it in a bright, contrasting colour if you can. |
| `05_Grip_hub.stl` | Grip hub | Stays on the joystick; carries the D-shaped peg every grip fits on. |
| `06_Grip_dome_56mm.stl` | Dome grip (main grip) | For open-palm or finger use; suits most students. |
| `07_OPTIONAL_Grip_goalpost.stl` | Goalpost grip | Two upright posts the hand sits between. |
| `08_OPTIONAL_Grip_tall_strap_post.stl` | Tall post | For a latex-free strap that holds the hand on the post. |

CAD: `cad/controller/Handset_Console_DEV15.f3d` (Fusion 360). **Note:** the v2 shell and v2 door STLs were edited after DEV15 (joystick-post holes opened from 2.6 to 2.9 mm, USB slot widened to 25 mm, door holes and nut pockets made into slots, door clearance 0.15 mm). **The STLs are the version to print**; the Fusion file is for reference and for designing new grips.

### 2b. Electronics

| Qty | Part | Notes |
| ---: | --- | --- |
| 1 | YD-ESP32-S3 N16R8 board (VCC-GND Studio) | Male header pins soldered on, pins pointing **down** |
| 1 | KY-023 analog joystick module | 5 male pins: GND, +5V, VRx, VRy, SW |
| 1 | APIELE 19 mm latching push button, 1NO1NC, with plug-in harness | Harness colours: green = C (common), yellow = NC, blue = NO, red/black = LED ring (12 V, not used) |
| 3 | 3.5 mm panel jacks (stereo type with 3 lugs) | Switch ports |
| 1 | KCD1 round rocker switch (20 mm) | Battery ON/OFF, with two leads |
| 1 | 3 × AA battery holder, open top, with leads | **Meter its polarity before wiring**: ours had the colours reversed |
| 3 | Alkaline AA cells | **Exactly 3 alkaline.** Not 4, not NiMH. See step 7. |
| 3 | 8 mm metal LED lamps, rated 3 to 9 V: green, amber, red | Check each draws 10 mA or less at 3.3 V (measure) before wiring it straight to a pin. They show red = no link, green blinking = pig in STOP, green = ready, amber = walking. |
| 3 | WAGO 221-415 lever connectors (5-port) | Ground bus |
| about 16 | Female-to-female jumper wires, 20 cm | Cut in half where the guide says "half jumper" |
| | Black hook-up wire (22 to 24 AWG), heat-shrink | |

### 2c. Hardware

| Qty | Item | Where |
| ---: | --- | --- |
| 5 | M3 × 6 heat-set insert (Kadrick, 4.5 mm knurl) | 4 shell corner posts, 1 battery-door post on the bottom plate |
| 1 | M3 × 5 heat-set insert | Flat side of the grip hub's D-peg |
| 1 | M3 × 3 heat-set insert | Side hole of the grip hub |
| 4 | M3 × 10 button-head screw | Bottom plate to shell |
| 1 | M3 × 10 button-head screw | Battery door |
| 4 | M3 × 8 pan- or button-head screw | Joystick to its posts (they cut their own thread in the 2.9 mm holes, **no inserts**) |
| 1 | M3 × 8 button-head screw | Locks the grip onto the hub's D-peg |
| 2 | M3 × 4 **button-head** screw + 2 M3 hex nuts | Battery holder to the door. Socket-head screws stand too tall and the cells will not seat. (Super glue also works; we glued ours.) |
| 1 | M3 × 5 grub (set) screw | Into the hub's side insert; clamps the hub onto the joystick's thumb cap |
| | CA (super) glue, hot glue, 1 mm double-sided foam tape | |
| 4 | Latex-free non-slip pads (we used Dycem) or latex-free stick-on feet | Underside corners |
| 1 set | Latex-free hook-and-loop (VELCRO brand or 3M Dual Lock) | Holds the controller on the tray. **Needed**: trays tilt and the controller is light enough (about 330 g) to tip under a hard push. |
| 1 | Label: "Switch OFF before USB" | Next to the USB-C slot |

### 2d. Tools

Soldering iron (also used at about 220 °C to press the inserts), multimeter, wire strippers, flush cutters, small Phillips and hex screwdrivers, hot-glue gun, craft knife, a PC with Chrome or Edge and a **USB-C data cable** (some cables only charge).

---

## 3. Before you start: check the parts

1. **Battery holder polarity.** Put 3 cells in, measure across the two leads. Mark the lead that reads **+** with red tape, whatever its colour.
2. **Stop button contacts.** With the button released, meter between green (C) and yellow (NC): it should beep (closed). Press it (it latches down): it should open. Press again to release.
3. **Joystick.** Check its 5 pins are labelled GND, +5V, VRx, VRy, SW.
4. **Lamps (if fitting).** Power one from 3.3 V (the board's 3V3 pin, or a bench supply) with the meter in series: fit them only if each draws **10 mA or less**.
5. **Shell fit.** Test-fit a screw in one joystick post and the Stop button, jacks and switch in their holes before any glue.

---

## 4. Prepare the wires

Three ways of joining, used below:

- **Jumper + glue:** a female jumper plug pushed onto a male pin (board or joystick). A dab of hot glue goes on only after the bench test passes.
- **Solder:** onto a lug, or a splice: the part's wire soldered to half a jumper lead, covered by heat-shrink (slide it on first).
- **WAGO:** every ground goes into one of 3 WAGO blocks, linked into one bus. A jumper wire is thinner than the WAGO minimum, so **strip 22 mm, fold it in half and twist** before clamping. Tug-test every wire.

| Part · wire | How | Goes to |
| --- | --- | --- |
| Joystick · 5 pins | Female jumpers on the joystick's pins. Cut the far plug off the GND jumper and strip it. | GND → WAGO A; +5V → **3V3** (never 5V); VRx → GPIO6; VRy → GPIO7; SW → GPIO4 |
| Stop · green (C) | Strip 11 mm | WAGO A |
| Stop · yellow (NC) | Solder splice to a half jumper | GPIO5 |
| Stop · blue (NO), red and black (LED) | Not used. Cut each short and insulate it on its own (heat-shrink). | nothing |
| Each jack · tip lug | Solder a half jumper | circle → GPIO1, triangle → GPIO2, square → GPIO42 |
| Each jack · sleeve lug | Solder 15 cm of black wire | WAGO B |
| Each jack · third (ring) lug | Leave empty | nothing |
| Lamps · + leg | Solder splice to a half jumper | green → GPIO11, amber → GPIO12, red → GPIO13 |
| Lamps · − leg | Black wire | WAGO C |
| Battery holder · **+** lead (the one you marked) | Solder splice to a half jumper | 5V pin |
| Battery holder · − lead | Solder to one KCD1 switch lead | switch |
| KCD1 · other lead | Solder splice to a half jumper | a board **GND** pin (call it GND b). Not the WAGO: going through the WAGO gave us random resets. |
| Board · a second GND pin (GND a) | Half jumper, far end stripped | WAGO A |
| WAGO links | 2 black wires, 10 cm | A ↔ B, B ↔ C |

**How to find the jack lugs:** plug a 3.5 mm mono plug in and use the meter's beep mode. The lug that beeps to the plug's tip is **tip**; the one that beeps to the plug's long barrel is **sleeve**; the third is not used.

---

## 5. Assembly

### Step 1: All the heat-set inserts

Do every insert now, while the parts are empty. Soldering iron at about 220 °C; press each one in straight until it is flush; let it cool.

- **Shell:** turn it upside down; one **M3 × 6** in each of the 4 corner posts. Do **not** put inserts in the 4 thin joystick posts.
- **Bottom plate:** one **M3 × 6** in the round battery-door post.
- **Grip hub:** one **M3 × 3** in the side hole, one **M3 × 5** in the flat side of the D-shaped peg.

### Step 2: Stop ring

CA-glue the stop ring into the groove around the joystick opening, flat side down. Wipe off any squeeze-out so the stick can move.

### Step 3: Panel parts

- **Stop button** into the 19 mm hole on the right of the top, from above; nut on the inside.
- **Lamps** into the three 8 mm holes along the back edge: green, amber, red from the left as the adult sees it; nuts inside.
- **Rocker switch** snaps into the round hole in the left wall.
- **Jacks** into the back wall from inside, nuts on the outside. Seen from behind (the student's side), left to right: **square, triangle, circle**. Paint or sticker the raised shapes in high-contrast colours if you like.

### Step 4: Joystick

Remove the thumb cap if it will not pass through the ring. From inside, set the joystick board on its 4 posts with its **pins pointing to the middle of the case**. Drive 4 × M3 × 8 screws up through the board's corner holes into the posts: snug, not tight (they cut their own thread). The stick must sit centred in the opening and tilt freely in every direction until it touches the stop ring. If a side of the module rubs, trim the ring's inner edge with a knife. Plug the joystick's jumpers on (section 4).

### Step 5: Board on the riser

1. Glue (CA) or foam-tape the 12 mm riser on top of the bottom plate's board block.
2. The board's header pins point **down**, so push all of its jumper plugs on **first** (section 4 and the wiring figure). Find each pin by its silkscreen label.
3. Foam-tape the board on top of the riser with its **USB-C ports facing the right edge** of the plate (the edge that will sit under the USB slot). The plugs hang down beside the block: check none of them touches the plate.

The YD board has two USB-C ports, labelled **USB** and **COM**. The side slot is sized so you can reach the **USB** port, which is the one used for everything after the first flash.

### Step 6: Wire the grounds

Stick the three WAGO blocks to the bottom plate, beside the board block, with double-sided foam tape (or a dab of hot glue), levers facing up so you can open them later. Clamp the grounds:

- **WAGO A:** joystick GND, Stop green (C), board GND a, link to B.
- **WAGO B:** link from A, the 3 jack sleeves, link to C.
- **WAGO C:** link from B, the 3 lamp minus wires (if fitted).

The battery's switched ground does **not** go here: it goes straight to the board's GND b pin.

### Step 7: Battery holder and power

**Why exactly 3 alkaline AA:** the YD board's regulator (CJ6107) accepts at most 6.0 V on its 5V pin. Four fresh alkalines give about 6.4 V (too much); three NiMH give about 3.6 V (too little); three alkalines give about 4.5 V.

1. Fix the holder to the battery door: 2 × M3 × 4 button-head screws down through the holder floor and the door's slots, into M3 nuts in the slotted pockets underneath (or super-glue the holder to the door).
2. Holder **+** (the lead you marked) → 5V pin. Holder **−** → switch → GND b pin (section 4).
3. Leave enough lead that the door can lift out a few centimetres.

### Step 8: First test (before closing)

Do section 6 now, with the shell resting on the plate but not screwed, so you can still reach every wire. Put the cells in the holder for the battery part of the test (switch OFF until the test says ON).

### Step 9: Close the case

1. Check no wire is pinched and nothing touches the joystick's moving parts.
2. Lower the shell onto the plate; the board's USB port must line up with the right-wall slot.
3. 4 × M3 × 10 through the plate into the corner inserts.
4. Check the battery switch is **OFF**.
5. Battery door: put 3 alkaline cells in, hook the door's tongue under the plate edge, swing it shut, 1 × M3 × 10 through the door tab into the post. Snug, not tight.
6. Stick the "Switch OFF before USB" label next to the USB slot.

### Step 10: Base

Latex-free non-slip pads (or feet) at the 4 corners, plus a hook-and-loop patch on the base with its partner patch on the student's tray.

### Step 11: Grip

1. Check the hub's two inserts are in (step 1).
2. Push the hub over the joystick's thumb cap; screw the M3 × 5 grub screw into the hub's side insert until it just holds the cap.
3. Slide the dome grip onto the D-peg (it fits only one way) and lock it with one M3 × 8 through the grip's side hole into the peg's insert.

To swap grips, undo that one screw. No inserts to hand? A few dabs of hot glue or a tight wrap of electrical tape on the peg hold a grip for testing.

When all is done, put a small dab of hot glue on each row of jumper plugs on the board and on the joystick pins (keep glue off the USB ports, the BOOT/RST buttons and the metal can on the module).

---

## 6. Software and bench test

You need the pig's board running too (see the pig wiring guide), or at least powered on USB, because the controller only shows "linked" when the pig answers.

1. **Battery switch OFF.** Connect the board's **USB** port to the PC.
2. If the board is new, flash CircuitPython 10.3.2 and copy the files: see the [main README](../README.md). The controller needs the three files in [`firmware/controller/`](../firmware/controller/) (`code.py`, `robopig_link.py`, `ota.py`) plus the `pair_config.py` made for your two boards.
3. Open a serial console (https://code.circuitpython.org in Chrome or Edge, "USB", Connect, then the Serial panel). The controller prints a status line several times a second, for example: `HANDSET ... stop=0 reset=0 joy_sw=0 x= +0 y= +0 joy_fault=0 | stand=0 oink=0 dance=0 | ...`
4. Check each input in turn:

| Do this | Expect on the console |
| --- | --- |
| Nothing | `stop=0`, `x` and `y` near 0, `joy_fault=0` |
| Press Stop (latches) | `stop=1`. Press again to release: `stop=0` |
| Push the stick forward, back, left, right | `y` and `x` change sign as expected. Stick released: back near 0. |
| Press down on the stick | `joy_sw=1` |
| Close a switch in the circle port | `dance=1` |
| Close a switch in the triangle port | `oink=1` (the pig does its happy wiggle) |
| Close a switch in the square port | `stand=1` (the pig lies down / stands up) |
| Unplug a jumper from GPIO5 (Stop) | `stop=1`: a broken Stop wire must read as STOP |
| Pig board running and paired | Pig status appears; lamps (or the board LED): red until the pig answers, then green blinking (pig in STOP). Press and release Stop with the stick centred: green steady. |

5. Unplug USB, **then** switch ON on batteries and check the same lamp sequence.

**Lamps / board LED meaning:** red = no reply from the pig for 0.6 s · green blinking = linked, pig in STOP · green steady = ready · amber (with green) = the pig is walking.

---

## 7. Troubleshooting

| Problem | Cause and fix |
| --- | --- |
| Nothing happens on batteries | Holder polarity reversed (meter it), dead cells, or the switch lead on the wrong pin. The + lead goes to **5V**, the switched − lead to **GND**. |
| Random resets or dropouts on batteries | Switched ground going through the WAGO. Move it straight to a board GND pin. |
| Stick always reads `joy_fault=1` and the pig will not walk | Joystick power wire loose (3V3 or GND), or a bad contact on VRx/VRy. The firmware locks walking out after 3 bad readings until restart. Re-seat the jumpers. |
| Stick axes swapped or reversed | VRx/VRy plugged on the wrong pins (VRx = GPIO6, VRy = GPIO7). |
| Pig always in STOP | Stop wired to NO instead of NC, or the Stop wire is loose. Check with the meter (section 3). |
| USB cable does not reach the board | Board not on the 12 mm riser, or the cable is in the COM port. Use the port labelled USB. |
| Board warm (45 to 55 °C) | Normal: the radio is always on. |
| Batteries leaked | USB was plugged in with the switch ON. Always switch OFF first. |

---

## 8. Finished checklist

- [ ] 3 alkaline AA, holder polarity checked with a meter
- [ ] Joystick +5V on 3V3 (not 5V)
- [ ] Stop on NC; unplugging its signal wire reads as STOP
- [ ] Circle = dance, triangle = happy wiggle, square = lie down / stand up
- [ ] Switched ground straight to a board GND pin
- [ ] "Switch OFF before USB" label fitted
- [ ] Latex-free pads and hook-and-loop on the base
- [ ] Grip locked with its screw; stick lands on the stop ring in every direction
- [ ] Hot glue on the jumper rows after the bench test
