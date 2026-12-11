"""Robo-Pig simulation core: model loading, the MG996R servo model, calibration (sim angle <-> pulse),
poses and animations.

Angles are LEG DEGREES in the CAD / partner convention:
    0 = CAD neutral "standing" (knee ~20 mm behind the hip, hoof under the hip axis)
    + = hoof swings BACKWARD (toward the tail)    - = FORWARD (toward the snout)
This is the same convention as the partner's leg_calibration.py (MIN_ANGLE = forward end, negative).

Pulse mapping (per joint, from software/calibration/servo_calibration.json):
    us = neutral_us + dir * us_per_deg * leg_deg,  us_per_deg = 2000/180 nominal (500-2500 us = 0-180 deg),
         or the joint's measured "us_per_deg" when the dashboard's scale check has recorded one
    dir = +1 if the "back" pulse is above neutral, else -1 (depends on how each servo is mounted)
"""
import json
import math
import os
import struct
import zlib

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
MODEL = os.path.join(HERE, "pig.xml")
CAL_DEFAULT = os.path.join(ROOT, "software", "calibration", "servo_calibration.json")
JOINTS = ["FL_hip", "FL_knee", "FR_hip", "FR_knee", "RL_hip", "RL_knee", "RR_hip", "RR_knee"]
CAL_NAMES = ["FL hip", "FL knee", "FR hip", "FR knee", "RL hip", "RL knee", "RR hip", "RR knee"]
US_PER_DEG = 2000.0 / 180.0
HARD_MIN_US, HARD_MAX_US = 500, 2500
SERVO_SPEED_DEG_S = 400.0  # MG996R at 6 V is ~430 deg/s unloaded (0.14 s/60 deg); loaded is slower


# --------------------------------------------------------------------------------------- calibration
class Calibration:
    """Maps leg degrees <-> servo pulses for each joint, using the recorded pulses."""

    def __init__(self, path=CAL_DEFAULT, cad_limits=None):
        self.path = path
        self.cad = cad_limits or {}
        self.joints = {}
        self.warnings = []
        self.loaded = os.path.exists(path)
        raw = json.load(open(path))["joints"] if self.loaded else []
        by_name = {r.get("joint"): r for r in raw}
        for j, cn in zip(JOINTS, CAL_NAMES):
            r = by_name.get(cn, {})
            self.joints[j] = self._derive(j, r)

    def _derive(self, j, r):
        lo, hi = self.cad.get(j, (-30.0, 30.0))
        k = float(r.get("us_per_deg") or US_PER_DEG)  # measured scale if recorded, else nominal
        out = dict(ch=r.get("ch"), back_us=r.get("back"), fwd_us=r.get("fwd"), neutral_us=r.get("neutral"),
                   us_per_deg=k, calibrated=False, min_deg=lo, max_deg=hi, dir=None, notes=[])
        b, f, n = out["back_us"], out["fwd_us"], out["neutral_us"]
        if b is None or f is None:
            out["notes"].append("no back/forward limits recorded yet: using CAD limits, no pulse mapping")
            return out
        d = 1 if b > f else -1
        out["dir"] = d
        if n is None:
            # estimate zero so the recorded limits sit where the CAD stops are (same midpoint)
            mid_deg = (lo + hi) / 2.0
            n = (b + f) / 2.0 - d * k * mid_deg
            out["neutral_us"] = round(n)
            out["notes"].append("neutral not recorded: zero estimated from the CAD range midpoint")
        out["max_deg"] = (b - n) / (d * k)  # back end (positive)
        out["min_deg"] = (f - n) / (d * k)  # forward end (negative)
        out["calibrated"] = True
        span, cad_span = out["max_deg"] - out["min_deg"], hi - lo
        if not out["min_deg"] < 0 < out["max_deg"]:
            out["notes"].append("neutral is not between the two limits: re-record neutral")
        if span > cad_span + 6:
            out["notes"].append(f"range {span:.0f} deg is wider than the CAD stops ({cad_span:.0f} deg): "
                                "check the horn spline position / scale")
        if span < cad_span - 30:
            out["notes"].append(f"range {span:.0f} deg is much narrower than CAD ({cad_span:.0f} deg)")
        return out

    def deg_to_us(self, j, deg):
        c = self.joints[j]
        if not c["calibrated"]:
            raise ValueError(f"{j} is not calibrated")
        deg = min(max(deg, c["min_deg"]), c["max_deg"])
        us = c["neutral_us"] + c["dir"] * c["us_per_deg"] * deg
        return int(round(min(max(us, HARD_MIN_US), HARD_MAX_US)))

    def us_to_deg(self, j, us):
        c = self.joints[j]
        return (us - c["neutral_us"]) / (c["dir"] * c["us_per_deg"])

    def report(self):
        lines = [f"calibration file: {self.path} ({'found' if self.loaded else 'NOT FOUND - using CAD limits'})"]
        for j, c in self.joints.items():
            s = (f"{j:8s} ch {c['ch']!s:>4}  neutral {c['neutral_us']!s:>5} us  back {c['back_us']!s:>5}  fwd {c['fwd_us']!s:>5}"
                 f"  -> range {c['min_deg']:+6.1f} .. {c['max_deg']:+6.1f} deg")
            lines.append(s + ("" if not c["notes"] else "   ! " + "; ".join(c["notes"])))
        return "\n".join(lines)

    def leg_calibration_py(self):
        """The partner's leg_calibration.py schema (servo degrees = NEUTRAL + SCALE * leg degrees)."""
        ch, neu, sc, mn, mx = [], [], [], [], []
        for i, j in enumerate(JOINTS):
            c = self.joints[j]
            ch.append(c["ch"] if c["ch"] is not None else i)
            if c["calibrated"]:
                neu.append(round((c["neutral_us"] - 500) * 180.0 / 2000.0, 1))
                sc.append(round(c["dir"] * c["us_per_deg"] / US_PER_DEG, 3))  # servo deg per leg deg
                mn.append(round(c["min_deg"], 1)); mx.append(round(c["max_deg"], 1))
            else:
                neu.append(90); sc.append(0); mn.append(0); mx.append(0)
        return ("# leg_calibration.py  (generated by software/sim/pigsim.py from servo_calibration.json)\n"
                "# Joint order: FL_hip, FL_knee, FR_hip, FR_knee, RL_hip, RL_knee, RR_hip, RR_knee\n"
                "# SCALE 0 means that leg is not calibrated yet.\n"
                f"CHANNELS = {ch}  # PCA9685 channel for each joint\n"
                f"NEUTRAL = {neu}  # servo angle where the leg stands straight\n"
                f"SCALE = {sc}  # servo degrees per leg degree (the sign says which way is forward)\n"
                f"MIN_ANGLE = {mn}  # farthest safe leg angle forward\n"
                f"MAX_ANGLE = {mx}  # farthest safe leg angle backward\n")


# --------------------------------------------------------------------------------------- simulation
class PigSim:
    def __init__(self, model_path=MODEL, calibration=None, use_cal_limits=True):
        self.m = mujoco.MjModel.from_xml_path(model_path)
        self.d = mujoco.MjData(self.m)
        self.jid = {j: self.m.joint(j).id for j in JOINTS}
        self.qadr = {j: self.m.jnt_qposadr[self.jid[j]] for j in JOINTS}
        self.dadr = {j: self.m.jnt_dofadr[self.jid[j]] for j in JOINTS}
        self.aid = {j: self.m.actuator(j).id for j in JOINTS}
        self.cad_limits = {j: tuple(np.degrees(self.m.jnt_range[self.jid[j]])) for j in JOINTS}
        self.cal = calibration or Calibration(cad_limits=self.cad_limits)
        if not self.cal.cad:  # derive again with the CAD ranges (used for checks and a missing neutral)
            self.cal.__init__(self.cal.path, self.cad_limits)
        if use_cal_limits:  # the real servo limits replace the CAD stops once recorded
            for j in JOINTS:
                c = self.cal.joints[j]
                if c["calibrated"]:
                    self.m.jnt_range[self.jid[j]] = np.radians([c["min_deg"], c["max_deg"]])
                    self.m.actuator_ctrlrange[self.aid[j]] = np.radians([c["min_deg"], c["max_deg"]])
        self.limits = {j: tuple(np.degrees(self.m.jnt_range[self.jid[j]])) for j in JOINTS}
        self.cmd = {j: 0.0 for j in JOINTS}  # slewed servo command, deg
        self.sole = [self.m.site(f"{L}_sole").id for L in ("FL", "FR", "RL", "RR")]

    # pose helpers ------------------------------------------------------------------------------
    def clamp(self, pose):
        return {j: float(min(max(pose.get(j, 0.0), self.limits[j][0]), self.limits[j][1])) for j in JOINTS}

    def place(self, pose, drop_mm=2.0):
        """Teleport to a pose, body level, hooves just above the floor; servos commanded to the pose."""
        pose = self.clamp(pose)
        mujoco.mj_resetData(self.m, self.d)
        for j in JOINTS:
            self.d.qpos[self.qadr[j]] = math.radians(pose[j])
            self.cmd[j] = pose[j]
        self.d.qpos[3:7] = [1, 0, 0, 0]
        self.d.qpos[0:3] = 0
        mujoco.mj_kinematics(self.m, self.d)
        low = min(self.d.site_xpos[s][2] for s in self.sole)
        self.d.qpos[2] = -low + drop_mm / 1000.0
        self._apply()
        mujoco.mj_forward(self.m, self.d)

    def _apply(self):
        for j in JOINTS:
            self.d.ctrl[self.aid[j]] = math.radians(self.cmd[j])

    def step(self, target=None, dt=None):
        """Advance one control tick (default 20 ms = one 50 Hz servo frame) toward target pose."""
        dt = dt or 0.02
        if target is not None:
            target = self.clamp(target)
            mx = SERVO_SPEED_DEG_S * dt
            for j in JOINTS:
                self.cmd[j] += max(-mx, min(mx, target[j] - self.cmd[j]))
        self._apply()
        for _ in range(int(round(dt / self.m.opt.timestep))):
            mujoco.mj_step(self.m, self.d)

    def hold(self, seconds, target=None):
        for _ in range(int(seconds / 0.02)):
            self.step(target)

    # measurements ------------------------------------------------------------------------------
    def joint_deg(self):
        return {j: math.degrees(self.d.qpos[self.qadr[j]]) for j in JOINTS}

    def torques(self):
        return {j: float(self.d.actuator_force[self.aid[j]]) for j in JOINTS}

    def body_rpy(self):
        w, x, y, z = self.d.qpos[3:7]
        roll = math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)))
        pitch = math.degrees(math.asin(max(-1, min(1, 2 * (w * y - z * x)))))
        return roll, pitch

    def com(self):
        return self.d.subtree_com[self.m.body("torso").id].copy()

    def stability_margin(self):
        """Distance (m) from the COM ground projection to the edge of the hoof support polygon (4 hooves)."""
        P = np.array([self.d.site_xpos[s][:2] for s in self.sole])  # FL FR RL RR
        poly = P[[0, 1, 3, 2]]  # FL FR RR RL (convex order)
        x, y = poly[:, 0], poly[:, 1]
        if np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)) < 0:
            poly = poly[::-1]  # make counter-clockwise
        c = self.com()[:2]
        d = []
        for i in range(4):
            a, e = poly[i], poly[(i + 1) % 4] - poly[i]
            d.append((e[0] * (c[1] - a[1]) - e[1] * (c[0] - a[0])) / np.linalg.norm(e))
        return float(min(d))  # negative = COM outside the support polygon

    def belly_clearance(self):
        """Lowest point of the torso collision hull above the floor (m)."""
        g = [i for i in range(self.m.ngeom) if self.m.geom_bodyid[i] == self.m.body("torso").id and self.m.geom_contype[i]][0]
        mid = self.m.geom_dataid[g]
        va, vn = self.m.mesh_vertadr[mid], self.m.mesh_vertnum[mid]
        V = self.m.mesh_vert[va:va + vn]
        R = self.d.geom_xmat[g].reshape(3, 3)
        return float((V @ R.T + self.d.geom_xpos[g])[:, 2].min())

    def render_png(self, path, w=960, h=640, azimuth=-135, elevation=-12, distance=0.5):
        r = mujoco.Renderer(self.m, h, w)
        cam = mujoco.MjvCamera()
        cam.lookat[:] = self.d.qpos[:3] + [0.01, 0, -0.02]
        cam.distance, cam.azimuth, cam.elevation = distance, azimuth, elevation
        r.update_scene(self.d, cam)
        write_png(path, r.render())
        r.close()


def fk_table(sim, leg, step=0.25):
    """Sole and knee position (x, z; m) relative to the hip axis for a grid of (hip, knee) leg degrees."""
    m, d = sim.m, sim.d
    lo_h, hi_h = sim.limits[f"{leg}_hip"]
    lo_k, hi_k = sim.limits[f"{leg}_knee"]
    mujoco.mj_resetData(m, d)
    d.qpos[3:7] = [1, 0, 0, 0]
    up, lo = m.body(f"{leg}_upper").id, m.body(f"{leg}_lower").id
    sid = m.site(f"{leg}_sole").id
    rows = []
    grid = lambda lo, hi: np.arange(math.ceil(lo / step) * step, hi + 1e-9, step)  # includes exact 0
    for h in grid(lo_h, hi_h):
        for k in grid(lo_k, hi_k):
            d.qpos[sim.qadr[f"{leg}_hip"]] = math.radians(h)
            d.qpos[sim.qadr[f"{leg}_knee"]] = math.radians(k)
            mujoco.mj_kinematics(m, d)
            hip = d.xpos[up]
            rows.append((h, k, *(d.site_xpos[sid] - hip)[[0, 2]], *(d.xpos[lo] - hip)[[0, 2]]))
    mujoco.mj_resetData(m, d)
    return np.array(rows)  # hip, knee, sole_dx, sole_dz, knee_dx, knee_dz


def ik(table, dx, dz, tol=0.0008):
    """(hip, knee) leg degrees putting the hoof at (dx, dz) from the hip axis, knee-behind branch; None if unreachable."""
    t = table[table[:, 4] < 0]
    e = np.hypot(t[:, 2] - dx, t[:, 3] - dz)
    i = int(np.argmin(e))
    return (float(t[i, 0]), float(t[i, 1])) if e[i] < tol else None


def write_png(path, img):
    h, w, _ = img.shape
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))
    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


# --------------------------------------------------------------------------------------- animations
def load_animation(path):
    """{"name":..,"loop":bool,"frames":[{"t":seconds,"pose":{joint:deg,...}},...]}; missing joints = 0
    or, if "relative_to_neutral" is true, offsets from the neutral standing pose."""
    a = json.load(open(path))
    base = {j: 0.0 for j in JOINTS}
    if a.get("relative_to_neutral"):
        base.update(json.load(open(os.path.join(HERE, "neutral_pose.json")))["pose_deg"])
    frames = []
    for f in a["frames"]:
        p = dict(base)
        for k, v in f["pose"].items():
            p[k] = base[k] + v if a.get("relative_to_neutral") else v
        frames.append((float(f["t"]), p))
    return a, frames


def sample(frames, t, loop=False, linear=False):
    """Cosine-eased interpolation between keyframes (linear for dense generated frames such as gaits,
    where easing every 40 ms frame would make the legs stop and start 25 times a second)."""
    T = frames[-1][0]
    if loop and T > 0:
        t = t % T
    if t <= frames[0][0]:
        return dict(frames[0][1])
    for (t0, p0), (t1, p1) in zip(frames, frames[1:]):
        if t <= t1:
            u = (t - t0) / max(t1 - t0, 1e-9)
            if not linear:
                u = 0.5 - 0.5 * math.cos(math.pi * u)
            return {j: p0[j] + (p1[j] - p0[j]) * u for j in JOINTS}
    return dict(frames[-1][1])


if __name__ == "__main__":
    # Calibration report + exports:  <venv python> -B software/sim/pigsim.py [path/to/servo_calibration.json]
    import sys
    sim = PigSim(calibration=Calibration(sys.argv[1]) if len(sys.argv) > 1 else None)
    print(sim.cal.report())
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    with open(os.path.join(HERE, "out", "leg_calibration.py"), "w") as f:
        f.write(sim.cal.leg_calibration_py())
    print("wrote out/leg_calibration.py (partner schema)")
    npath = os.path.join(HERE, "neutral_pose.json")
    if os.path.exists(npath) and all(sim.cal.joints[j]["calibrated"] for j in JOINTS):
        pose = json.load(open(npath))["pose_deg"]
        print("neutral standing pose pulses (us):", {j: sim.cal.deg_to_us(j, pose[j]) for j in JOINTS})
        print("(re-run stand.py after a new calibration: the real limits can change the best pose)")
