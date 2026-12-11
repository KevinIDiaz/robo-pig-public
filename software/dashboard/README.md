# Robo-Pig development dashboard

Double-click **software/Open Dashboard.cmd**. It starts a server on this PC only and opens http://127.0.0.1:8792 in Edge. Web Serial (the board connection) needs Edge or Chrome. The page loads three.js from unpkg.com, so it needs internet.

| Tab | What it does |
| --- | --- |
| **Calibrate** | Everything from the old calibration page: PCA channel per joint, jog, record back/neutral/forward, test sweep, release, and STOP (button or Space). New here: **Save to project** writes `software/calibration/servo_calibration.json` and the sim uses it straight away. **Go to sim 0°** moves to the sim's zero angle. A **CAD neutral ghost** in the 3D view lets you match the real leg and press Record neutral, and the **scale check** lets you correct µs per degree. |
| **Pose** | 8 sliders in leg degrees, with the servo pulse shown beside each. **Simulate 3 s with physics** checks the pose. **Add as keyframe** sends it to Animate. *Pose mode on the real legs* holds all 8 servos together, ramped and clamped to the recorded limits. It only works after you tick that the pig is supported. |
| **Animate** | Keyframe editor, a no-physics preview, a physics simulation with servo-load bars, saving to `software/sim/anims/`, and **Play on legs**, which eases to the first frame and then streams at 50 Hz. |
| **Stand & walk** | Re-runs the neutral standing search, has a crawl-walk generator with sliders that simulates the walk, and shows the calibration check report. |

The 3D view shows the live pose. When the board is connected, it also shows what the board is holding. Its timeline plays back physics results, which come from MuJoCo with the real masses and the MG996R model.

The server is `dashboard/server.py`, with its API documented in the file header. The board protocol additions (LIM, POSE, RELPOSE) are in `calibration/calib_core.py`. The old `calibration/dashboard.html` still works on its own.
