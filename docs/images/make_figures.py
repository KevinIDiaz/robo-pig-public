"""Draw the as-built wiring figures (Dec 10) as SVG + PNG."""
import sys, cairosvg, pathlib
OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
F = "font-family='Arial, Helvetica, sans-serif'"

def svg(w, h, body, title):
    return (f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}' viewBox='0 0 {w} {h}'>"
            f"<rect width='100%' height='100%' fill='white'/>"
            f"<text x='20' y='34' {F} font-size='22' font-weight='bold'>{title}</text>{body}</svg>")

def box(x, y, w, h, label, fill='#f2f2f2', sub=None):
    s = f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='8' fill='{fill}' stroke='#333' stroke-width='2'/>"
    s += f"<text x='{x+w/2}' y='{y+22}' {F} font-size='15' font-weight='bold' text-anchor='middle'>{label}</text>"
    if sub:
        for i, line in enumerate(sub.split('|')):
            s += f"<text x='{x+w/2}' y='{y+40+i*15}' {F} font-size='12' text-anchor='middle' fill='#444'>{line}</text>"
    return s

def pin(x, y, label, side='r'):
    anchor = 'start' if side == 'r' else 'end'
    dx = 8 if side == 'r' else -8
    return (f"<circle cx='{x}' cy='{y}' r='4' fill='#333'/>"
            f"<text x='{x+dx}' y='{y+4}' {F} font-size='12' text-anchor='{anchor}'>{label}</text>")

def wire(pts, color, label=None, lx=None, ly=None, w=3):
    d = 'M' + ' L'.join(f'{x},{y}' for x, y in pts)
    s = f"<path d='{d}' fill='none' stroke='{color}' stroke-width='{w}' stroke-linejoin='round'/>"
    if label:
        s += f"<text x='{lx}' y='{ly}' {F} font-size='11' fill='#222'>{label}</text>"
    return s

def note(x, y, lines, size=13):
    return ''.join(f"<text x='{x}' y='{y+i*18}' {F} font-size='{size}'>{t}</text>" for i, t in enumerate(lines))

def save(name, s):
    (OUT / f'{name}.svg').write_text(s, encoding='utf-8')
    cairosvg.svg2png(bytestring=s.encode(), write_to=str(OUT / f'{name}.png'), output_width=1800)

# ---------------- Controller (handset) ----------------
def gnd(x, y, label, side='l'):
    x2 = x - 40 if side == 'l' else x + 40
    anchor = 'end' if side == 'l' else 'start'
    tx = x2 - 6 if side == 'l' else x2 + 6
    return (wire([(x, y), (x2, y)], '#000') +
            f"<text x='{tx}' y='{y+4}' {F} font-size='12' font-weight='bold' text-anchor='{anchor}'>{label}</text>")
b = ''
bx, by, bw, bh = 470, 90, 200, 560
b += box(bx, by, bw, bh, 'YD-ESP32-S3', '#e8f0ff', 'controller board|(USB-C ports face|the right wall)')
L = {'3V3': 170, 'GPIO4': 205, 'GPIO6': 275, 'GPIO7': 310, 'GPIO5': 440, 'GPIO11': 550, 'GPIO12': 575, 'GPIO13': 600}
R = {'GND (a)': 170, 'GPIO1': 260, 'GPIO2': 300, 'GPIO42': 340, '5V': 520, 'GND (b)': 600}
for k, y in L.items(): b += pin(bx, y, k, 'r')
for k, y in R.items(): b += pin(bx + bw, y, k, 'l')
b += gnd(670, 170, 'to WAGO A', 'r')
b += box(60, 140, 200, 200, 'KY-023 joystick', '#fff4e0')
jp = {'+5V': 180, 'SW': 205, 'GND': 235, 'VRx': 275, 'VRy': 310}
for k, y in jp.items(): b += pin(260, y, k, 'l')
b += wire([(260, 180), (330, 180), (330, 170), (470, 170)], '#d22', '+5V pin to 3V3 (never 5V)', 290, 162)
b += wire([(260, 205), (470, 205)], '#888', 'SW', 360, 200)
b += wire([(260, 275), (470, 275)], '#2a2', 'VRx', 400, 268)
b += wire([(260, 310), (470, 310)], '#26c', 'VRy', 400, 303)
b += wire([(260, 235), (300, 235)], '#000') + f"<text x='305' y='239' {F} font-size='12' font-weight='bold'>to WAGO A</text>"
b += box(60, 380, 200, 120, 'Stop button', '#ffe5e5', 'APIELE 19 mm latching|blue + LED leads unused')
b += pin(260, 440, 'NC', 'l'); b += pin(260, 475, 'C', 'l')
b += wire([(260, 440), (470, 440)], '#cc0', 'yellow (NC) to GPIO5', 290, 432)
b += wire([(260, 475), (300, 475)], '#0a0') + f"<text x='305' y='479' {F} font-size='12' font-weight='bold'>green (C) to WAGO A</text>"
b += box(60, 520, 200, 140, '3 status lamps', '#eaffea', 'green = ready|amber = walking|red = no link')
for yy, lab in ((550, 'green + to GPIO11'), (575, 'amber + to GPIO12'), (600, 'red + to GPIO13')):
    b += wire([(260, yy), (470, yy)], '#0a8', lab, 290, yy - 4)
b += wire([(260, 640), (300, 640)], '#000') + f"<text x='305' y='644' {F} font-size='12' font-weight='bold'>3 minus legs to WAGO C</text>"
b += box(960, 220, 250, 160, '3 x 3.5 mm jacks (back wall)', '#f5e8ff', 'tip lug = signal|sleeve lug = ground|3rd lug unused')
b += wire([(670, 260), (960, 260)], '#93c', 'circle (Dance) tip to GPIO1', 700, 252)
b += wire([(670, 300), (960, 300)], '#93c', 'triangle (Lie/Stand) tip to GPIO2', 700, 292)
b += wire([(670, 340), (960, 340)], '#93c', 'square (spare) tip to GPIO42', 700, 332)
b += wire([(1085, 380), (1085, 410)], '#000') + f"<text x='1095' y='405' {F} font-size='12' font-weight='bold'>3 sleeves to WAGO B</text>"
b += box(960, 470, 250, 100, '3 x AA holder (alkaline)', '#fffbd6', 'METER IT FIRST: our lead|colours were reversed')
b += box(960, 630, 250, 60, 'KCD1 rocker switch', '#fffbd6')
b += wire([(960, 520), (670, 520)], '#d22', 'holder + to 5V pin', 720, 512)
b += wire([(1085, 570), (1085, 630)], '#000', 'holder minus', 1095, 605)
b += wire([(960, 660), (900, 660), (900, 600), (670, 600)], '#000', 'switch output to GND (b), NOT the WAGO', 690, 592)
b += box(330, 700, 520, 80, 'Ground bus: 3 WAGO 221-415, linked A - B - C', '#eee', 'A: joystick GND, Stop green (C), board GND (a)|B: the 3 jack sleeves      C: the 3 lamp minus legs')
b += note(20, 820, ['Rules: switch OFF before plugging in USB (no diode). Joystick "+5V" goes to 3V3. All inputs use the board\'s internal pull-ups,',
                    'so a switch only has to connect its pin to ground. Stop is wired to NC: pressing it OR a broken wire reads as STOP.',
                    'GND (a) and GND (b) are two different GND pins on the board. The square jack is wired but does nothing in the current firmware.',
                    'Pin sides in this drawing are for clarity only: find each pin by its silkscreen label on the board.'])
save('controller_wiring', svg(1240, 910, b, 'Robo-Pig controller wiring (as built, Dec 2026)'))

# ---------------- Pig power ----------------
b = ''
b += box(20, 70, 190, 70, 'Wall outlet', '#eee', 'switched power strip|= master OFF')
b += box(260, 70, 210, 70, '12 V 6 A adapter', '#eee', 'Class 2, 5.5 x 2.1 mm plug')
b += box(520, 70, 220, 70, 'Tether 4.6 m 18 AWG', '#eee', '5.5 x 2.1 mm extension')
b += box(790, 70, 210, 70, 'Jack in the pig', '#eee', 'screw-terminal 5.5 x 2.1')
b += wire([(210, 105), (260, 105)], '#000'); b += wire([(470, 105), (520, 105)], '#000'); b += wire([(740, 105), (790, 105)], '#000')
b += box(790, 190, 210, 60, '7.5 A blade fuse', '#ffe5e5', 'in the + lead')
b += wire([(895, 140), (895, 190)], '#d22', '+12 V', 905, 170)
b += box(470, 300, 250, 90, '5 V 5 A UBEC', '#e8f0ff', 'always on|cut off its plug, screw or solder')
b += box(900, 300, 300, 110, 'Nuofany UBEC-8A', '#ffe5c0', 'jumper on 6.0 V (METER IT)|its rocker = LEG POWER switch|two output pairs')
b += wire([(895, 250), (895, 275), (595, 275), (595, 300)], '#d22')
b += wire([(895, 275), (1050, 275), (1050, 300)], '#d22')
b += box(470, 460, 250, 110, 'Pig YD-ESP32-S3', '#e8f0ff', '5V + GND pins|(screw-terminal breakout)')
b += wire([(595, 390), (595, 460)], '#d22', '5 V', 605, 430)
b += box(860, 460, 380, 150, 'PCA9685 servo board', '#fff4e0', 'V+ screw terminal: OUT pair 1|channel 0 header V+/GND: OUT pair 2|(signal pin of ch 0 left empty)|both ends feed the same 6 V rail')
b += wire([(1000, 410), (1000, 460)], '#d22', 'pair 1', 1010, 440)
b += wire([(1120, 410), (1120, 460)], '#d22', 'pair 2', 1130, 440)
b += note(20, 650, ['All grounds are common: jack minus, both UBEC minus leads, the ESP32 GND and the PCA9685 GND.',
                    'Servo current returns to the 8 A UBEC, never through the ESP32.',
                    'Cutoffs: power strip (everything), unplugging the tether (everything), UBEC-8A rocker (legs and head only).',
                    'Never connect the pig board\'s USB while the tether is plugged in.',
                    'Before connecting any servo: meter the UBEC-8A output and confirm 6.0 V (its jumper also offers 7.4 and 8.4 V).'])
save('pig_power', svg(1260, 760, b, 'Robo-Pig pig power (as built, Dec 2026)'))

# ---------------- Pig signals / servo channels ----------------
b = ''
b += box(40, 80, 260, 330, 'Pig YD-ESP32-S3', '#e8f0ff')
pp = {'3V3': 130, 'GND': 165, 'GPIO8 (SDA)': 200, 'GPIO9 (SCL)': 235, 'GPIO7 (OE)': 270, 'GPIO14 (touch)': 340}
for k, y in pp.items(): b += pin(300, y, k, 'l')
b += box(560, 80, 300, 220, 'PCA9685 control header', '#fff4e0', 'VCC  GND  SDA  SCL  OE')
cp = {'VCC': 130, 'GND': 165, 'SDA': 200, 'SCL': 235, 'OE': 270}
for k, y in cp.items(): b += pin(560, y, k, 'r')
for k in cp: b += wire([(300, pp[{'VCC': '3V3', 'GND': 'GND', 'SDA': 'GPIO8 (SDA)', 'SCL': 'GPIO9 (SCL)', 'OE': 'GPIO7 (OE)'}[k]]), (560, cp[k])], '#555', None)
b += note(330, 120, ['VCC to 3V3, never 5V'], 11)
b += wire([(300, 340), (470, 340)], '#93c', 'to the touch spot on the back', 320, 332) + f"<text x='478' y='344' {F} font-size='12'>(back)</text>"
b += note(60, 650, ['GPIO14 touch wire: copper-taped to the', 'conductive-PLA spot on the back, hot glue over it.', 'Touch reaction is off in the current software;', 'the wire can stay connected.'], 12)
rows = [('0', 'power feed: UBEC-8A OUT pair 2 (V+ and GND only)'), ('1', 'front-left hip'), ('2', 'front-left knee'),
        ('3', 'rear-left hip'), ('4', 'rear-left knee'), ('5', 'front-right hip'), ('6', 'front-right knee'),
        ('7', 'rear-right hip'), ('8', 'rear-right knee'), ('9', 'head servo (MS60)'), ('10-15', 'empty')]
b += box(560, 330, 640, 50 + 26 * len(rows), 'PCA9685 servo headers (brown = GND at the board edge, red = V+, orange = signal)', '#fff')
for i, (ch, what) in enumerate(rows):
    y = 400 + 26 * i
    b += f"<text x='590' y='{y}' {F} font-size='14' font-weight='bold'>ch {ch}</text><text x='680' y='{y}' {F} font-size='14'>{what}</text>"
b += note(40, 720, ['Not fitted in this version: speaker + MAX98357A amplifier, Modulino IMU. Their pins (GPIO38-42, I2C IMU) stay unused.',
                    'The firmware holds OE HIGH (all servo outputs off) from power-up until it is ready. On STOP the legs freeze where they are.'])
save('pig_signals_and_servo_channels', svg(1240, 780, b, 'Robo-Pig pig signals and servo channels (as built, Dec 2026)'))
print('done', sorted(p.name for p in OUT.iterdir()))
