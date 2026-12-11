"""Send files to the closed pig over the radio, through the handset on USB.

    python ota_push.py COM5 pig_main.py robopig_link.py behavior.py
    python ota_push.py COM5 --abort-after 5 pig_main.py      (test: stop part-way)

Needs pyserial (pip install pyserial). The handset must run handset/code.py with the
bridge (OTA ON / OTA OFF lines). The pig must run the loader code.py + pig_main.py from pig_ota/
and have the file /ota_on. Nothing on the pig changes until every file has arrived and passed its
size and CRC check; then COMMIT installs them, keeps .bak copies and restarts the pig. If the new
program does not run cleanly for 20 s with the handset linked, the pig puts the old files back.
"""
import argparse
import os
import random
import sys
import time

import serial

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ota  # noqa: E402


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


def packet(port, op, xfer, seq, payload=b""):
    reply = talk(port, "OTA " + ota.encode(ota.T_OTA, op, xfer, seq, payload).hex())
    if reply is None:
        raise SystemExit("no answer from the handset (is handset/code.py running on that port?)")
    if not reply.startswith("OTA-ACK OK"):
        raise SystemExit("pig said: " + reply)
    return reply


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--abort-after", type=int, default=None, help="test: stop after N data packets")
    ap.add_argument("--corrupt", action="store_true", help="test: send a wrong CRC")
    ap.add_argument("--no-commit", action="store_true")
    ap.add_argument("--gap", type=float, default=0.0, help="seconds to wait between data packets (slower, gentler)")
    a = ap.parse_args()

    for _ in range(20):  # the port is sometimes briefly busy (another program probing serial ports)
        try:
            port = serial.Serial(a.port, 115200, timeout=0.05)
            break
        except serial.SerialException:
            time.sleep(1)
    else:
        raise SystemExit("could not open " + a.port)
    time.sleep(0.3)
    port.reset_input_buffer()
    print(talk(port, "OTA ON") or "no answer to OTA ON")
    time.sleep(0.8)  # let the pig notice the link loss and STOP
    xfer = random.randrange(1, 0xFFFF)
    t0 = time.time()
    sent = 0
    try:
        for path in a.files:
            data = open(path, "rb").read()
            name = os.path.basename(path)
            crc = ota.crc32(data) ^ (1 if a.corrupt else 0)
            print(packet(port, ota.OP_BEGIN, xfer, 0, ota.begin_payload(name, len(data), crc)))
            chunks = [data[i:i + ota.CHUNK] for i in range(0, len(data), ota.CHUNK)]
            for i, c in enumerate(chunks):
                if a.abort_after is not None and sent >= a.abort_after:
                    print("TEST: stopping part-way on purpose (nothing should change on the pig)")
                    return
                packet(port, ota.OP_DATA, xfer, i, c)
                sent += 1
                if a.gap:
                    time.sleep(a.gap)
                print("\r  {} {}/{} packets".format(name, i + 1, len(chunks)), end="")
            print()
            print(packet(port, ota.OP_END, xfer, 0))
        if a.no_commit:
            print("staged only (no commit)")
            return
        print(packet(port, ota.OP_COMMIT, xfer, 0))
        print("done in {:.1f} s: the pig is restarting with the new files".format(time.time() - t0))
    finally:
        print(talk(port, "OTA OFF") or "no answer to OTA OFF")
        port.close()


if __name__ == "__main__":
    main()
