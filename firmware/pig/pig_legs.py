# pig_legs.py (demo build Dec 9, comments stripped to keep the radio update short; full source in the repo)
# Touch fix: the long touch wire reads far above the old 200-count threshold. Raise the pig program's
# detector thresholds (it already exists when this module is imported), and space out head shakes.
try:
    import sys
    _t = getattr(sys.modules.get('pig_main'), 'touch', None)
    if _t is not None:
        _t.press, _t.release, _t.hold_ms = 2500, 1200, 250
except Exception:
    pass
PWM_FREQ = 50
STEER_FULL = 60
WALK_MIN = 20
FAST_Y = 45
FRAME_S = 0.04
SPEED = {'medium': 2.0, 'fast': 1.5}
HEAD_CH = 9
HEAD_CENTRE_US = 1500
HEAD_SHAKE = ((0.0, 1500), (0.25, 1250), (0.5, 1750), (0.75, 1250), (1.0, 1750), (1.25, 1500))
# Head calibration over the radio (Dec 9): an optional /head.txt, sent as a tiny update, e.g.
#   hold 1600            -> the head holds this pulse (jogging to find the end points)
#   range 1100 1900 1450 -> left end, right end, centre: the head rests at the centre and shakes
#                           to 70 % of the way toward each end
def _head_cfg(path='/head.txt'):
    global HEAD_CENTRE_US, HEAD_SHAKE
    try:
        w = open(path).read().split()
    except OSError:
        return None
    try:
        if w[0] == 'hold':
            HEAD_CENTRE_US = int(w[1])
            HEAD_SHAKE = ((0.0, HEAD_CENTRE_US), (0.1, HEAD_CENTRE_US))
            return 'hold'
        if w[0] == 'range':
            lo, hi, c = int(w[1]), int(w[2]), int(w[3])
            a, b = c + int(0.7 * (lo - c)), c + int(0.7 * (hi - c))
            HEAD_CENTRE_US = c
            HEAD_SHAKE = ((0.0, c), (0.25, a), (0.5, b), (0.75, a), (1.0, b), (1.25, c))
            return 'range'
    except (IndexError, ValueError):
        pass
    return None
HEAD_MODE = _head_cfg()
# Leg trims over the radio (Dec 10): optional /trim.txt, one 'JOINT US' per line, e.g. 'FL_hip 40'.
# Adds that many microseconds to the joint's pulse everywhere (stand, walk, moves). For FL_hip, + = back.
JOINT_NAMES = ('FL_hip', 'FL_knee', 'FR_hip', 'FR_knee', 'RL_hip', 'RL_knee', 'RR_hip', 'RR_knee')
TRIM = [0] * 8


def _trim_cfg(path='/trim.txt'):
    try:
        for _l in open(path).read().split('\n'):
            _w = _l.split()
            if len(_w) == 2 and _w[0] in JOINT_NAMES:
                TRIM[JOINT_NAMES.index(_w[0])] = max(-250, min(250, int(_w[1])))
    except (OSError, ValueError):
        pass


# Touch tuning + reaction (Dec 10): optional /touch.txt, applied live like head.txt. One setting per line:
#   press 2500 / release 1200 / hold 250   detector counts above baseline, and ms held before it counts
#   react look | turn | shake | off        look = left, right, small wiggle (~4 s); turn = one slow turn and back
#   amp 150 / secs 2.0                     turn size (us, + = left) and total time of the turn
#   body 1.0                               size of the gentle body move (0 = head only; never above 1.5)
TOUCH_CFG = {'press': 1400, 'release': 700, 'hold': 80, 'react': 'look', 'amp': 150, 'secs': 2.0, 'body': 1.5}
# Body moves on a touch (Dec 10), checked in the sim (software/sim/anims/pet_*.json, animate.py):
# standing = slow side-to-side sway, hooves planted (tilt 0.8 deg, 17 % stall torque);
# lying = front hooves knead in turn, body stays down (tilt 0.6 deg, 22 %). Offsets in us from the pose.
PET_STAND = ((0, (0, 0, 0, 0, 0, 0, 0, 0)), (1.0, (41, -86, 0, 0, 45, -84, 0, 0)), (2.2, (0, 0, -41, 86, 0, 0, -45, 84)),
             (3.4, (29, -61, 0, 0, 32, -60, 0, 0)), (4.4, (0, 0, 0, 0, 0, 0, 0, 0)))
PET_LIE = ((0, (0, 0, 0, 0, 0, 0, 0, 0)), (0.9, (0, -67, 0, 0, 0, 0, 0, 0)), (1.8, (0, 0, 0, 67, 0, 0, 0, 0)),
           (2.7, (0, -67, 0, 0, 0, 0, 0, 0)), (3.6, (0, 0, 0, 0, 0, 0, 0, 0)))


def _touch_cfg(path='/touch.txt'):
    try:
        for _l in open(path).read().split('\n'):
            _w = _l.split()
            if len(_w) == 2 and _w[0] in TOUCH_CFG:
                TOUCH_CFG[_w[0]] = _w[1] if _w[0] == 'react' else float(_w[1])
    except (OSError, ValueError):
        pass
    try:
        import sys
        _t = getattr(sys.modules.get('pig_main'), 'touch', None)
        if _t is not None:
            _t.press, _t.release, _t.hold_ms = int(TOUCH_CFG['press']), int(TOUCH_CFG['release']), int(TOUCH_CFG['hold'])
    except Exception:
        pass


_touch_cfg()


# Servo board channel per joint (Dec 10): optional /channels.txt, one 'JOINT CHANNEL' per line, e.g. 'FR_hip 7',
# read at start-up only. For servo plugs that were swapped when the pig was put back together.
def _chan_cfg(t):
    try:
        for _l in open('/channels.txt').read().split('\n'):
            _w = _l.split()
            if len(_w) == 2 and _w[0] in JOINT_NAMES and 1 <= int(_w[1]) <= 15 and int(_w[1]) != HEAD_CH:
                t.CHANNELS[JOINT_NAMES.index(_w[0])] = int(_w[1])
    except (OSError, ValueError):
        pass
    if len(set(t.CHANNELS)) != len(t.CHANNELS):
        raise ValueError('channels.txt gives two joints the same channel')
    print('PIG  legs channels:', t.CHANNELS)


# LIVE changes (Dec 10): send head.txt / trim.txt with "ota_push.py --no-commit". The pig checks and stages
# them as /ota/<name>.new without restarting; this module applies them at once and keeps them.
def _take_live(name):
    import os
    new = '/ota/' + name + '.new'
    try:
        os.stat(new)
    except OSError:
        return None
    try:
        try:
            os.remove('/' + name)
        except OSError:
            pass
        os.rename(new, '/' + name)
    except OSError:
        return new  # drive not writable: still apply it from the staged file
    return '/' + name
try:
    for _l in open('/trim.txt').read().split('\n'):
        _w = _l.split()
        if len(_w) == 2 and _w[0] in JOINT_NAMES:
            TRIM[JOINT_NAMES.index(_w[0])] = max(-250, min(250, int(_w[1])))
except (OSError, ValueError):
    pass

def _clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v

def _sample(tab, p):
    n = len(tab)
    q = p * n
    k = int(q) % n
    f = q - int(q)
    a, b = (tab[k], tab[(k + 1) % n])
    return [a[i] + (b[i] - a[i]) * f for i in range(8)]

class Legs:

    def __init__(self, tables, invert_y=False, invert_x=False):
        _chan_cfg(tables)
        t = tables
        self.t = t
        self.sets = {'medium': dict(period=t.MEDIUM_PERIOD, walk=t.MEDIUM_WALK, left=t.MEDIUM_LEFT, right=t.MEDIUM_RIGHT, spin_left=t.MEDIUM_SPIN_LEFT, spin_right=t.MEDIUM_SPIN_RIGHT), 'fast': dict(period=t.FAST_PERIOD, walk=t.FAST_WALK, left=t.FAST_LEFT, right=t.FAST_RIGHT, spin_left=t.FAST_SPIN_LEFT, spin_right=t.FAST_SPIN_RIGHT)}
        rate = 0.0
        for st in self.sets.values():
            for key in ('walk', 'left', 'right', 'spin_left', 'spin_right'):
                tab = st[key]
                for k in range(len(tab)):
                    a, b = (tab[k], tab[(k + 1) % len(tab)])
                    rate = max(rate, max((abs(a[i] - b[i]) for i in range(8))) / FRAME_S)
        self.rate = max(250.0, rate * 1.3 * 2.0)
        self.iy = -1 if invert_y else 1
        self.ix = -1 if invert_x else 1
        self.pca = None
        self.cur = None
        self.p = 0.0
        self.last_s = None
        self.mode = 'off'
        self.error = None
        self.enabled = True
        self.head_t = None
        self.action = None
        self.action_t = 0.0
        self.lying = False
        self.ACTIONS = {'dance': t.DANCE, 'oink': t.WIGGLE}

    def request(self, event):
        if self.cur is None or self.action is not None:
            return False
        if event == 'stand_lie':
            self.action = ('stand up' if self.lying else 'lie down', self.t.STAND_UP if self.lying else self.t.LIE_DOWN)
        elif event in self.ACTIONS and (not self.lying):
            self.action = ({'dance': 'dance', 'oink': 'wiggle'}[event], self.ACTIONS[event])
        else:
            return False
        self.action_t = 0.0
        return True

    def attach(self, i2c):
        # Dec 10: HOLD THE POSE THROUGH A RESTART. The servo board keeps its pulses while the ESP32 restarts, so
        # if it is already running at 50 Hz with sensible leg pulses, keep them (no limp-then-snap) and carry on
        # from there. Only a cold power-up (board asleep, no pulses) starts with the legs off as before.
        from adafruit_pca9685 import PCA9685
        pca = PCA9685(i2c)
        held = None
        try:
            pca.mode1_reg = 0x20  # register auto-increment on (multi-byte pulse reads/writes), oscillator running
            want = round(25000000 / 4096 / PWM_FREQ) - 1
            if pca.prescale_reg == want:
                us = [pca.channels[ch].duty_cycle * 1000000 / (65535 * PWM_FREQ) for ch in self.t.CHANNELS]
                if all(600 <= u <= 2400 for u in us):
                    held = [us[i] - TRIM[i] for i in range(8)]
        except Exception:
            held = None
        if held is None:
            pca.frequency = PWM_FREQ
            for ch in self.t.CHANNELS:
                pca.channels[ch].duty_cycle = 0
        self.pca = pca
        if held is not None:
            self.cur = held
            self.recover = True  # first moves from the held pose go slowly
            lie = self.t.LIE_DOWN[-1]
            self.lying = max(abs(held[i] - lie[i]) for i in range(8)) < 80
            print('PIG  legs: held the pose through the restart', 'LYING' if self.lying else '', [int(v) for v in held])
        self._head(HEAD_CENTRE_US)

    def _head(self, us):
        self.pca.channels[HEAD_CH].duty_cycle = int(us * 65535 * PWM_FREQ // 1000000)

    def head_shake(self):  # called by the pig program on a touch
        if self.pca is not None and self.head_t is None and (self.last_s or 0) - getattr(self, 'shook', -9) >= 3:
            react = TOUCH_CFG['react']
            if react == 'shake':
                self.head_seq = HEAD_SHAKE
            elif react == 'turn':
                c, a, T = HEAD_CENTRE_US, int(TOUCH_CFG['amp']), max(0.6, TOUCH_CFG['secs'])
                self.head_seq = ((0.0, c), (0.4 * T, c + a), (0.6 * T, c + a), (T, c))
            elif react == 'look':  # Dec 10: look one way, then the other, then a small happy wiggle, ~4 s
                c, a = HEAD_CENTRE_US, int(TOUCH_CFG['amp'])
                w = a // 3
                self.head_seq = ((0.0, c), (0.7, c + a), (1.1, c + a), (2.1, c - a), (2.5, c - a), (3.1, c),
                                 (3.35, c + w), (3.6, c - w), (3.85, c + w), (4.1, c - w), (4.4, c))
            else:
                return
            self.shook = self.last_s or 0
            self.head_t = 0.0
            try:
                self.pet()
            except Exception as exc:
                self.error = str(exc)

    def pet(self):
        # Only from a still pose, never while stopped, walking or doing another move.
        k = min(1.5, max(0.0, TOUCH_CFG.get('body', 1.0)))
        if not k or not getattr(self, 'ready', False) or self.cur is None or self.action is not None:
            return False
        if self.mode not in ('stand', 'lying'):
            return False
        base = list(self.t.LIE_DOWN[-1]) if self.lying else list(self.t.STAND_US)
        kf = PET_LIE if self.lying else PET_STAND
        rows = []
        n = int(kf[-1][0] / FRAME_S)
        for f in range(n + 1):
            t = f * FRAME_S
            j = 1
            while j < len(kf) - 1 and kf[j][0] < t:
                j += 1
            (t0, a), (t1, b) = kf[j - 1], kf[j]
            u = _clamp((t - t0) / (t1 - t0), 0.0, 1.0)
            u = u * u * (3 - 2 * u)
            rows.append([base[i] + k * (a[i] + (b[i] - a[i]) * u) for i in range(8)])
        rows[-1] = base
        self.action = ('pet', rows)
        self.action_t = 0.0
        return True

    def _write(self, pulses):
        for i, (ch, us) in enumerate(zip(self.t.CHANNELS, pulses)):
            us = max(500, min(2500, us + TRIM[i]))
            self.pca.channels[ch].duty_cycle = int(us * 65535 * PWM_FREQ // 1000000)

    def _live(self, now_s):
        if now_s - getattr(self, 'live_s', -9) < 0.5:
            return
        self.live_s = now_s
        p = _take_live('head.txt')
        if p:
            _head_cfg(p)
            self.head_t = None
            if self.pca is not None:
                self._head(HEAD_CENTRE_US)
            print('PIG  head changed live:', HEAD_CENTRE_US)
        p = _take_live('trim.txt')
        if p:
            for i in range(8):
                TRIM[i] = 0
            _trim_cfg(p)
            if self.pca is not None and self.cur is not None:
                self._write(self.cur)
            print('PIG  trims changed live:', TRIM)
        p = _take_live('touch.txt')
        if p:
            _touch_cfg(p)
            print('PIG  touch changed live:', TOUCH_CFG)

    def update(self, now_s, ready, walk_intent, x, y):
        try:
            self._live(now_s)
        except Exception as exc:
            self.error = str(exc)
        dt = 0.0 if self.last_s is None else min(0.1, now_s - self.last_s)
        self.last_s = now_s
        if self.pca is None:
            self.mode = 'no PCA9685'
            return self.mode
        if self.head_t is not None:
            try:
                self.head_t += dt
                seq = getattr(self, 'head_seq', HEAD_SHAKE)
                k = 1
                while k < len(seq) - 1 and seq[k][0] < self.head_t:
                    k += 1
                (t0, a), (t1, b) = (seq[k - 1], seq[k])
                u = _clamp((self.head_t - t0) / (t1 - t0), 0.0, 1.0)
                u = u * u * (3 - 2 * u)  # ease in and out: no jerk at the ends
                self._head(a + (b - a) * u)
                if self.head_t >= seq[-1][0]:
                    self._head(HEAD_CENTRE_US)
                    self.head_t = None
            except Exception as exc:
                self.error = str(exc)
                self.head_t = None
        self.ready = ready
        try:
            if not ready:
                self.action = None if self.action and self.action[0] == 'pet' else self.action  # never resume a pet after STOP
                if self.cur is not None:
                    self.mode = 'FROZEN (STOP)'
                else:
                    self.mode = 'waiting for first READY'
                return self.mode
            if self.cur is None:
                self.cur = [float(v) for v in self.t.STAND_US]
                self._write(self.cur)
                self.mode = 'stand (first move)'
                return self.mode
            if self.action is not None:
                name, tab = self.action
                self.action_t += dt
                k = int(self.action_t / FRAME_S)
                if k >= len(tab):
                    if name == 'lie down':
                        self.lying = True
                    elif name == 'stand up':
                        self.lying = False
                    self.action = None
                    target = list(tab[-1]) if self.lying else self.t.STAND_US
                else:
                    target = tab[k]
                self.mode = name if self.action is not None else 'lying' if self.lying else 'stand'
                return self._follow(target, dt)
            if self.lying:
                self.mode = 'lying'
                return self._follow(self.t.LIE_DOWN[-1], dt)
            fwd = self.iy * y
            side = self.ix * x
            if walk_intent and (abs(fwd) >= WALK_MIN or abs(side) >= WALK_MIN):
                st = self.sets['fast' if abs(fwd) >= FAST_Y else 'medium']
                if abs(fwd) < WALK_MIN:
                    st = self.sets['fast']
                    tab = st['spin_right'] if side < 0 else st['spin_left']
                    target = _sample(tab, self.p)
                    sign = 1
                    name = 'turn ' + ('left' if side < 0 else 'right')
                else:
                    sign = -1 if fwd < 0 else 1
                    target = _sample(st['walk'], self.p)
                    w = _clamp(abs(side) / STEER_FULL, 0.0, 1.0) if abs(side) >= WALK_MIN else 0.0
                    if w:
                        tab, legs = (st['right'], (2, 3, 6, 7)) if side < 0 else (st['left'], (0, 1, 4, 5))
                        o = _sample(tab, self.p)
                        for i in legs:
                            target[i] += (o[i] - target[i]) * w
                    name = ('back' if sign < 0 else 'walk') + (' fast' if st is self.sets['fast'] else '') + ('' if not w else ' left' if side < 0 else ' right')
                if self.mode.split(' ')[0] in ('walk', 'back', 'turn'):
                    mult = SPEED['fast'] if st is self.sets['fast'] else SPEED['medium']
                    self.p = (self.p + sign * dt * mult / st['period']) % 1.0
                self.mode = name
            else:
                target = self.t.STAND_US
                self.mode = 'stand'
            return self._follow(target, dt)
        except Exception as exc:
            self.error = str(exc)
            self.mode = 'I2C error'
        return self.mode

    def _follow(self, target, dt):
        try:
            if getattr(self, 'recover', False):
                self.recover_s = getattr(self, 'recover_s', 0.0) + dt
                if self.recover_s > 4.0:
                    self.recover = False
            step = (300.0 if getattr(self, 'recover', False) else self.rate) * dt
            moved = False
            for i in range(8):
                d = _clamp(target[i] - self.cur[i], -step, step)
                if d:
                    self.cur[i] += d
                    moved = True
            if moved:
                self._write(self.cur)
            else:
                self.recover = False
            self.error = None
        except Exception as exc:
            self.error = str(exc)
            self.mode = 'I2C error'
        return self.mode
