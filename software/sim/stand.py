"""Search for the neutral standing pose in simulation.

Candidates: body level, left/right symmetric, hoof positions (dx forward of the hip, height H below
the hip) chosen on a grid for the front pair and the rear pair; joint angles come from a dense
forward-kinematics table (same knee-behind-hip branch as the CAD). Each candidate is placed on the
floor and held by the simulated MG996R servos for 1.5 s, then scored on:
  - servo holding torque (heat and droop: lower is better; reported as % of 1.08 N.m stall)
  - stability margin (COM projection distance to the nearest support-polygon edge)
  - headroom (degrees left to each joint's limit in both directions, needed to walk and animate)
  - belly clearance and body pitch after settling
Writes neutral_pose.json (+ pulses when calibrated) and out/neutral_pose.png.
Usage: <venv python> -B software/sim/stand.py
"""
import json
import math
import os

import numpy as np
import mujoco

from pigsim import HERE, JOINTS, PigSim, fk_table, ik

STALL = 1.08
MIN_HEADROOM = {"hip": 15.0, "knee": 12.0}  # deg both ways, so a gait/animation has room
MIN_BELLY_MM = 30.0


def evaluate(sim, pose, settle=1.5):
    sim.place(pose)
    start = np.array([sim.d.site_xpos[s][:2] for s in sim.sole])
    sim.hold(settle - 0.5, pose)
    tq = []
    for _ in range(25):
        sim.step(pose)
        tq.append([abs(v) for v in sim.torques().values()])
    tq = np.mean(tq, 0)
    q = sim.joint_deg()
    head = {j: min(q[j] - sim.limits[j][0], sim.limits[j][1] - q[j]) for j in JOINTS}
    roll, pitch = sim.body_rpy()
    slip = np.max(np.linalg.norm(np.array([sim.d.site_xpos[s][:2] for s in sim.sole]) - start, axis=1))
    return dict(pose={j: round(v, 2) for j, v in pose.items()},
                settled_deg={j: round(v, 2) for j, v in q.items()},
                torque_Nm={j: round(float(t), 3) for j, t in zip(JOINTS, tq)},
                max_torque_pct=round(100 * float(tq.max()) / STALL, 1),
                mean_torque_pct=round(100 * float(tq.mean()) / STALL, 1),
                stability_margin_mm=round(1000 * sim.stability_margin(), 1),
                tip_angle_deg=round(math.degrees(math.atan2(sim.stability_margin(), sim.com()[2])), 1),
                headroom_deg={j: round(v, 1) for j, v in head.items()},
                belly_mm=round(1000 * sim.belly_clearance(), 1),
                body_height_mm=round(1000 * float(sim.d.qpos[2]), 1),
                pitch_deg=round(pitch, 2), roll_deg=round(roll, 2), slip_mm=round(1000 * float(slip), 2))


def ok(r):
    h = r["headroom_deg"]
    return (all(h[j] >= MIN_HEADROOM[j.split("_")[1]] for j in JOINTS) and r["belly_mm"] >= MIN_BELLY_MM
            and abs(r["pitch_deg"]) < 1.5 and r["stability_margin_mm"] > 0 and r["slip_mm"] < 2)


def score(r):
    hmin = min(r["headroom_deg"].values())
    # tip angle = how far the pig can lean before the COM leaves the hooves (static, all directions)
    return r["tip_angle_deg"] * 1.0 + min(hmin, 25) * 0.8 - r["max_torque_pct"] * 0.5


def main():
    sim = PigSim()
    print(sim.cal.report())
    front, rear = fk_table(sim, "FL"), fk_table(sim, "RL")
    z0 = front[(np.abs(front[:, 0]) < 1e-6) & (np.abs(front[:, 1]) < 1e-6)][0, 3]
    print(f"CAD neutral: hoof {(-z0)*1000:.1f} mm below the hip axis")
    results = []
    for H in np.arange(-z0 - 0.030, -z0 + 0.0011, 0.005):
        for dxf in np.arange(-0.030, 0.0301, 0.006):
            for dxr in np.arange(-0.030, 0.0301, 0.006):
                a, b = ik(front, dxf, -H), ik(rear, dxr, -H)
                if a is None or b is None:
                    continue
                pose = {}
                for L, (h, k) in (("FL", a), ("FR", a), ("RL", b), ("RR", b)):
                    pose[f"{L}_hip"], pose[f"{L}_knee"] = float(h), float(k)
                r = evaluate(sim, pose)
                r.update(hoof_below_hip_mm=round(H * 1000, 1), front_hoof_dx_mm=round(dxf * 1000, 1),
                         rear_hoof_dx_mm=round(dxr * 1000, 1))
                r["ok"], r["score"] = ok(r), round(score(r), 2)
                results.append(r)
    good = sorted([r for r in results if r["ok"]], key=lambda r: -r["score"])
    print(f"{len(results)} candidates simulated, {len(good)} pass the limits")
    print(" H_mm  dxF  dxR | maxTq% meanTq% | margin_mm tip_deg belly_mm | min_headroom | score")
    for r in good[:12]:
        print(f"{r['hoof_below_hip_mm']:5.0f} {r['front_hoof_dx_mm']:4.0f} {r['rear_hoof_dx_mm']:4.0f} | "
              f"{r['max_torque_pct']:6.1f} {r['mean_torque_pct']:6.1f} | {r['stability_margin_mm']:8.1f} {r['tip_angle_deg']:6.1f} {r['belly_mm']:8.1f} | "
              f"{min(r['headroom_deg'].values()):6.1f} | {r['score']}")
    best = good[0]
    # robustness of the chosen pose: shove sideways and forward, measure recovery
    best["push_test"] = push_test(sim, best["pose"])
    best["tilt_test_deg"] = tilt_test(sim, best["pose"])
    cad = evaluate(sim, {j: 0.0 for j in JOINTS})
    out = dict(description="Neutral standing pose found in simulation (leg degrees: 0 = CAD neutral, + = hoof backward)",
               model=os.path.basename(sim.m.names.split(b"\0")[0].decode()),
               calibration_used=sim.cal.loaded, pose_deg=best["pose"], metrics=best, cad_neutral_metrics=cad,
               pulses_us=({j: sim.cal.deg_to_us(j, best["pose"][j]) for j in JOINTS}
                          if all(sim.cal.joints[j]["calibrated"] for j in JOINTS) else None),
               runners_up=[{k: r[k] for k in ("pose", "hoof_below_hip_mm", "front_hoof_dx_mm", "rear_hoof_dx_mm", "max_torque_pct", "stability_margin_mm", "tip_angle_deg", "belly_mm", "score")} for r in good[1:6]])
    json.dump(out, open(os.path.join(HERE, "neutral_pose.json"), "w"), indent=1)
    sim.place(best["pose"]); sim.hold(1.0, best["pose"])
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    sim.render_png(os.path.join(HERE, "out", "neutral_pose.png"))
    sim.render_png(os.path.join(HERE, "out", "neutral_pose_side.png"), azimuth=-90, elevation=0)
    print("\nchosen:", json.dumps(best["pose"]))
    print("metrics:", {k: best[k] for k in ("max_torque_pct", "stability_margin_mm", "belly_mm", "body_height_mm", "pitch_deg")})
    print("push:", best["push_test"], "tilt:", best["tilt_test_deg"])
    print("CAD zero for comparison:", {k: cad[k] for k in ("max_torque_pct", "stability_margin_mm", "belly_mm", "headroom_deg")})


def push_test(sim, pose, impulse=0.6):
    """Sideways and forward shoves (N.s at the body); report whether it stays upright."""
    res = {}
    for name, vec in (("side", (0, impulse, 0)), ("forward", (impulse, 0, 0))):
        sim.place(pose); sim.hold(0.5, pose)
        sim.d.qvel[0:3] += np.array(vec) / sum(sim.m.body_mass)
        worst = 0
        for _ in range(75):
            sim.step(pose)
            worst = max(worst, max(abs(a) for a in sim.body_rpy()))
        res[name] = dict(max_tilt_deg=round(worst, 1), upright=worst < 30)
    return res


def tilt_test(sim, pose):
    """Largest floor slope (pitch and roll, deg) the standing pig survives without tipping or sliding 5 mm."""
    out = {}
    g0 = sim.m.opt.gravity.copy()
    for axis in ("pitch", "roll"):
        last = 0
        for ang in range(2, 46, 2):
            a = math.radians(ang)
            sim.m.opt.gravity[:] = (9.81 * math.sin(a), 0, -9.81 * math.cos(a)) if axis == "pitch" else (0, 9.81 * math.sin(a), -9.81 * math.cos(a))
            sim.place(pose)
            p0 = sim.d.qpos[:2].copy()
            sim.hold(1.5, pose)
            if max(abs(x) for x in sim.body_rpy()) > 10 or np.linalg.norm(sim.d.qpos[:2] - p0) > 0.005:
                break
            last = ang
        out[axis] = last
    sim.m.opt.gravity[:] = g0
    return out


if __name__ == "__main__":
    main()
