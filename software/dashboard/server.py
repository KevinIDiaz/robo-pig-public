"""Robo-Pig development dashboard server (this PC only: http://127.0.0.1:8792).

Serves the dashboard page and a small JSON API backed by the MuJoCo simulation in software/sim.
The board itself is driven from the browser over Web Serial (Chrome/Edge); this server never opens
a serial port.

  GET  /api/model                 kinematic tree, meshes, limits, calibration, neutral pose
  GET  /api/calibration           servo_calibration.json as saved (or empty)
  POST /api/calibration           save servo_calibration.json (dashboard format); returns derived mapping
  POST /api/simulate              {"frames":[{"t","pose"}], "loop", "loops", "relative_to_neutral"} or
                                  {"pose": {...}, "seconds": s}; returns a 50 Hz physics trajectory + metrics
  POST /api/stand                 re-run the neutral standing search (about 30 s)
  POST /api/gait                  {"stride","lift","period","drop","front_dx","rear_dx"} -> crawl walk
  GET  /api/animations            list of saved animations (software/sim/anims)
  GET  /api/animations/<name>     one animation
  POST /api/animations/<name>     save one animation
Run with the monitor venv (MuJoCo): Open Dashboard.cmd
"""
import json
import math
import os
import re
import subprocess
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SOFTWARE = os.path.dirname(HERE)
SIM = os.path.join(SOFTWARE, "sim")
sys.path.insert(0, SIM)
import pigsim  # noqa: E402
import gait  # noqa: E402

CAL_PATH = os.path.join(SOFTWARE, "calibration", "servo_calibration.json")
ANIMS = os.path.join(SIM, "anims")
NEUTRAL = os.path.join(SIM, "neutral_pose.json")
PORT = 8792
LOCK = threading.Lock()  # one MuJoCo run at a time
STALL = 1.08


def new_sim():
    return pigsim.PigSim(calibration=pigsim.Calibration(CAL_PATH))


STATE = {"sim": new_sim()}


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def model_info():
    sim = STATE["sim"]
    m = sim.m
    bodies = []
    for b in range(1, m.nbody):
        name = m.body(b).name
        meshes = [m.mesh(m.geom_dataid[g]).name for g in range(m.ngeom)
                  if m.geom_bodyid[g] == b and m.geom_group[g] == 1 and m.geom_dataid[g] >= 0]
        jnt = None
        if m.body_jntnum[b] and m.jnt_type[m.body_jntadr[b]] == 3:  # hinge
            j = m.body_jntadr[b]
            jnt = dict(name=m.joint(j).name, axis=m.jnt_axis[j].tolist())
        bodies.append(dict(name=name, parent=m.body(m.body_parentid[b]).name if m.body_parentid[b] else None,
                           pos=m.body_pos[b].tolist(), quat=m.body_quat[b].tolist(), joint=jnt, meshes=meshes))
    cal = sim.cal
    soles = {m.site(s).name: dict(body=m.body(m.site_bodyid[s]).name, pos=m.site_pos[s].tolist()) for s in sim.sole}
    return dict(joints=pigsim.JOINTS, cal_names=pigsim.CAL_NAMES, bodies=bodies, soles=soles,
                limits={j: list(sim.limits[j]) for j in pigsim.JOINTS},
                cad_limits={j: list(sim.cad_limits[j]) for j in pigsim.JOINTS},
                calibration=dict(loaded=cal.loaded, joints=cal.joints, report=cal.report()),
                neutral=read_json(NEUTRAL, {}), us_per_deg_nominal=pigsim.US_PER_DEG,
                servo_speed_deg_s=pigsim.SERVO_SPEED_DEG_S, stall_nm=STALL,
                gait_defaults=dict(stride=24, lift=10, period=2.4, drop=4, front_dx=12, rear_dx=-12, shift=6))


def frames_from(req):
    base = {j: 0.0 for j in pigsim.JOINTS}
    rel = bool(req.get("relative_to_neutral"))
    if rel:
        base.update(read_json(NEUTRAL, {}).get("pose_deg", {}))
    if "pose" in req:
        p = dict(base); p.update({k: float(v) + (base[k] if rel else 0) for k, v in req["pose"].items()})
        return [(0.0, p), (float(req.get("seconds", 2.0)), p)], False
    out = []
    for f in req["frames"]:
        p = dict(base)
        for k, v in f["pose"].items():
            p[k] = float(v) + (base[k] if rel else 0.0)
        out.append((float(f["t"]), p))
    out.sort(key=lambda x: x[0])
    return out, bool(req.get("loop"))


def simulate(req):
    sim = STATE["sim"]
    frames, loop = frames_from(req)
    loops = max(1, min(20, int(req.get("loops", 1))))
    T = frames[-1][0] * (loops if loop else 1)
    settle = float(req.get("settle", 0.4))
    start = pigsim.sample(frames, 0)
    sim.place(start)
    sim.hold(settle, start)
    tr = dict(dt=0.02, t=[], root=[], q=[], torque_pct=[], cmd=[])
    tilt, clipped, feet0 = 0.0, set(), np.array([sim.d.site_xpos[s][:2] for s in sim.sole])
    for i in range(int(round(T / 0.02)) + 1):
        t = i * 0.02
        target = pigsim.sample(frames, t, loop, req.get("interp") == "linear")
        for j in pigsim.JOINTS:
            lo, hi = sim.limits[j]
            if not lo - 1e-6 <= target[j] <= hi + 1e-6:
                clipped.add(j)
        sim.step(target)
        q = sim.joint_deg()
        tq = sim.torques()
        tilt = max(tilt, *[abs(a) for a in sim.body_rpy()])
        tr["t"].append(round(t, 3))
        tr["root"].append([round(float(x), 5) for x in sim.d.qpos[:7]])
        tr["q"].append([round(q[j], 2) for j in pigsim.JOINTS])
        tr["cmd"].append([round(sim.cmd[j], 2) for j in pigsim.JOINTS])
        tr["torque_pct"].append([round(100 * abs(tq[j]) / STALL, 1) for j in pigsim.JOINTS])
    tp = np.array(tr["torque_pct"])
    feet1 = np.array([sim.d.site_xpos[s][:2] for s in sim.sole])
    tr["metrics"] = dict(seconds=round(T, 2), peak_torque_pct=float(tp.max()),
                         peak_by_joint={j: float(tp[:, i].max()) for i, j in enumerate(pigsim.JOINTS)},
                         max_tilt_deg=round(tilt, 1), upright=tilt < 35,
                         travel_mm=round(1000 * float(sim.d.qpos[0]), 1),
                         hoof_travel_mm=[round(1000 * float(x), 1) for x in np.linalg.norm(feet1 - feet0, axis=1)],
                         stability_margin_mm=round(1000 * sim.stability_margin(), 1),
                         clipped=sorted(clipped))
    return tr


def save_calibration(body):
    joints = body.get("joints")
    if not isinstance(joints, list) or len(joints) != 8:
        raise ValueError("calibration needs 8 joints")
    clean = []
    for name, j in zip(pigsim.CAL_NAMES, joints):
        c = {"joint": name, "ch": int(j.get("ch", 0))}
        for k in ("back", "neutral", "fwd"):
            if j.get(k) is not None:
                v = int(j[k])
                if not 500 <= v <= 2500:
                    raise ValueError(f"{name} {k} {v} outside 500-2500 us")
                c[k] = v
        if j.get("us_per_deg"):
            v = float(j["us_per_deg"])
            if not 7 <= v <= 16:
                raise ValueError(f"{name} scale {v} us/deg is implausible (nominal 11.1)")
            c["us_per_deg"] = round(v, 3)
        clean.append(c)
    doc = {"units": "microseconds", "pulse_range": "500-2500 us = 0-180 deg nominal", "joints": clean}
    with open(CAL_PATH, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
    STATE["sim"] = new_sim()
    return model_info()["calibration"]


def run_stand():
    py = sys.executable
    r = subprocess.run([py, "-B", os.path.join(SIM, "stand.py")], capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(r.stdout[-1500:] + r.stderr[-1500:])
    STATE["sim"] = new_sim()
    return dict(neutral=read_json(NEUTRAL), log=r.stdout[-3000:])


def make_gait(b):
    d = model_info()["gait_defaults"]
    d.update({k: float(v) for k, v in b.items() if k in d})
    anim, bad = gait.build(d["stride"], d["lift"], d["period"], d["drop"], d["front_dx"], d["rear_dx"],
                           left_scale=float(b.get("left_scale", 1.0)), right_scale=float(b.get("right_scale", 1.0)),
                           shift=d["shift"])
    if bad:
        raise ValueError(f"hoof out of reach at {len(bad)} frames (first: t={bad[0][0]} s, {bad[0][1]}): "
                         "lower the stride or lift, or move the stance centre back toward the hip")
    anim["params"] = d
    return anim


SAFE = re.compile(r"^[A-Za-z0-9_\-]{1,60}$")


class H(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, default=float).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _file(self, path, ctype):
        try:
            with open(path, "rb") as f:
                self._send(200, f.read(), ctype)
        except OSError:
            self._send(404, {"error": "not found"})

    def do_GET(self):
        p = self.path.split("?")[0]
        try:
            if p in ("/", "/index.html"):
                return self._file(os.path.join(HERE, "index.html"), "text/html; charset=utf-8")
            if p.startswith("/meshes/") and re.match(r"^/meshes/[A-Za-z0-9_]+\.stl$", p):
                return self._file(os.path.join(SIM, p.lstrip("/")), "application/octet-stream")
            if p == "/api/model":
                with LOCK:
                    return self._send(200, model_info())
            if p == "/api/calibration":
                return self._send(200, read_json(CAL_PATH, {"joints": []}))
            if p == "/api/animations":
                names = sorted(f[:-5] for f in os.listdir(ANIMS) if f.endswith(".json"))
                return self._send(200, names)
            m = re.match(r"^/api/animations/([^/]+)$", p)
            if m and SAFE.match(m.group(1)):
                return self._file(os.path.join(ANIMS, m.group(1) + ".json"), "application/json")
            self._send(404, {"error": "not found"})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._send(500, {"error": str(e)})

    def do_POST(self):
        p = self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            with LOCK:
                if p == "/api/simulate":
                    return self._send(200, simulate(body))
                if p == "/api/calibration":
                    return self._send(200, save_calibration(body))
                if p == "/api/stand":
                    return self._send(200, run_stand())
                if p == "/api/gait":
                    return self._send(200, make_gait(body))
                m = re.match(r"^/api/animations/([^/]+)$", p)
                if m and SAFE.match(m.group(1)):
                    if not isinstance(body.get("frames"), list) or not body["frames"]:
                        raise ValueError("an animation needs frames")
                    body["name"] = m.group(1)
                    with open(os.path.join(ANIMS, m.group(1) + ".json"), "w", encoding="utf-8") as f:
                        json.dump(body, f, indent=1)
                    return self._send(200, {"saved": m.group(1)})
            self._send(404, {"error": "not found"})
        except (ValueError, KeyError) as e:
            self._send(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._send(500, {"error": str(e)})


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    print(f"Robo-Pig dashboard on http://127.0.0.1:{PORT}/  (Ctrl+C to stop)")
    if "--open" in sys.argv:
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{PORT}/")
    srv.serve_forever()


if __name__ == "__main__":
    main()
