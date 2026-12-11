"""Robo-Pig pig board safemode.py (CircuitPython runs this when it starts in safe mode).

The pig is closed and its USB port can't be reached, so a pig stuck in safe mode (power LED on,
program not running) is useless. For every automatic safe-mode reason (power dip, watchdog, crash)
restart after a short wait; only a deliberate safe mode (button at start-up) is left alone.
"""
import microcontroller
import supervisor
import time

if supervisor.runtime.safe_mode_reason != supervisor.SafeModeReason.USER:
    time.sleep(2)
    microcontroller.reset()
