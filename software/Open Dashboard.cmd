@echo off
rem Development dashboard: 3D sim, calibration, poses, animations, walk. http://127.0.0.1:8792
rem Needs: py -3 -m pip install mujoco numpy   (Web Serial needs Chrome or Edge)
start "" http://127.0.0.1:8792/
py -3 -B "%~dp0dashboard\server.py"
pause
