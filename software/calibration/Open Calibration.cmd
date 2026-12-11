@echo off
rem Serves the calibration page on this PC only and opens it (Web Serial needs Chrome or Edge).
cd /d "%~dp0"
start "" http://127.0.0.1:8791/dashboard.html
py -3 -m http.server 8791 --bind 127.0.0.1
