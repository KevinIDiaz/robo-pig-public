@echo off
rem Head calibration page (controller on USB, battery OFF). Edit PORT to your controllers COM port.
set PORT=COM5
start "" http://127.0.0.1:8796/
py -3 "%~dp0head_dashboard.py" %PORT%
pause
