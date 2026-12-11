# Robo-Pig bill of materials (as built, Dec 2026)

One pig and one controller. Prices are what we paid on Amazon in Dec 2026 (per pack, before tax). "stock" = from our maker space; "owned" = the team already had it. The Amazon order was $126.60 before tax, including the IMU and speaker that were later cut.

Status: **used** = in the finished build; **optional** = works without it; **NOT fitted** = bought but cut from this version; **CONFIRM** = exact counts still to be filled in from the pig assembly guide; **recommended** = not required, but makes the build easier; **as needed** = depends on your layout.


## Pig electronics

| Qty | Item | Spec | Used for | Source | Price | Status |
| ---: | --- | --- | --- | --- | ---: | --- |
| 1 | YD-ESP32-S3 N16R8 board | VCC-GND Studio, CircuitPython 10.3.2 | pig brain | owned |  | used |
| 1 | Screw-terminal breakout for the ESP32 board | 44-pin, DevKitC-1 pin order | easier power wiring | owned |  | recommended |
| 1 | PCA9685 16-channel servo board | Adafruit 815 layout or clone, I2C 0x40 | drives 9 servos | owned |  | used |
| 8 | MG996R servo | metal gear, 4.8-6.6 V, with discs and screws | leg hips and knees | owned |  | used |
| 1 | MS60 servo + horn | small servo | head turn (PCA channel 9) | owned |  | used |
| 1 | [Nuofany UBEC-8A](https://www.amazon.com/dp/B0CN3429PF) | 6-36 V in; 5.2/6.0/7.4/8.4 V out; 8 A cont / 16 A peak; 2 output pairs; rocker switch | leg + head supply at 6.0 V; rocker = LEG POWER | Amazon | $18.99 | used |
| 1 | [UBEC 5 V 5 A (2-pack)](https://www.amazon.com/dp/B0D97FH1JS) | 5.5-35 V in | ESP32 supply | Amazon | $9.99 | used (1 of 2) |
| 1 | [BTF-LIGHTING 12 V 6 A 72 W adapter](https://www.amazon.com/dp/B01D8FLU1Q) | ETL listed, Class 2, 5.5x2.1 plug, includes a 5.5x2.1 screw-terminal female jack | tether supply + pig jack | Amazon | $21.99 | used |
| 1 | [18 AWG 5.5x2.1 extension, 15 ft (4.6 m)](https://www.amazon.com/dp/B0C1CRPP2G) | male to female | tether | Amazon | $11.90 | used |
| 1 | Inline blade-fuse holder + 7.5 A blade fuse | covered holder, 14 AWG leads | tether + lead | stock |  | used |
| 1 | Switched power strip |  | adult master OFF at the wall | stock |  | used |
| 1 | Conductive PLA (Proto-pasta) | about 3.7 m | touch spot on the back | stock |  | used (touch reaction off in software) |
|  | Servo extension leads 300 mm |  | where servo leads are short | stock |  | as needed |
|  | 18 AWG wire (jack, fuse, converter inputs), 22 AWG wire (5 V to the ESP32), jumper wires (signals) |  | pig wiring | stock |  | used |
| 1 | [Arduino Modulino Movement ABX00101](https://www.amazon.com/dp/B0F8S7SD2T) | LSM6DSOX IMU | tilt sensing | Amazon | $11.80 | bought, NOT fitted |
| 1 | [uxcell 28 mm 8 ohm 1 W speaker (2-pack)](https://www.amazon.com/dp/B0826551ZZ) | PH2.0 lead | sound | Amazon | $7.19 | bought, NOT fitted |
| 1 | MAX98357A I2S amplifier |  | sound | stock |  | NOT fitted |

## Pig hardware

| Qty | Item | Spec | Used for | Source | Price | Status |
| ---: | --- | --- | --- | --- | ---: | --- |
| 8 | [693ZZ bearing 3x8x4 mm (10-pack)](https://www.amazon.com/dp/B0DY12SPC4) |  | leg axles | Amazon | $5.79 | used |
| 8 | [M3x12 clevis pin with cotter pin (10-pack)](https://www.amazon.com/dp/B0F8VW3VCB) | uxcell | leg axles | Amazon | $6.49 | used |
| 16 | [M3x10 countersunk hex socket screw (50-pack)](https://www.amazon.com/dp/B0H3GL2FSM) |  | hip shoes | Amazon | $5.99 | used |
|  | Heat-set inserts M2x4, M2x3, M3x5.7, M2.5x5.7 | ruthex | see assembly guide | stock |  | CONFIRM counts in the assembly guide |
|  | M3x16, M3x12, M3x40 button/socket screws, M2.5x12, M2x6, M2x8, M3 square and hex nuts, M2/M3 washers |  | see assembly guide | stock |  | CONFIRM counts in the assembly guide |

## Controller

| Qty | Item | Spec | Used for | Source | Price | Status |
| ---: | --- | --- | --- | --- | ---: | --- |
| 1 | YD-ESP32-S3 N16R8 board | male headers, pins down | controller brain | owned |  | used |
| 1 | KY-023 analog joystick module |  | joystick | stock |  | used |
| 1 | [APIELE 19 mm latching push button 1NO1NC](https://www.amazon.com/dp/B083QLPQFF) | red, 12 V LED ring (not connected), plug-in harness | Stop | Amazon | $9.99 | used |
| 3 | [3.5 mm panel jacks (6-pack)](https://www.amazon.com/dp/B0D2XKGM5P) | 3-lug stereo type | switch ports | Amazon | $8.99 | used |
| 3 | [Gebildet 8 mm metal LED lamps (5-pack)](https://www.amazon.com/dp/B09L7W7HKL) | 3-9 V; green, amber, red | status lamps | Amazon | $7.49 | used |
| 1 | KCD1 round rocker switch 20 mm | 2 leads | battery ON/OFF | stock |  | used |
| 1 | 3 x AA battery holder, open top, with leads |  | power | stock |  | used (meter its polarity) |
| 3 | Alkaline AA cells | exactly 3, not NiMH | power | stock |  | used |
| 3 | WAGO 221-415 lever connector | 5-port | ground bus | stock |  | used |
| 16 | Female-female jumper wires 20 cm |  | board and joystick connections | stock |  | used |
| 5 | Kadrick M3x6 heat-set insert | 4.5 mm knurl | 4 shell corners + door post | stock |  | used |
| 1 | Kadrick M3x5 heat-set insert |  | grip hub D-peg | stock |  | used |
| 1 | Kadrick M3x3 heat-set insert |  | grip hub side | stock |  | used |
| 5 | M3x10 button-head screw |  | 4 plate corners + battery door | stock |  | used |
| 5 | M3x8 screw |  | 4 joystick posts (self-tapping) + 1 grip lock | stock |  | used |
| 2 | M3x4 button-head screw + 2 M3 hex nuts | button head only | battery holder to door (or super glue) | stock |  | used |
| 1 | M3x5 grub (set) screw |  | hub onto the thumb cap | stock |  | used |
| 4 | Latex-free non-slip pads (Dycem) or latex-free stick-on feet |  | base corners | stock |  | used |
| 1 | Latex-free hook-and-loop (VELCRO or 3M Dual Lock) |  | hold the controller on the tray | stock |  | used |
|  | CA glue, hot glue, 1 mm foam tape, heat-shrink, 22-24 AWG black wire |  |  | stock |  | used |
| 1 | "Switch OFF before USB" label |  | next to the USB-C slot | stock |  | used |

## Filament

| Qty | Item | Spec | Used for | Source | Price | Status |
| ---: | --- | --- | --- | --- | ---: | --- |
| about 1.6 kg | Bambu PLA Matte |  | pig + controller prints | stock |  | used |

## Accessibility switches

| Qty | Item | Spec | Used for | Source | Price | Status |
| ---: | --- | --- | --- | --- | ---: | --- |
|  | Standard 3.5 mm mono accessibility switches |  | student's own switches | school's existing |  | not bought |

CSV version: `BOM.csv`.
