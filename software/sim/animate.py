"""Check an animation in simulation and export it for the pig.

  <venv python> -B software/sim/animate.py anims/bow.json [--loops 2]

Runs the keyframes through the simulated MG996R servos (50 Hz frames, slew-limited) and reports
the largest servo torque, body tilt, hoof slip and whether the pig stayed upright. Writes:
  out/<name>_frames.csv     t, leg degrees for each joint, and pulses (us) when calibrated, at 50 Hz
  out/<name>_keyframes.py   keyframes as a Python list (leg degrees), ready to paste into firmware
Nothing here talks to the board.
"""
import argparse
import json
import os

import numpy as np

from pigsim import HERE, JOINTS, PigSim, load_animation, sample

STALL = 1.08


def run(path, loops=1, sim=None):
    sim = sim or PigSim()
    anim, frames = load_animation(path)
    T = frames[-1][0] * (loops if anim.get("loop") else 1)
    sim.place(sample(frames, 0))
    sim.hold(0.5, sample(frames, 0))
    cal_ok = all(sim.cal.joints[j]["calibrated"] for j in JOINTS)
    rows, tq, tilt = [], [], 0.0
    feet0 = np.array([sim.d.site_xpos[s][:2] for s in sim.sole])
    clipped = set()
    for i in range(int(T / 0.02) + 1):
        t = i * 0.02
        target = sample(frames, t, anim.get("loop", False), anim.get("interp") == "linear")
        for j in JOINTS:
            lo, hi = sim.limits[j]
            if not lo - 1e-6 <= target[j] <= hi + 1e-6:
                clipped.add(j)
        sim.step(target)
        tq.append([abs(v) for v in sim.torques().values()])
        tilt = max(tilt, *[abs(a) for a in sim.body_rpy()])
        tgt = sim.clamp(target)
        row = [round(t, 2)] + [round(tgt[j], 2) for j in JOINTS]
        if cal_ok:
            row += [sim.cal.deg_to_us(j, tgt[j]) for j in JOINTS]
        rows.append(row)
    tq = np.array(tq)
    feet1 = np.array([sim.d.site_xpos[s][:2] for s in sim.sole])
    body_moved = float(np.linalg.norm(sim.d.qpos[:2]))
    rep = dict(name=anim.get("name", os.path.basename(path)), seconds=round(T, 2),
               max_torque_pct={j: round(100 * float(tq[:, i].max()) / STALL, 1) for i, j in enumerate(JOINTS)},
               peak_torque_pct=round(100 * float(tq.max()) / STALL, 1),
               max_body_tilt_deg=round(tilt, 1), upright=tilt < 35,
               body_travel_mm=round(1000 * body_moved, 1),
               hoof_travel_mm=[round(1000 * float(x), 1) for x in np.linalg.norm(feet1 - feet0, axis=1)],
               clipped_to_limits=sorted(clipped), pulses_exported=cal_ok)
    return rep, rows, frames, cal_ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("animation")
    ap.add_argument("--loops", type=int, default=1)
    a = ap.parse_args()
    rep, rows, frames, cal_ok = run(a.animation, a.loops)
    name = os.path.splitext(os.path.basename(a.animation))[0]
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    hdr = ["t"] + [f"{j}_deg" for j in JOINTS] + ([f"{j}_us" for j in JOINTS] if cal_ok else [])
    with open(os.path.join(HERE, "out", f"{name}_frames.csv"), "w") as f:
        f.write(",".join(hdr) + "\n" + "\n".join(",".join(map(str, r)) for r in rows) + "\n")
    with open(os.path.join(HERE, "out", f"{name}_keyframes.py"), "w") as f:
        f.write(f"# {name}: keyframes in leg degrees (0 = CAD neutral, + = hoof backward)\n")
        f.write(f"# joint order: {', '.join(JOINTS)}\n{name.upper()} = [\n")
        for t, p in frames:
            f.write(f"    ({t:.2f}, [{', '.join(f'{p[j]:.1f}' for j in JOINTS)}]),\n")
        f.write("]\n")
    print(json.dumps(rep, indent=1))
    if rep["clipped_to_limits"]:
        print("WARNING: some keyframes go past the joint limits and were clipped:", rep["clipped_to_limits"])
    if not rep["upright"]:
        print("WARNING: the pig tipped over in simulation")


if __name__ == "__main__":
    main()
