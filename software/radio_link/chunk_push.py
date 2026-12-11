"""Reliable radio update for the closed pig (Dec 10). Talks to the pig through the handset on USB.

    python chunk_push.py COM5 push <file.py>              # the whole job: parts, switch-over (legs hold their pose)
    python chunk_push.py COM5 push <file.py> --maint      # via maintenance mode (legs LIMP: pig lying down or held)
    python chunk_push.py COM5 ping                        # is the pig listening for updates?

THE PIG MUST BE LYING DOWN OR HELD: in maintenance mode its legs are switched off (limp).

How it works, and why it is safe:
1. maint.txt is committed: the pig restarts into the loader's MAINTENANCE MODE (code.py), which runs only
   the radio update listener: no touch sensing, no legs, nothing competing with the flash writes (touch +
   flash writes froze the pig on Dec 9 and 10).
2. The module is cut into small parts, each its own file with a name unique to this build
   (<stem><crc>_NN.pt.txt). Each part is checked (size + CRC) and kept in /ota/parts on the pig. Progress is saved in
   ./chunks_<module>/state.json, so after a freeze or power cut just run the same command again: it carries
   on where it stopped. The running code is never touched until the switch-over.
3. The switch-over commits one small bootstrap <module>.py that joins the parts, checks length and CRC,
   and runs them. Commit keeps the old module as .bak; if the new one crashes or never confirms, the loader
   puts the old one back. If the pig program cannot start at all, the loader's RECOVERY MODE keeps the
   radio listener running, so a fix can always be sent.
"""
import argparse
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ota  # noqa: E402

PART = 200
HERE = os.path.dirname(os.path.abspath(__file__))


def talk(port, line, timeout=6.0):
    port.write((line + "\r\n").encode())
    end = time.time() + timeout
    buf = b""
    while time.time() < end:
        buf += port.read(port.in_waiting or 1)
        while b"\n" in buf:
            raw, buf = buf.split(b"\n", 1)
            text = raw.decode("utf-8", "replace").strip()
            if text.startswith(("OTA-ACK", "OTA-FAIL", "OTA-READY", "OTA-OFF")):
                return text
    return None


def pkt(port, op, xfer, seq, payload=b""):
    r = talk(port, "OTA " + ota.encode(ota.T_OTA, op, xfer, seq, payload).hex())
    return r is not None and r.startswith("OTA-ACK OK"), r


def build(src, part=PART):
    """Cut src into parts with build-unique names + a bootstrap. Returns the state dict."""
    data = open(src, "rb").read().replace(b"\r\n", b"\n")
    assert all(b < 128 for b in data), "ASCII only (parts are joined as text)"
    mod = os.path.splitext(os.path.basename(src))[0]
    crc = ota.crc32(data)
    # Every build gets its own part names: reusing the names of the parts the pig runs from mixed old and new
    # parts after a restart (Dec 10), so the pig could not load its legs module and restarted over and over.
    stem = "%s%04x" % (mod[:3], crc & 0xFFFF)
    d = os.path.join(HERE, "chunks_" + mod)
    os.makedirs(d, exist_ok=True)
    sp = os.path.join(d, "state.json")
    if os.path.exists(sp):
        st = json.load(open(sp))
        if st.get("crc") == crc and st.get("part") == part:
            return st  # same build: resume
    for old in os.listdir(d):
        os.remove(os.path.join(d, old))
    parts = [data[i:i + part] for i in range(0, len(data), part)]
    for i, p in enumerate(parts):
        open(os.path.join(d, "%s_%02d%s" % (stem, i, ota.PART_SUFFIX)), "wb").write(p)
    boot = ("# %s bootstrap (Dec 10): the code came over the radio in %d parts /ota/parts/%s_NN%s\n"
            "_d=''.join(open('/ota/parts/%s_%%02d%s'%%_i).read() for _i in range(%d))\n"
            "import ota as _o\n"
            "if len(_d)!=%d or _o.crc32(_d.encode())!=%d:\n    raise ImportError('%s parts incomplete')\n"
            "del _o\n"
            "exec(_d)\n") % (mod, len(parts), stem, ota.PART_SUFFIX, stem, ota.PART_SUFFIX, len(parts),
                             len(data), crc, mod)
    open(os.path.join(d, mod + ".py"), "w", newline="\n").write(boot)
    st = {"module": mod, "stem": stem, "n": len(parts), "crc": crc, "part": part, "done": [],
          "xfer": random.randrange(1, 0xFFFF), "maint": False, "installed": False}
    json.dump(st, open(sp, "w"))
    print("built", len(parts), "parts of", part, "bytes + bootstrap for", mod, "(%d bytes)" % len(data))
    return st


def open_port(name):
    import serial
    for _ in range(20):  # the port is sometimes briefly busy (another program peeking at it)
        try:
            port = serial.Serial(name, 115200, timeout=0.05)
            break
        except serial.SerialException:
            time.sleep(1)
    else:
        raise SystemExit("could not open " + name)
    time.sleep(0.3)
    port.reset_input_buffer()
    r = talk(port, "OTA ON")
    if r is None:
        raise SystemExit("the handset did not answer on %s: is its program running?" % name)
    time.sleep(0.8)
    return port


def send_file(port, xfer, name, data, commit=False):
    ok, r = pkt(port, ota.OP_BEGIN, xfer, 0, ota.begin_payload(name, len(data), ota.crc32(data)))
    chunks = [data[i:i + ota.CHUNK] for i in range(0, len(data), ota.CHUNK)]
    for k, c in enumerate(chunks):
        if ok:
            ok, r = pkt(port, ota.OP_DATA, xfer, k, c)
    if ok:
        ok, r = pkt(port, ota.OP_END, xfer, 0)
    if ok and commit:
        ok, r = pkt(port, ota.OP_COMMIT, xfer, 0)
    return ok, r


def ping(port, xfer):
    """Any answer means the pig is listening. A DATA packet with an impossible sequence number changes
    nothing on the pig (a BEGIN with another transfer id would make it throw away the staged parts)."""
    _, r = pkt(port, ota.OP_DATA, xfer, 9999, b"")
    return r is not None and r.startswith("OTA-ACK")


def wait_for_pig(port, xfer, why, minutes=3.0):
    end = time.time() + 60 * minutes
    said = False
    while time.time() < end:
        if ping(port, xfer):
            return True
        if not said:
            print("\n  waiting for the pig (%s). If it froze, switch it off and on; this carries on by itself." % why)
            said = True
        time.sleep(2)
    return False


def push(port, st, maint):
    d = os.path.join(HERE, "chunks_" + st["module"])
    sp = os.path.join(d, "state.json")

    def save():
        json.dump(st, open(sp, "w"))

    if not wait_for_pig(port, st["xfer"], "first contact"):
        return "no answer from the pig"
    if maint:  # every run: after a power cycle the pig starts its normal program again
        print("maintenance mode: the pig restarts with its legs OFF (it must be lying down or held)")
        ok, r = send_file(port, st["xfer"], "maint.txt", b"maintenance\n", commit=True)
        if not ok:  # e.g. the commit also installed parts staged earlier and outlasted the wait: carry on
            print("  maint.txt: %s (carrying on)" % r)
        st["maint"] = True
        save()
        time.sleep(4)
        if not wait_for_pig(port, st["xfer"], "restarting into maintenance mode"):
            return "the pig did not come back after maint.txt"
    t0 = time.time()
    fails = 0
    for i in range(st["n"]):
        if i in st["done"]:
            continue
        name = "%s_%02d%s" % (st["stem"], i, ota.PART_SUFFIX)
        data = open(os.path.join(d, name), "rb").read()
        while True:
            ok, r = send_file(port, st["xfer"], name, data)
            if ok:
                break
            fails += 1
            print("\n  part %d: %s" % (i, r))
            if not wait_for_pig(port, st["xfer"], "part %d" % i):
                return "STOPPED at part %d (saved %d of %d); run the same command again to carry on" % (
                    i, len(st["done"]), st["n"])
        st["done"].append(i)
        save()
        print("\r  part %d/%d saved" % (len(st["done"]), st["n"]), end="")
    dt = time.time() - t0
    print("\n  all %d parts saved in %.0f s (%d retries)" % (st["n"], dt, fails))
    boot = open(os.path.join(d, st["module"] + ".py"), "rb").read()
    for attempt in range(5):
        ok, r = send_file(port, st["xfer"], st["module"] + ".py", boot)
        if ok:
            ok, r = pkt(port, ota.OP_COMMIT, st["xfer"], 0)  # installs only the bootstrap: parts stay in /ota/parts
            if ok:
                st["installed"] = True
                save()
                return None
            # Installing ~80 files can outlast the handset's wait: the answer is lost although the commit
            # worked and the pig restarted. A restarted pig has forgotten the transfer ("no transfer"): then
            # the switch-over is done, and committing again would only overwrite the .bak of the old module.
            if wait_for_pig(port, st["xfer"], "switch-over"):
                _, r2 = pkt(port, ota.OP_DATA, st["xfer"], 9999, b"")
                if r2 and "pending" in r2 and (st["module"] + ".py") in r2:
                    st["installed"] = True
                    save()
                    print("  the pig restarted after the switch-over: done")
                    return None
        print("  switch-over attempt %d: %s" % (attempt + 1, r))
        if not wait_for_pig(port, st["xfer"], "switch-over"):
            break
    return "switch-over not confirmed: run the same command again"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port")
    ap.add_argument("cmd", choices=("push", "ping", "build"))
    ap.add_argument("file", nargs="?")
    ap.add_argument("--maint", action="store_true",
                    help="maintenance mode: legs LIMP for the whole update (pig must be lying down or held)")
    ap.add_argument("--no-maint", action="store_true", help="(default since Dec 10 evening) pig program keeps running")
    ap.add_argument("--part", type=int, default=PART, help="bytes per part (default %d)" % PART)
    a = ap.parse_args()
    if a.cmd == "build":
        build(a.file, a.part)
        return
    port = open_port(a.port)
    try:
        if a.cmd == "ping":
            print("pig is listening for updates" if ping(port, 1) else "no answer from the pig")
            return
        st = build(a.file, a.part)
        if st.get("installed"):
            print("this build is already installed")
            return
        err = push(port, st, a.maint)  # Dec 10: default is the running pig program (legs hold their pose)
        if err:
            print("NOT DONE:", err)
        else:
            print("INSTALLED: the pig restarts into its program; it keeps the update once it has run 20 s linked,")
            print("otherwise it puts the old module back by itself")
    finally:
        print(talk(port, "OTA OFF"))
        port.close()


if __name__ == "__main__":
    main()
