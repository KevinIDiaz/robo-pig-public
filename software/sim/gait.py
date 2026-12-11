"""Generate a slow, statically stable crawl walk (one hoof in the air at a time) as an animation file.

  <venv python> -B software/sim/gait.py [--stride 24] [--lift 10] [--period 2.4] [--drop 4]
  then: animate.py anims/walk_crawl.json --loops 3   (check)   or   view.py anims/walk_crawl.json (watch)

Hoof paths are planned in millimetres around the neutral stance (neutral_pose.json), turned into leg
degrees with the CAD leg geometry (inverse kinematics), and written as keyframes every 50 ms.
The legs only swing fore-aft (no sideways hip joint), so the body cannot sway over the supporting
hooves; stability comes from the wide stance and slow swings.
--drop lowers the body a little from the neutral height so the legs have reach for the stride.
"""
import argparse
import json
import math
import os

from pigsim import HERE, JOINTS, PigSim, fk_table, ik

ORDER = ["RL", "FL", "RR", "FR"]  # classic crawl sequence


def build(stride, lift, period, drop, front_dx=12.0, rear_dx=-12.0, dt=0.04, smooth=False, swing=0.25,
          left_scale=1.0, right_scale=1.0, shift=6.0):
    sim = PigSim()
    neutral = json.load(open(os.path.join(HERE, "neutral_pose.json")))["metrics"]
    H = (neutral["hoof_below_hip_mm"] - drop) / 1000.0
    # the stride is centred on these hoof positions (mm ahead of the hip); the neutral stance can be wider
    # than the walk can use, because a hoof at the front of its reach has no room left to step forward
    base = {"F": front_dx / 1000.0, "R": rear_dx / 1000.0}
    tables = {"F": fk_table(sim, "FL"), "R": fk_table(sim, "RL")}
    S0, Lh = stride / 1000.0, lift / 1000.0
    frames, bad = [], []
    n = int(round(period / dt))
    for i in range(n + 1):
        t = i * dt
        ph = (t / period) % 1.0 if i < n else 0.0
        pose = {}
        # fore/aft body sway: lean the body toward the rear pair while a front hoof is up and toward the
        # front pair while a rear hoof is up, so the COM sits inside the three planted hooves (the legs
        # cannot sway sideways). +b = body forward = every hoof moves back relative to the body.
        b = shift / 1000.0 * math.cos(4 * math.pi * (ph - 0.125))
        for k, L in enumerate(ORDER):
            S = S0 * (left_scale if L[1] == "L" else right_scale)  # shorter strides on one side = turn
            p = (ph - k / 4.0) % 1.0  # 0..swing in the air, then on the ground
            # swing < 0.25 leaves a moment with all four hooves down between steps (weight settles)
            if p < swing:
                u = p / swing
                if smooth:
                    # leave and land moving backward at the stance speed (no scuff at lift-off/touch-down):
                    # cubic Hermite from -S/2 to +S/2 with end slopes equal to the stance velocity
                    m = -S * (swing / (1 - swing))  # stance dx per unit of swing phase
                    h00, h10, h01, h11 = 2*u**3 - 3*u**2 + 1, u**3 - 2*u**2 + u, -2*u**3 + 3*u**2, u**3 - u**2
                    x = h00 * (-S / 2) + h10 * m + h01 * (S / 2) + h11 * m
                    z = -H + Lh * math.sin(math.pi * u) ** 2 * (1.0 if u < 0.5 else 1.0)
                else:
                    x = -S / 2 + S * (0.5 - 0.5 * math.cos(math.pi * u))
                    z = -H + Lh * math.sin(math.pi * u)
            else:
                u = (p - swing) / (1 - swing)
                x = S / 2 - S * u
                z = -H
            hoof = ik(tables[L[0]], base[L[0]] + x - b, z)
            if hoof is None:
                bad.append((round(t, 2), L))
                hoof = (0.0, 0.0)
            pose[f"{L}_hip"], pose[f"{L}_knee"] = round(hoof[0], 2), round(hoof[1], 2)
        frames.append({"t": round(t, 3), "pose": pose})
    return dict(name="walk_crawl", loop=True, interp="linear",
                notes=f"crawl walk: stride {stride} mm, lift {lift} mm, period {period} s, body {drop} mm below neutral",
                frames=frames), bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stride", type=float, default=24)
    ap.add_argument("--lift", type=float, default=10)
    ap.add_argument("--period", type=float, default=2.4)
    ap.add_argument("--drop", type=float, default=4)
    ap.add_argument("--front-dx", type=float, default=12, help="front hoof centre, mm ahead of the hip")
    ap.add_argument("--rear-dx", type=float, default=-12, help="rear hoof centre, mm ahead of the hip")
    ap.add_argument("--shift", type=float, default=6, help="fore/aft body sway toward the planted hooves, mm")
    ap.add_argument("--out", default=os.path.join(HERE, "anims", "walk_crawl.json"))
    a = ap.parse_args()
    anim, bad = build(a.stride, a.lift, a.period, a.drop, a.front_dx, a.rear_dx, shift=a.shift)
    if bad:
        raise SystemExit(f"unreachable hoof positions (time, leg): {bad[:8]} ... lower --stride/--lift or raise --drop")
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(anim, open(a.out, "w"), indent=1)
    print("wrote", a.out, "-", anim["notes"])


if __name__ == "__main__":
    main()
