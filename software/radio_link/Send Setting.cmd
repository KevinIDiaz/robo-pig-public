@echo off
rem Send a small settings file (head.txt, trim.txt or touch.txt) to the pig. It applies within
rem half a second, with no restart. Same setup as Update Pig.cmd. Drag the .txt file onto this icon.
set PORT=COM5
py -3 "%~dp0ota_push.py" %PORT% --no-commit %1
pause
