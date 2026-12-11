"""Robo-Pig pig board boot.py (radio updates).

If the file /ota_on exists, the CIRCUITPY drive is made writable for the pig's own program, so it
can install updates sent over the radio. The PC then sees the drive READ-ONLY over USB.

To edit files over USB again: open the serial console (REPL) and type
    import os; os.remove("/ota_on")
then press RESET. To turn radio updates back on: create an empty file named ota_on.
"""
import storage

try:
    open("/ota_on").close()
    storage.remount("/", readonly=False)
except OSError:
    pass
