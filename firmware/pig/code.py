"""Robo-Pig pig board loader (Dec 10 recovery version). NEVER sent over the radio; installed over USB only.

Normal start: runs pig_main.py (the real pig program) under an 8 s watchdog.

Safety nets, so a closed pig can ALWAYS be fixed over the radio:
- A fresh update (/ota/pending) that crashes or never confirms is rolled back to the .bak files.
- RECOVERY MODE: if the pig program fails to start 3 times in a row (crash, hang or watchdog), the loader
  stops restarting and runs only a radio update listener, built from the protected files ota.py and
  pair_config.py. Legs stay switched off (PCA9685 OE high) and nothing else runs. Send a fixed file with
  ota_push.py / chunk_push.py; the commit restarts the pig into the normal program.
- MAINTENANCE MODE: committing a tiny file named maint.txt makes the next start go straight to the same
  listener: no touch sensing, no legs, nothing competing with the flash writes. chunk_push.py uses it for
  big updates. The pig must be LYING DOWN or held (legs go limp).
- Unplugging the battery (a real power-up) always gives the normal program a fresh try.
The bad-start counter lives in microcontroller.nvm[0]; pig_main.py clears it after 20 s of running.
"""
import time

import microcontroller

NVM_BAD = 0
BAD_STARTS_FOR_RECOVERY = 3


def _bad():
    v = microcontroller.nvm[NVM_BAD]
    return 0 if v == 0xFF else v


def _set_bad(v):
    try:
        if microcontroller.nvm[NVM_BAD] != v:
            microcontroller.nvm[NVM_BAD] = v
    except Exception:  # noqa: BLE001
        pass


def listen(why):
    """Radio update listener only. Never returns: a commit (or a hang) restarts the board."""
    import digitalio
    try:  # legs off in hardware (OE high); if the pin is still held by the failed program it is already high
        oe = digitalio.DigitalInOut(microcontroller.pin.GPIO7)
        oe.switch_to_output(value=True)
    except Exception:  # noqa: BLE001
        pass
    print("PIG LOADER:", why)
    print("PIG LOADER: RADIO UPDATE LISTENER ONLY - legs off, pig program not running")
    try:
        from watchdog import WatchDogMode
        microcontroller.watchdog.timeout = 8
        microcontroller.watchdog.mode = WatchDogMode.RESET
    except Exception:  # noqa: BLE001
        pass
    import espnow
    import ota
    import pair_config

    def mac(s):
        return bytes(int(p, 16) for p in s.split(":"))

    handset = mac(pair_config.HANDSET_MAC)
    radio = espnow.ESPNow()
    if getattr(pair_config, "ENCRYPT", True):
        radio.set_pmk(pair_config.PMK)
        peer = espnow.Peer(mac=handset, lmk=pair_config.LMK, encrypted=True)
    else:
        peer = espnow.Peer(mac=handset)
    radio.peers.append(peer)
    fs = ota.BoardFS()
    rx = ota.Receiver(fs)
    if not ota.writable():
        print("PIG LOADER: drive not writable (no /ota_on): radio updates cannot be saved")
    n = 0
    while True:
        try:
            microcontroller.watchdog.feed()
        except Exception:  # noqa: BLE001
            pass
        try:
            packet = radio.read()
        except (ValueError, RuntimeError):
            packet = None
        if packet is None:
            time.sleep(0.002)
            continue
        if packet.mac is None or bytes(packet.mac) != handset or not ota.is_ota(packet.msg):
            continue  # drive commands from the handset: ignored here
        reply = rx.handle(packet.msg, stopped=True)
        if reply is not None:
            try:
                radio.send(reply, peer)
            except Exception:  # noqa: BLE001
                pass
        n += 1
        if rx.commit_requested:
            print("PIG LOADER: update installed after", n, "packets - restarting into the pig program")
            _set_bad(0)
            time.sleep(0.5)
            microcontroller.reset()


# ---- what kind of start is this?
try:
    if microcontroller.cpu.reset_reason == microcontroller.ResetReason.POWER_ON:
        _set_bad(0)  # battery plugged in: always give the pig program a fresh try
except Exception:  # noqa: BLE001
    pass

try:
    import ota
    _fs = ota.BoardFS()
    _boots = ota.note_boot(_fs)
    if _boots > ota.MAX_BOOTS:
        print("PIG LOADER: the update never confirmed after", _boots - 1, "starts - restoring:", ota.rollback(_fs))
        _set_bad(0)
    elif _boots:
        print("PIG LOADER: fresh update, start", _boots, "of", ota.MAX_BOOTS)
    if _fs.exists("/maint.txt"):
        _fs.remove("/maint.txt")
        try:
            ota.confirm(_fs)  # maint.txt itself is not a program change to wait for
        except Exception:  # noqa: BLE001
            pass
        listen("MAINTENANCE MODE requested (maint.txt)")
except Exception as exc:  # noqa: BLE001 - read-only drive or no ota.py: just run the program
    print("PIG LOADER: update check skipped:", repr(exc))

_b = _bad()
if _b >= BAD_STARTS_FOR_RECOVERY:
    listen("RECOVERY MODE: the pig program failed to start {} times in a row".format(_b))
_set_bad(_b + 1)  # cleared by pig_main.py after 20 s of running

try:  # 8 s watchdog from here on: a program that hangs, even while starting, restarts the board
    from watchdog import WatchDogMode
    microcontroller.watchdog.timeout = 8
    microcontroller.watchdog.mode = WatchDogMode.RESET
except Exception as exc:  # noqa: BLE001
    print("PIG LOADER: watchdog unavailable:", repr(exc))

try:
    import pig_main  # noqa: F401 - runs forever
except KeyboardInterrupt:
    microcontroller.watchdog.mode = None  # Ctrl-C on the console: stop the watchdog so the REPL stays usable
    print("PIG LOADER: stopped by Ctrl-C, watchdog off")
except Exception as exc:  # noqa: BLE001
    print("PIG LOADER: program stopped:", repr(exc))
    try:
        import ota
        fs = ota.BoardFS()
        if ota.pending(fs) is not None:
            print("PIG LOADER: the update did not start cleanly - restoring:", ota.rollback(fs))
            _set_bad(0)
    except Exception as exc2:  # noqa: BLE001
        print("PIG LOADER: roll back failed:", repr(exc2))
    # (the next start enters recovery mode once the counter reaches 3: a clean start, radio not in use)
    time.sleep(1)
    microcontroller.reset()
