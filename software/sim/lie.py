"""Lie down / stand up transitions (hooves never slide: legs step outward one at a time, the body only
moves straight down or up while all four hooves are planted).

  <venv python> -B software/sim/lie.py      writes anims/lie_down.json and anims/stand_up.json and checks them

Why the "lying" pose is a low crouch and not belly-on-floor: the knees only turn about +/-33 deg
(our calibration), so the legs cannot fold under the body. The lowest the hips can go is to
stretch the front legs forward and the rear legs back (a sphinx-like pose); the belly then sits
about 30 mm lower than when standing. Resting the belly on the floor would need more knee travel
or a belly pad.
"""
import json
import os

import numpy as np

from pigsim import HERE, JOINTS, PigSim, fk_table

ORDER = ["RL", "FL", "RR", "FR"]
STEP_S = 0.9       # one leg's step
SETTLE_S = 0.3     # pause after each step
LOWER_S = 1.5      # each straight-down / straight-up move
LIFT = 0.010       # hoof lift for a step, m


def ik_near(t, dx, dz, prev, tol=0.0015):
    """Joint angles reaching (dx, dz), choosing the solution closest to the previous angles (no branch jumps)."""
    e = np.hypot(t[:, 2] - dx, t[:, 3] - dz)
    ok = e < tol
    if not ok.any():
        return None
    c = t[ok]
    i = int(np.argmin(np.hypot(c[:, 0] - prev[0], c[:, 1] - prev[1])))
    return float(c[i, 0]), float(c[i, 1])


def plan(sim):
    n = json.load(open(os.path.join(HERE, "neutral_pose.json")))
    m = n["metrics"]
    H0 = m["hoof_below_hip_mm"] / 1000.0
    start = {"F": m["front_hoof_dx_mm"] / 1000.0, "R": m["rear_hoof_dx_mm"] / 1000.0}
    # (height below hip, front hoof dx, rear hoof dx) stages, from standing to the crouch
    # (height below hip, front dx, rear dx, front lift, rear lift); the rear legs can only lift a little once low
    stages = [(H0, 0.026, -0.026, 0.010, 0.010), (0.092, 0.056, -0.056, 0.010, 0.005), (0.090, None, None, 0, 0)]
    return n["pose_deg"], H0, start, stages


def build():
    sim = PigSim()
    tables = {"F": fk_table(sim, "FL"), "R": fk_table(sim, "RL")}
    neutral, H0, start, stages = plan(sim)
    feet = {L: [start[L[0]], H0] for L in ORDER}  # per leg: dx, height below hip
    frames, t = [{"t": 0.0, "pose": dict(neutral)}], 0.0
    last = dict(neutral)

    def pose_now(lift_leg=None, lift=0.0):
        p = {}
        for L in ORDER:
            dx, H = feet[L]
            prev = (last[f"{L}_hip"], last[f"{L}_knee"])
            hk = ik_near(tables[L[0]], dx, -(H - (lift if L == lift_leg else 0.0)), prev)
            if hk is None:
                raise SystemExit(f"{L} hoof out of reach at dx {dx*1000:.1f} mm, {H*1000:.1f} mm below the hip (lift {lift if L == lift_leg else 0})")
            p[f"{L}_hip"], p[f"{L}_knee"] = round(hk[0], 2), round(hk[1], 2)
        if lift_leg is None:
            last.update(p)
        return p

    def add(dt, p):
        nonlocal t
        t = round(t + dt, 3)
        frames.append({"t": t, "pose": p})

    for si, (H, fdx, rdx, flift, rlift) in enumerate(stages):
        H_next = stages[si + 1][0] if si + 1 < len(stages) else H
        # lower (or keep) the body straight down with every hoof planted
        if abs(feet["FL"][1] - H) > 1e-6:
            for L in ORDER:
                feet[L][1] = H
            add(LOWER_S, pose_now())
        # step each leg out, one at a time
        for L in ORDER:
            want = fdx if L[0] == "F" else rdx
            if want is None:
                continue
            LIFT = flift if L[0] == "F" else rlift
            # the most outward spot (up to "want") this leg can reach both planted and lifted
            sign = 1 if L[0] == "F" else -1
            cand = [want - sign * k * 0.001 for k in range(0, 40)]
            last_ok = None
            for c in cand:
                prev = (last[f"{L}_hip"], last[f"{L}_knee"])
                mid = feet[L][0] + 0.4 * (c - feet[L][0])
                if (ik_near(tables[L[0]], c, -H, prev) and ik_near(tables[L[0]], c, -(H - LIFT), prev)
                        and ik_near(tables[L[0]], mid, -(H - LIFT), prev)
                        and ik_near(tables[L[0]], c, -H_next, prev)):
                    last_ok = c
                    break
            if last_ok is None:
                raise SystemExit(f"{L}: no reachable step at {H*1000:.0f} mm")
            target = last_ok
            if abs(feet[L][0] - target) < 1e-6:
                continue
            x0 = feet[L][0]
            feet[L][0] = x0 + 0.4 * (target - x0)
            add(0.35 * STEP_S, pose_now(L, LIFT))                      # lift while starting to move
            feet[L][0] = target
            add(0.4 * STEP_S, pose_now(L, LIFT))                       # swing out
            add(0.25 * STEP_S, pose_now())                             # put down
            add(SETTLE_S, pose_now())
    lie = dict(name="lie_down", loop=False, notes="steps the legs outward and lowers the body in 3 stages; hooves never slide",
               frames=frames)
    T = frames[-1]["t"]
    stand = dict(name="stand_up", loop=False, notes="reverse of lie_down: rises and steps the legs back in",
                 frames=[{"t": round(T - f["t"], 3), "pose": f["pose"]} for f in reversed(frames)])
    return lie, stand


def main():
    import animate
    lie, stand = build()
    for a in (lie, stand):
        p = os.path.join(HERE, "anims", a["name"] + ".json")
        json.dump(a, open(p, "w"), indent=1)
        rep, *_ = animate.run(p)
        print(a["name"], f"{a['frames'][-1]['t']:.1f} s", {k: rep[k] for k in ("peak_torque_pct", "max_body_tilt_deg", "upright", "body_travel_mm", "hoof_travel_mm", "clipped_to_limits")})
    sim = PigSim()
    sim.place(lie["frames"][-1]["pose"]); sim.hold(1.5, lie["frames"][-1]["pose"])
    print("crouch: belly", round(sim.belly_clearance() * 1000), "mm, body height", round(sim.d.qpos[2] * 1000), "mm, pitch",
          round(sim.body_rpy()[1], 1), "deg, servo load", round(100 * max(abs(v) for v in sim.torques().values()) / 1.08), "% of stall")
    print("crouch pose:", lie["frames"][-1]["pose"])


if __name__ == "__main__":
    main()
