# Our finished pig (December 15, 2026)

These are the files that run on **our** finished pig. They were tuned on the real pig, on carpet and on a hard floor.
The general version for a new build is in [`firmware/pig/`](../pig/). Files not listed here are the same in both.

| File | What is new compared with `firmware/pig/` |
| --- | --- |
| `pig_legs.py` | A walk that covers ground (about 26 cm in 15 s on carpet), a lower lie-down, a calm head, a more reliable touch, and no sudden drop after power-up |
| `pig_main.py` | The pig keeps standing through a software restart |
| `pig_dance.py` | The 25-second dance |
| `touch.txt` | Touch and walk settings (table below) |
| `trim.txt`, `channels.txt`, `head.txt` | Our pig's own small corrections |

## Before you use `pig_legs.py` on another pig

**It contains numbers measured on our pig.** With different servo horns they can push a leg into the body. Measure
yours first (see the calibration tools) and replace:

- `LIMITS_US`: the safe pulse range of each joint.
- `LIE_US`, `RUMP_US`: the lying pose and the step on the way up.
- `_G0`, `_GS`: each joint's zero pulse and direction, used by the new walk.

Until then, put `gait 0` in `touch.txt`. That uses the older walk from your own `pig_motion_tables.py`.

**Switch ports:** square = lie down / stand up, triangle = walk forward for 15 seconds, circle = dance.

## Walk settings in `touch.txt`

Each line is a name and a number. They can be sent over the radio with `ota_push.py COMx --no-commit touch.txt` and
work at once. The send puts the pig in Stop and pauses touch until the pig is switched off and on.

| Name | Meaning |
| --- | --- |
| `gait` | 1 = new walk, 0 = old walk |
| `step`, `lift` | step length and height, mm |
| `tall`, `front`, `rear` | standing height and where the front and rear hooves land, mm |
| `sway` | how far the body leans off a leg before it lifts, mm |
| `cycle`, `swing`, `phase` | seconds per cycle, share of it each hoof is in the air, timing between legs |
| `bias` | drift correction, + = left |
| `walk` | length of the triangle walk, seconds |

## What we learned

- On carpet, our first walk lifted the hooves only about 3 mm and slid in place. Longer steps, rear hooves placed
  further back, and leaning off each leg before lifting it fixed that.
- The simulator only agreed with the real pig once its servos were made slow, soft and a little loose.
- The small head servo buzzes when it moves fast or holds still. Slow turns with the signal off in between keep it quiet.
- The pig cannot feel which way it faces, so its walk wanders a few degrees. A motion sensor would be the next step.
