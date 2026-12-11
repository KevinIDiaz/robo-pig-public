@echo off
rem Opens the MuJoCo simulation of the pig standing in its neutral pose. Drag an animation .json
rem onto this file to play it. Needs: py -3 -m pip install mujoco numpy
py -3 -B "%~dp0view.py" %*
if errorlevel 1 pause
