"""Faster walk / turn sweep (Dec 9): build crawl gaits, run them in the sim, report speed, tilt, torque, yaw."""
import json, math, os, sys, tempfile
import numpy as np
import gait
from animate import run
from pigsim import PigSim

D = dict(lift=10, drop=4, front_dx=12, rear_dx=-12, shift=6)
cands = [(24, 2.4), (28, 1.6), (32, 1.4), (36, 1.0), (40, 1.0), (32, 1.0)]
kind = sys.argv[1] if len(sys.argv) > 1 else "walk"
out = []
for stride, period in cands:
    ls, rs = (1.0, 1.0) if kind == "walk" else (-0.8, 0.8)
    g, bad = gait.build(stride, period=period, left_scale=ls, right_scale=rs, **D)
    if bad:
        print(stride, period, "out of reach", bad[:2]); continue
    p = os.path.join(tempfile.gettempdir(), "sweep_%d_%s.json" % (stride, period))
    json.dump(g, open(p, "w"))
    sim = PigSim()
    rep, rows, frames, _ = run(p, loops=4, sim=sim)
    w, x, y, z = sim.d.qpos[3:7]
    yaw = math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))
    T = rep["seconds"]
    print("stride %2d period %.1f | %s %5.1f mm/s | tilt %4.1f deg | peak torque %5.1f %% | upright %s | yaw %+6.1f deg (%.1f deg/s)" % (
        stride, period, "speed", rep["body_travel_mm"] / T, rep["max_body_tilt_deg"], rep["peak_torque_pct"], rep["upright"], yaw, yaw / T))
