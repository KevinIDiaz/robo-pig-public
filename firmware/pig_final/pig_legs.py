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
                TRIM[JOINT_NAMES.index(_w[0])] = max(-900, min(900, int(_w[1])))
    except (OSError, ValueError):
        pass


# Touch tuning + reaction (Dec 10): optional /touch.txt, applied live like head.txt. One setting per line:
#   press 2500 / release 1200 / hold 250   detector counts above baseline, and ms held before it counts
#   react look | turn | shake | off        look = left, right, small wiggle (~4 s); turn = one slow turn and back
#   amp 150 / secs 2.0                     turn size (us, + = left) and total time of the turn
#   body 1.0                               size of the gentle body move (0 = head only; never above 1.5)
import math
TOUCH_CFG = {'press': 1400, 'release': 700, 'hold': 80, 'react': 'look', 'amp': 150, 'secs': 2.0, 'body': 1.5,
             'steer': 0.0, 'walk': 12.0,
             # live walk (gait 1 = on, 0 = the old walk); mm, except cycle = seconds per full cycle, swing/phase = shares of it
             'gait': 1.0, 'step': 40.0, 'lift': 14.0, 'tall': -1.0, 'front': 8.0, 'rear': -28.0, 'sway': 12.0, 'swing': 0.22, 'phase': 0.25,
             'cycle': 1.6, 'bias': 0.0}  # steer: walking bias, like pushing the stick right by that much (- = left); Dec 11
# Body moves on a touch (Dec 10), checked in the sim (software/sim/anims/pet_*.json, animate.py):
# standing = slow side-to-side sway, hooves planted (tilt 0.8 deg, 17 % stall torque);
# lying = front hooves knead in turn, body stays down (tilt 0.6 deg, 22 %). Offsets in us from the pose.
PET_STAND = ((0, (0, 0, 0, 0, 0, 0, 0, 0)), (1.0, (41, -86, 0, 0, 45, -84, 0, 0)), (2.2, (0, 0, -41, 86, 0, 0, -45, 84)),
             (3.4, (29, -61, 0, 0, 32, -60, 0, 0)), (4.4, (0, 0, 0, 0, 0, 0, 0, 0)))
PET_LIE = ((0, (0, 0, 0, 0, 0, 0, 0, 0)), (0.9, (0, 67, 0, 0, 0, 0, 0, 0)), (1.8, (0, 0, 0, -67, 0, 0, 0, 0)),
           (2.7, (0, 67, 0, 0, 0, 0, 0, 0)), (3.6, (0, 0, 0, 0, 0, 0, 0, 0)))  # Dec 14: knead backward (fold pose)


# Dec 15 touch fix. The recordings of Dec 10 show why the pig missed taps:
# 1. A firm touch drives the sensor to its maximum (65535). The old detector took 65535 for "not measured yet" and
#    skipped it, so a good touch only counted by luck, while the hand was arriving or leaving.
# 2. After a touch the quiet level stays ~2000 higher for a while. That is above the release level, so the pig
#    believed it was still being touched and ignored every tap for up to 30 s.
# This replaces the detector's update(): the maximum counts as a touch, release is judged against how strong the
# touch was, and the quiet level is measured again after every touch.
TOUCH_STUCK_MS = 5000
TOUCH_SETTLE_MS = 250
TOUCH_PATCHED = [0]


def _touch_step(d, now, raw):
    TOUCH_PATCHED[0] += 1
    if raw is None or raw <= 0:
        return d.touched
    if d.baseline is None:
        if raw < 65535:
            d._settling.append(raw)
            if len(d._settling) >= d.settle:
                d.baseline = sum(d._settling) // len(d._settling)
        return False
    d.delta = raw - d.baseline
    if d.touched:
        d.peak = max(d.peak, d.delta)
        if d.delta < max(d.release, d.peak // 2):
            d.touched = False
            d._above_since = None
            d.settle_until = now + TOUCH_SETTLE_MS
            d.events.append('release')
        elif now - d._touched_since >= TOUCH_STUCK_MS:
            d.baseline = raw
            d.touched = False
            d._above_since = None
            d.events.append('rebaseline')
        return d.touched
    if d.settle_until is not None:
        if now < d.settle_until:
            return False
        d.settle_until = None
        if d.delta < 6000:
            d.baseline = raw
            d.delta = 0
    if d.delta >= d.press:
        if d._above_since is None:
            d._above_since = now
        if now - d._above_since >= d.hold_ms:
            d.touched = True
            d._touched_since = now
            d.peak = d.delta
            d.events.append('touch')
        return d.touched
    d._above_since = None
    if d.delta < -d.press:  # quiet level set too high (a hand resting there for long): drop to it after 1 s
        if d.below_since is None:
            d.below_since = now
        if now - d.below_since >= 1000:
            d.baseline, d.below_since = raw, None
        return False
    d.below_since = None
    if d.delta < d.release and (d._last_track is None or now - d._last_track >= 50):
        d._last_track = now
        if raw >= d.baseline:
            d.baseline += (raw - d.baseline) // 64
        else:
            d.baseline -= (d.baseline - raw) // 32
    return False


def _touch_patch(d):
    d.peak, d.settle_until, d.below_since = 0, None, None
    n = TOUCH_PATCHED[0]
    d.update = lambda now, raw: _touch_step(d, now, raw)
    d.update(0, None)
    if TOUCH_PATCHED[0] == n:  # this Python ignores methods set on one object: set it on the class instead
        type(d).update = _touch_step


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
            if not TOUCH_PATCHED[0]:
                _touch_patch(_t)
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


# Dec 14: raw pulse limits per joint, measured on the ASSEMBLED pig (calib_dashboard.py, belly stops included).
# Every leg pulse is kept 5 us inside them, trims included, so no move can push a joint into the body.
HEAD_REST_S = 0.3  # s after its last move until the head servo's pulses stop (the gears hold the head)
LIMITS_US = ((1040, 1945), (1085, 1795), (1115, 1990), (1175, 1910), (960, 1730), (1165, 1905), (1210, 2035), (1140, 1905))
# Dec 14 lying pose (from a hand-folded pose, sim-checked): lower legs flat and pointing forward, resting on the
# knees. Lie down / stand up = 5 s smooth blend between standing and this (sim: tilt < 3 deg, load < 35 %).
# v3 (Dec 15): v1 was low but reared back when standing up, v2 did not go low enough. The sim reproduces both of
# v1's faults once the balance point is ~25 mm further back than the CAD estimate. v3 lies almost as low as v1; to
# stand up, the BACK legs go back under the rump first (quickly, before it can tip), then everything rises slowly.
LIE_US = (1220, 1112, 1843, 1896, 1059, 1187, 1923, 1898)   # all four lower legs flat, pointing forward
RUMP_US = (1220, 1112, 1843, 1896, 1570, 1187, 1412, 1898)  # front still folded, back legs under the rump
UP_KF = ((0.0, LIE_US), (0.6, RUMP_US), (0.9, RUMP_US), (4.9, None))    # None = standing
DOWN_KF = ((0.0, None), (4.0, RUMP_US), (4.3, RUMP_US), (6.3, LIE_US))


# Calibration pose (Dec 14): /pose.txt sent live, one 'JOINT US' per line = that joint's RAW pulse (trims not
# added); joints not listed stay where they are. 'off' ends it. Only moves the legs when the pig is READY
# (Stop released), slowly (300 us/s); walking and moves are ignored while a pose is set.
POSE = None


def _pose_cfg(path):
    global POSE
    try:
        txt = open(path).read()
    except OSError:
        return
    if 'off' in txt.split():
        POSE = None
        return
    p = [None] * 8
    for _l in txt.split('\n'):
        _w = _l.split()
        if len(_w) == 2 and _w[0] in JOINT_NAMES:
            try:
                p[JOINT_NAMES.index(_w[0])] = max(500, min(2500, int(_w[1])))
            except ValueError:
                pass
    POSE = p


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
            TRIM[JOINT_NAMES.index(_w[0])] = max(-900, min(900, int(_w[1])))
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

# Dec 15 evening: live-tunable walk. Two small maps (front, rear leg) turn a hoof position (mm ahead of the hip, mm above
# the standing height) into hip and knee angles (in us), so step, lift, height, placement and timing are plain settings.
_GX, _GZ = (-56, 15), (-4, 9)  # first value, count (8 mm and 4 mm apart)
_GF = (((133, 339), (94, 339), (53, 339), (11, 339), (-22, 317), (-14, 211), (-36, 164), (-78, 150), (-133, 167), (-203, 211), (-242, 200), (-242, 125), (-242, 61), (-242, 3), (-242, -44)),
       ((142, 339), (103, 339), (61, 339), (92, 194), (94, 100), (78, 39), (44, 8), (0, 0), (-56, 11), (-119, 42), (-197, 100), (-242, 103), (-242, 36), (-242, -22), (-242, -69)),
       ((153, 339), (114, 339), (172, 142), (181, 36), (169, -36), (142, -78), (106, -106), (58, -114), (3, -106), (-61, -81), (-133, -36), (-217, 33), (-242, 8), (-242, -47), (-242, -97)),
       ((167, 336), (233, 125), (253, 3), (250, -83), (231, -142), (200, -181), (158, -203), (108, -211), (53, -206), (-14, -181), (-86, -139), (-164, -83), (-242, -19), (-242, -78), (-242, -125)),
       ((278, 142), (311, -3), (317, -103), (306, -175), (283, -231), (250, -269), (206, -289), (153, -297), (94, -292), (28, -269), (-44, -231), (-125, -175), (-211, -103), (-242, -108), (-242, -156)),
       ((333, 56), (333, -36), (333, -131), (333, -225), (333, -314), (294, -347), (247, -367), (192, -369), (131, -367), (64, -347), (-11, -311), (-89, -261), (-175, -192), (-242, -144), (-242, -189)),
       ((333, 67), (333, -31), (333, -133), (333, -233), (333, -328), (311, -369), (253, -369), (192, -369), (131, -369), (69, -369), (11, -369), (-61, -336), (-144, -275), (-236, -189), (-242, -222)),
       ((333, 81), (333, -25), (333, -136), (333, -244), (333, -347), (319, -369), (256, -369), (192, -369), (128, -369), (64, -369), (3, -369), (-53, -369), (-119, -344), (-211, -264), (-242, -261)),
       ((333, 97), (333, -17), (333, -139), (333, -258), (333, -367), (325, -369), (258, -369), (192, -369), (122, -369), (58, -369), (-6, -369), (-67, -369), (-122, -369), (-189, -336), (-242, -300)))
_GR = (((128, 350), (89, 350), (47, 350), (6, 350), (-22, 317), (-14, 211), (-36, 164), (-78, 150), (-133, 167), (-203, 211), (-242, 200), (-242, 125), (-242, 61), (-242, 3), (-242, -44)),
       ((136, 350), (97, 350), (56, 350), (92, 194), (94, 100), (78, 39), (44, 8), (0, 0), (-56, 11), (-119, 42), (-197, 100), (-242, 103), (-242, 36), (-242, -22), (-242, -69)),
       ((147, 350), (108, 350), (172, 142), (181, 36), (169, -36), (142, -78), (106, -106), (58, -114), (3, -106), (-61, -81), (-133, -36), (-217, 33), (-242, 8), (-242, -47), (-242, -97)),
       ((161, 347), (233, 125), (253, 3), (250, -83), (231, -142), (200, -181), (158, -203), (108, -211), (53, -206), (-14, -181), (-86, -139), (-164, -83), (-242, -19), (-242, -78), (-242, -125)),
       ((278, 142), (311, -3), (317, -103), (306, -175), (283, -231), (250, -269), (206, -289), (153, -297), (94, -292), (28, -269), (-44, -231), (-125, -175), (-211, -103), (-242, -108), (-242, -156)),
       ((325, 69), (325, -22), (325, -117), (325, -211), (325, -303), (294, -347), (247, -367), (194, -375), (131, -367), (64, -347), (-11, -311), (-89, -261), (-175, -192), (-242, -144), (-242, -189)),
       ((325, 83), (325, -17), (325, -119), (325, -222), (325, -317), (322, -389), (261, -389), (200, -389), (139, -389), (81, -389), (19, -383), (-61, -336), (-144, -275), (-236, -189), (-242, -222)),
       ((325, 97), (325, -8), (325, -122), (325, -233), (325, -336), (325, -389), (267, -389), (200, -389), (136, -389), (75, -389), (14, -389), (-44, -389), (-119, -344), (-211, -264), (-242, -261)),
       ((325, 114), (325, 0), (325, -125), (325, -244), (325, -356), (325, -389), (269, -389), (200, -389), (133, -389), (67, -389), (3, -389), (-56, -389), (-111, -389), (-189, -336), (-242, -300)))
_G0 = (1609, 1456, 1454, 1552, 1403, 1554, 1579, 1531)
_GS = (0.999, 0.999, -0.999, -0.999, 0.999, 0.999, -0.999, -0.999)


def _hoof_us(g, x, z):
    fx = _clamp((x - _GX[0]) / 8, 0, _GX[1] - 1.001)
    fz = _clamp((z - _GZ[0]) / 4, 0, _GZ[1] - 1.001)
    i, k = int(fx), int(fz)
    u, v = fx - i, fz - k
    a, b, c, d = g[k][i], g[k][i + 1], g[k + 1][i], g[k + 1][i + 1]
    w0, w1, w2, w3 = (1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v
    return (a[0] * w0 + b[0] * w1 + c[0] * w2 + d[0] * w3, a[1] * w0 + b[1] * w1 + c[1] * w2 + d[1] * w3)


def _live_walk(p, left, right):
    """Pulses at cycle position p (0..1). left/right: share of a full step on each side (- = backward)."""
    C = TOUCH_CFG
    sw = C['swing']
    ph = C['phase']
    out = [0.0] * 8
    # the body leans away from the hoof that lifts: back while a front hoof is up, forward while a rear hoof is up
    b = C['sway'] * math.cos(4 * math.pi * (p - sw / 2)) if C['sway'] else 0.0
    for L, off in enumerate((ph, 0.5 + ph, 0.0, 0.5)):  # FL, FR, RL, RR
        q = (p - off) % 1.0
        s = C['step'] * (right if L & 1 else left)
        if q < sw:
            u = q / sw
            x = s * (0.5 - 0.5 * math.cos(math.pi * _clamp((u - 0.15) / 0.7, 0.0, 1.0)) - 0.5)  # up first, then forward, then down
            z = C['lift'] * min(1.0, 1.35 * math.sin(math.pi * u))
        else:
            x = s * (0.5 - (q - sw) / (1 - sw))
            z = 0.0
        h, k = _hoof_us(_GR if L > 1 else _GF, x - b + C['rear' if L > 1 else 'front'], z - C['tall'])
        out[2 * L] = _G0[2 * L] + _GS[2 * L] * h
        out[2 * L + 1] = _G0[2 * L + 1] + _GS[2 * L + 1] * k
    return out


DANCE_HEAD = ((0, 0), (1.2, 1), (3, 1), (5, -1), (7, -1), (9, 1), (11, 1), (13, -1), (15, -1), (17, 1), (19, 1), (21, -1), (22.5, -1), (23.7, 0))
WAKE_LEGS = (0, 3, 1, 2)  # FL, RR, FR, RL
WAKE_S = 0.3


def _pose_memory(v=None):
    """Byte 1 of the chip's small permanent memory: 1 = lying, 2 = standing, 0 = in between. Byte 0 is the loader's."""
    try:
        import microcontroller
        if v is None:
            return microcontroller.nvm[1]
        if microcontroller.nvm[1] != v:
            microcontroller.nvm[1] = v
    except Exception:
        return 0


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
        t.LIE_DOWN = self._keyframes(DOWN_KF)
        t.STAND_UP = self._keyframes(UP_KF)
        try:  # Dec 11: the 'Pig Party' dance lives in its own small module (pig_dance.py), if present
            import pig_dance
            self.ACTIONS['dance'] = pig_dance.DANCE
        except ImportError:
            pass

    def _keyframes(self, kf):
        rows = []
        for m in range(int(round(kf[-1][0] / FRAME_S)) + 1):
            x = m * FRAME_S
            j = 1
            while j < len(kf) - 1 and kf[j][0] < x:
                j += 1
            (t0, a), (t1, b) = kf[j - 1], kf[j]
            a, b = a or self.t.STAND_US, b or self.t.STAND_US
            u = _clamp((x - t0) / (t1 - t0), 0.0, 1.0)
            u = u * u * (3 - 2 * u)
            rows.append([a[i] + (b[i] - a[i]) * u for i in range(8)])
        return tuple(rows)

    def request(self, event):
        if self.cur is None or self.action is not None:
            return False
        if event == 'oink' and not self.lying:
            # Dec 14: triangle = WALK (for single-switch users): walk forward for TOUCH_CFG['walk'] seconds, then stand.
            # Stop, any other button or the stick ends it at once.
            self.auto_walk = TOUCH_CFG['walk']
            return True
        if event == 'stand_lie':
            self.action = ('stand up' if self.lying else 'lie down', self.t.STAND_UP if self.lying else self.t.LIE_DOWN)
        elif event in self.ACTIONS and (not self.lying):
            self.action = ({'dance': 'dance', 'oink': 'wiggle'}[event], self.ACTIONS[event])
            if event == 'dance':
                # Dec 15: the dance swung the head +-300 us in quick turns and it buzzed all the way through. Now slow
                # glides with rests, at the speed of the (quiet) touch reaction. DANCE_HEAD = (seconds, side -1..1).
                a = int(TOUCH_CFG['amp'])
                self.head_seq = tuple((q, HEAD_CENTRE_US + int(a * side)) for q, side in DANCE_HEAD)
                self.head_t = 0.0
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
        # Dec 15: no head pulse at any start (pushing it to centre started a long buzz); the first touch or dance wakes it.
        # Dec 14: after a power-up the head stays off until the first READY (it buzzed until Stop was released)

    def _head(self, us):
        # Dec 15: only send a pulse when the angle changes. A head held still gets no new pulse, so update()
        # lets go of it HEAD_REST_S later, also in the pauses inside a move (the servo shakes when it has to hold).
        if us == getattr(self, 'head_us', None):
            return
        self.head_us = us
        self.pca.channels[HEAD_CH].duty_cycle = int(us * 65535 * PWM_FREQ // 1000000)
        self.head_set_s = self.last_s or 0.0  # Dec 14: see the head release in update()
        self.head_released = False

    def head_shake(self):  # called by the pig program on a touch
        # Dec 14: walking, turning and moves shake the touch wire and fired the reaction with nobody touching:
        # ignore touches while the legs move and for 1.5 s after.
        if self.action is not None or self.mode.split(' ')[0] in ('walk', 'back', 'turn', 'first'):
            return
        if (self.last_s or 0) - getattr(self, 'moved_s', -9) < 1.5:
            return
        if self.pca is not None and self.head_t is None and (self.last_s or 0) - getattr(self, 'shook', -9) >= 3:
            react = TOUCH_CFG['react']
            if react == 'shake':
                self.head_seq = HEAD_SHAKE
            elif react == 'turn':
                c, a, T = HEAD_CENTRE_US, int(TOUCH_CFG['amp']), max(0.6, TOUCH_CFG['secs'])
                self.head_seq = ((0.0, c), (0.4 * T, c + a), (0.6 * T, c + a), (T, c))
            elif react == 'look':  # Dec 10: look one way, then the other, then a small happy wiggle, ~4 s
                c, a = HEAD_CENTRE_US, int(TOUCH_CFG['amp'])
                # Dec 15: slow glides only. The quick wiggle at the end is gone: every fast reversal set the head shaking.
                self.head_seq = ((0.0, c), (1.2, c + a), (1.7, c + a), (3.7, c - a), (4.2, c - a), (5.4, c))
            elif react == 'body':  # Dec 15: the gentle body move only, head still
                self.shook = self.last_s or 0
                self.pet()
                return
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

    def _write(self, pulses, legs=None):
        for i, (ch, us) in enumerate(zip(self.t.CHANNELS, pulses)):
            if legs is not None and i // 2 not in legs:
                continue
            lo, hi = LIMITS_US[i] if POSE is None else (500, 2500)  # calibration moves may explore past them
            us = max(lo + 5, min(hi - 5, us + TRIM[i]))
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
        p = _take_live('pose.txt')
        if p:
            _pose_cfg(p)
            if POSE is not None:
                self.action = None
            print('PIG  calibration pose:', POSE)

    def update(self, now_s, ready, walk_intent, x, y):
        mode = self._update(now_s, ready, walk_intent, x, y)
        if self.cur is not None:
            m = 0 if POSE is not None or (self.action is not None and self.action[0] in ('lie down', 'stand up')) else 1 if self.lying else 2
            if getattr(self, 'wake', None) is None and m != getattr(self, 'pose_mem', -1):  # written only when it changes
                self.pose_mem = m
                _pose_memory(m)
        return mode

    def _update(self, now_s, ready, walk_intent, x, y):
        try:
            self._live(now_s)
        except Exception as exc:
            self.error = str(exc)
        dt = 0.0 if self.last_s is None else min(0.1, now_s - self.last_s)
        self.last_s = now_s
        if self.pca is None:
            self.mode = 'no PCA9685'
            return self.mode
        if self.action is not None or self.mode.split(' ')[0] in ('walk', 'back', 'turn'):
            self.moved_s = now_s
        # Dec 14: the head servo buzzed when held still at some angles (also at power-up and after the touch
        # look-around). HEAD_REST_S after its last move, stop its pulses: the gears hold the head where it is.
        # Dec 15: repeat it every second. If a single "let go" was lost, the head servo kept straining (a long buzz).
        if now_s - getattr(self, 'head_set_s', now_s) > HEAD_REST_S and now_s - getattr(self, 'head_off_s', -9) > (1.0 if getattr(self, 'head_released', True) else 0.1):
            self.head_off_s = now_s
            try:
                self.pca.channels[HEAD_CH].duty_cycle = 0
                self.head_released = True
            except Exception:
                pass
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
            if POSE is not None and self.cur is not None:
                # Calibration (Dec 14): the laptop's radio sends make the pig STOP (link paused), so a deliberate
                # calibration pose also moves while stopped - one joint at a time, slowly (300 us/s).
                self.mode = 'pose'
                self.action = None
                self.recover, self.recover_s = True, 0.0
                return self._follow([(POSE[i] - TRIM[i]) if POSE[i] else self.cur[i] for i in range(8)], dt)
            if not ready:
                self.head_t = None  # Dec 15: Stop also stops the head where it is
                self.auto_walk = 0
                self.action = None if self.action and self.action[0] == 'pet' else self.action  # never resume a pet after STOP
                if self.cur is not None:
                    self.mode = 'FROZEN (STOP)'
                else:
                    self.mode = 'waiting for first READY'
                return self.mode
            if self.cur is None:
                # Dec 15: the servos cannot say where they are. The pig remembers in nvm[1] whether it was standing or
                # lying when the power went, takes THAT pose, one leg at a time, and so neither drops nor jumps.
                # Not known (power lost in the middle of lying down / standing up): lying pose, then rise slowly.
                up = _pose_memory() == 2
                self.cur = [float(v) for v in (self.t.STAND_US if up else LIE_US)]
                self.lying = not up
                self.wake = 0.0
                self.mode = 'first start'
            if getattr(self, 'wake', None) is not None:
                self._write(self.cur, WAKE_LEGS[:1 + int(self.wake / WAKE_S)])
                self.wake += dt
                if self.wake >= 4 * WAKE_S + 0.3:
                    self.wake = None
                    if self.lying:
                        self.action = ('stand up', self.t.STAND_UP)
                        self.action_t = 0.0
                self.mode = 'first start'
                return self.mode
            if POSE is not None:
                self.mode = 'pose'
                self.recover, self.recover_s = True, 0.0  # slow
                return self._follow([(POSE[i] - TRIM[i]) if POSE[i] else self.cur[i] for i in range(8)], dt)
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
                # Dec 11 dance: a 9th number in a row is the head, in us away from the head centre (+ = left).
                # A touch reaction (head_t) keeps the head; the head goes back to centre when the move ends.
                if self.head_t is None and name != 'dance' and (len(target) > 8 or getattr(self, 'head_off', 0)):
                    off = _clamp(target[8], -350, 350) if self.action is not None and len(target) > 8 else 0
                    if off != getattr(self, 'head_off', 0):
                        self._head(HEAD_CENTRE_US + off)
                        self.head_off = off
                self.mode = name if self.action is not None else 'lying' if self.lying else 'stand'
                return self._follow(target, dt)
            if self.lying:
                self.mode = 'lying'
                return self._follow(self.t.LIE_DOWN[-1], dt)
            if getattr(self, 'auto_walk', 0) > 0:
                if walk_intent or self.action is not None:
                    self.auto_walk = 0  # the stick or another move takes over
                else:
                    self.auto_walk -= dt
                    walk_intent, x, y = True, 0, 40 * self.iy  # medium walk forward
            fwd = self.iy * y
            side = self.ix * x
            live = TOUCH_CFG['gait'] > 0
            if not walk_intent and live and getattr(self, 'ramp', 0.0) > 0:  # step back into the standing pose
                self.ramp = max(0.0, self.ramp - dt / 1.5)
                self.p = (self.p + dt / max(0.6, TOUCH_CFG['cycle'])) % 1.0
                w = _live_walk(self.p, 0.0, 0.0)
                self.mode = 'walk stopping'
                return self._follow([self.t.STAND_US[i] + (w[i] - self.t.STAND_US[i]) * self.ramp for i in range(8)], dt)
            if live and walk_intent and (abs(fwd) >= WALK_MIN or abs(side) >= WALK_MIN):
                turn = _clamp(side / STEER_FULL, -1.0, 1.0) if abs(side) >= WALK_MIN else 0.0  # + = LEFT on the real pig
                sign = 1
                if abs(fwd) < WALK_MIN:
                    lt, rt = (-0.8, 0.8) if side > 0 else (0.8, -0.8)
                    name = 'turn left' if side > 0 else 'turn right'
                else:
                    sign = -1 if fwd < 0 else 1
                    lt, rt = 1.0 - max(0.0, turn), 1.0 + min(0.0, turn)
                    if fwd > 0 and not turn:  # drift correction, + = left: shorter steps left, longer right
                        lt, rt = 1.0 - TOUCH_CFG['bias'] / 100, 1.0 + TOUCH_CFG['bias'] / 100
                    name = 'back' if sign < 0 else 'walk'
                self.p = (self.p + sign * dt / max(0.6, TOUCH_CFG['cycle'])) % 1.0
                self.ramp = min(1.0, getattr(self, 'ramp', 0.0) + dt / 1.5)
                w = _live_walk(self.p, lt, rt)
                self.mode = name
                return self._follow([self.t.STAND_US[i] + (w[i] - self.t.STAND_US[i]) * self.ramp for i in range(8)], dt)
            self.ramp = 0.0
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
                    st_b = TOUCH_CFG.get('steer', 0.0)
                    if abs(side) < WALK_MIN:
                        side = 0.0
                    if fwd > 0:
                        side += self.ix * st_b  # straight-line correction for forward walking
                    w = _clamp(abs(side) / STEER_FULL, 0.0, 1.0) if side else 0.0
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
