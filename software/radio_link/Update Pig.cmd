@echo off
rem Send ONE changed pig file over the radio (big .py files go in small, checked pieces).
rem Before: controller plugged into this PC by USB with its battery switch OFF; pig powered and linked.
rem Use: drag ONE file onto this icon, or run   "Update Pig.cmd" pig_legs.py
rem Edit PORT below to your controllers COM port (Device Manager > Ports).
set PORT=COM5
py -3 "%~dp0chunk_push.py" %PORT% push %1
pause
