# Robo-Pig MuJoCo simulation (DEC7 assembly)

A physics model of the real pig, built from the partner's Fusion assembly **Robot_NEUTRAL_standing_DEC7_current**, for finding the neutral standing pose and writing animations and gaits that carry over to the servos. Nothing in this folder talks to a board.

Use Python 3 with `pip install mujoco numpy` (written `<py>` below; we used MuJoCo 4.0.1). Run commands from the repo root.

| Step | Command | What it does |
| --- | --- | --- |
| 1 | `<py> -B software/sim/fusion_extract.py` | Reads the open Fusion document with a **read-only** script (Fusion MCP) and saves joints, volumes and meshes to `cad/fusion_dump.json`, which is not committed. |
| 2 | `<py> -B software/sim/build_pig.py` | Writes `pig.xml`, `meshes/` and `mass_ledger.json`. |
| 3 | `<py> -B software/sim/pigsim.py` | Prints the calibration report and writes `out/leg_calibration.py` in the partner's schema. |
| 4 | `<py> -B software/sim/stand.py` | Searches for the neutral standing pose and writes `neutral_pose.json` and `out/neutral_pose*.png`. |
| 5 | `Open Pig Sim.cmd` or `<py> -B software/sim/view.py [anim.json]` | Opens the interactive viewer. Pose the pig with the sliders under Control. **P** prints and saves the pose, **N** returns to neutral, **Z** goes to CAD zero, **R** restarts. |
| 6 | `<py> -B software/sim/gait.py` | Generates the crawl walk in `anims/walk_crawl.json`. |
| 7 | `<py> -B software/sim/animate.py anims/X.json --loops 3` | Checks an animation (torque, tilt, slip, travel) and exports 50 Hz frames (degrees and pulses) plus Python keyframes to `out/`. |

Tests: `<py> -B -m unittest software.test_sim -v`

## Conventions

- **Leg degrees** are the unit for every angle. 0 is the CAD neutral: the knee about 20 mm behind the hip, with the hoof under the hip axis. Positive moves the hoof **backward** and negative moves it **forward**. This matches the as-built Fusion joints (axis +Y) and the partner's `leg_calibration.py`, where MIN_ANGLE is the forward end.
- Joint order: FL_hip, FL_knee, FR_hip, FR_knee, RL_hip, RL_knee, RR_hip, RR_knee, the same order as the calibration dashboard.
- **Pulse mapping** comes from `software/calibration/servo_calibration.json`. For each joint, `us = neutral + dir × 11.11 × deg`, where dir = +1 if the "back" pulse is above neutral. Commands are clamped to the recorded back and forward limits and to 500–2500 µs. If a neutral pulse is missing, it is estimated so that the recorded limits fall on the CAD stops, and the report flags that joint. A range wider than the CAD stops, or much narrower, is also flagged.
- Once that file exists, the recorded limits replace the CAD stops in the simulation. Re-run `stand.py`, then `gait.py`, after each new calibration.
- Animation files are `{"name", "loop", "relative_to_neutral", "frames":[{"t": s, "pose": {joint: deg}}]}`, with cosine easing between keyframes. With `relative_to_neutral`, the angles are offsets from `neutral_pose.json`.

## What the model contains

- **Geometry and joints** come straight from Fusion. The 8 leg joints and head yaw are the as-built revolute joints, with their origins and axes. CAD limits are hip −38…+28° and knee −28…+28°, and head yaw is ±10°. The links are: torso (the rigid group, chassis, shell, crown, electronics and hip frames with hip servos), upper link (link, hip horn, knee cheek and knee servo), and lower hoof link (link and knee horn).
- **Masses:** the DEC7 file has *every* body set to Fusion's default Steel (4.6 kg), so masses are reassigned per body. Printed parts use PLA at 1.24 g/cm³. Hardware uses 7.9 g/cm³ and the disc horns 2.7 g/cm³. MG996R servos are 55 g each (datasheet). Electronics, the UBECs and the head servo are estimates, and there is a 60 g wiring allowance. The total is **1.30 kg**, with the COM at (1.3, −0.1, 8.8) mm in the CAD frame. Every body and its mass rule is in `mass_ledger.json`. Weigh the real pig, then adjust `FIXED_GRAMS`, `RULES` or `WIRING_ALLOWANCE_G` in `build_pig.py` and rebuild.
- **Excluded parts:** battery parts, superseded boards (DORHEA ESP32 and DFPlayer), the stand and cradle, the settling frame, the service cover and archived bodies. They are listed in `EXCLUDE`.
- **Servo model (MG996R at 6.0 V):** a position servo with a 1.08 N·m stall-torque cap and a stiffness of 12 N·m/rad, which gives full torque at about 5° of error. Commands are slew-limited to 400°/s and sent in 50 Hz frames. Gearbox backlash (about 1–2° on MG996Rs), deadband, voltage sag and heating are **not** modelled.
- **Contacts:** convex hulls of the torso and each leg link touch the floor only, with friction 0.6. The legs never collide with each other or with the body, so the joint limits are what keep them apart.
- **Not modelled:** the tether cable pulling on the pig, a soft or compliant surface, and the head being driven during walking (it is held at 0°).

## Current results (CAD limits; not yet re-run with the measured servo calibration)

- **Neutral standing pose:** front hips −12.25°, front knees +4.5°, rear hips +5.5° and rear knees +2.25°. This puts the front hooves 18 mm forward and the rear hooves 12 mm back of the CAD stance, at the full 103 mm hoof depth, with a body height of 90 mm and 78 mm of belly clearance. Holding torque is ≤7% of stall. The pig can lean about 35° before tipping, and the hooves stay 69 mm inside the support edge. Every joint keeps at least 22° of headroom in both directions. It stays standing on a 26° fore-aft tilt and a 30° sideways tilt. (CAD zero itself also stands, with less margin: 54 mm.)
- **Crawl walk** (`anims/walk_crawl.json`: 24 mm stride, 10 mm lift, 2.4 s cycle, body 4 mm lower): about 10 mm/s forward in simulation, with the body tilting at most 1.4°. The peak servo load is 26% of stall, in the knees.
- **Reach is the main limit.** The knee's ±28° range means the hoof can be raised only about 14 mm below the neutral depth, so lift height and body drop share that budget, which `gait.py` checks.
- These are simulation results. Friction, the real mass, servo slop and the tether will change them. Try each new pose on the bench with the pig supported first.
