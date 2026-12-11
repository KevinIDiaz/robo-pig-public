"""Interactive MuJoCo viewer for posing and playing animations.

  <venv python> -B software/sim/view.py                  stand in the neutral pose; pose with the sliders
  <venv python> -B software/sim/view.py anims/bow.json   play an animation (loops if "loop": true)

Posing: open the right panel > Control, and drag the joint sliders (radians; the console shows degrees).
Keys (click the 3D view first):
  P  print the current pose in leg degrees and, once calibrated, servo pulses; also appends it to out/poses.jsonl
  N  back to the neutral standing pose        Z  all joints to CAD zero
  R  restart the animation / re-drop the pig
Nothing here talks to the board.
"""
import json
import math
import os
import sys
import time

import mujoco
import mujoco.viewer

from pigsim import HERE, JOINTS, PigSim, load_animation, sample


def main():
    sim = PigSim()
    neutral_path = os.path.join(HERE, "neutral_pose.json")
    neutral = json.load(open(neutral_path))["pose_deg"] if os.path.exists(neutral_path) else {j: 0.0 for j in JOINTS}
    anim = frames = None
    if len(sys.argv) > 1:
        anim, frames = load_animation(sys.argv[1])
    state = dict(mode="anim" if frames else "pose", t0=time.time(), pending=None)

    def set_sliders(pose):
        for j in JOINTS:
            sim.d.ctrl[sim.aid[j]] = math.radians(pose[j])

    def key(k):
        if k == ord("P"):
            pose = {j: round(math.degrees(sim.d.ctrl[sim.aid[j]]), 1) for j in JOINTS}
            rec = dict(pose_deg=pose)
            if all(sim.cal.joints[j]["calibrated"] for j in JOINTS):
                rec["pulses_us"] = {j: sim.cal.deg_to_us(j, pose[j]) for j in JOINTS}
            print(json.dumps(rec))
            os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
            with open(os.path.join(HERE, "out", "poses.jsonl"), "a") as f:
                f.write(json.dumps(rec) + "\n")
        elif k == ord("N"):
            state.update(mode="pose", pending=neutral)
        elif k == ord("Z"):
            state.update(mode="pose", pending={j: 0.0 for j in JOINTS})
        elif k == ord("R"):
            state.update(t0=time.time(), pending="reset")

    sim.place(neutral)
    set_sliders(neutral)
    with mujoco.viewer.launch_passive(sim.m, sim.d, key_callback=key) as v:
        v.cam.distance, v.cam.azimuth, v.cam.elevation = 0.6, -135, -15
        while v.is_running():
            tic = time.time()
            with v.lock():
                if state["pending"] == "reset":
                    start = sample(frames, 0) if frames else neutral
                    sim.place(start); set_sliders(start)
                elif state["pending"] is not None:
                    set_sliders(state["pending"])
                state["pending"] = None
                if state["mode"] == "anim":
                    target = sample(frames, time.time() - state["t0"], anim.get("loop", False))
                else:  # sliders are the target; the servo model slews toward them
                    target = {j: math.degrees(sim.d.ctrl[sim.aid[j]]) for j in JOINTS}
                sim.step(target)
                if state["mode"] == "pose":  # keep the sliders where the user left them
                    set_sliders(target)
            v.sync()
            time.sleep(max(0.0, 0.02 - (time.time() - tic)))


if __name__ == "__main__":
    main()
