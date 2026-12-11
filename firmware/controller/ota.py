"""Robo-Pig over-the-radio file updates (handset -> pig, over the paired, encrypted ESP-NOW link).

Why: once the pig is closed its USB port cannot be reached. The PC sends files to the handset over
USB serial; the handset (bridge mode) forwards them to the pig in small packets and waits for an
acknowledgement for every packet.

Safety rules (the pig must never end up unbootable):
- The pig only accepts update packets from the paired handset MAC, on the encrypted peer.
- The pig only accepts an update while it is STOPPED. Bridge mode stops the handset's drive
  commands, so the pig is already STOPPED by link loss when the update starts.
- Every file is first written to /ota/<name>.part and checked against its size and CRC32.
  Nothing on the pig changes until the whole set has arrived and been checked.
- COMMIT copies the current files to /ota/<name>.bak, moves the new ones into place, writes
  /ota/pending and resets the board.
- code.py on the pig is a small loader that is never updated over the radio. If the new program
  crashes, or never confirms that it is running, the loader puts the .bak files back and resets.
- code.py and boot.py themselves can never be sent (PROTECTED).

Packet layout (all little-endian), max 250 bytes per ESP-NOW packet:
  magic u16 | version u8 | type u8 (T_OTA / T_OTA_ACK) | op u8 | xfer u16 | seq u16 | payload
Ops: BEGIN (payload: size u32, crc u32, name utf-8), DATA (seq = chunk number, payload = bytes),
     END (check the file), COMMIT (install the set and reset), ABORT (drop everything staged).
ACK payload: status u8 (OK / ERR_*), then an optional short text.
"""

import struct

MAGIC = 0x5250
VERSION = 1
T_OTA = 3  # handset -> pig
T_OTA_ACK = 4  # pig -> handset

OP_BEGIN, OP_DATA, OP_END, OP_COMMIT, OP_ABORT = 1, 2, 3, 4, 5
OK, ERR_STATE, ERR_SEQ, ERR_CRC, ERR_NAME, ERR_FS, ERR_NOT_STOPPED = 0, 1, 2, 3, 4, 5, 6
STATUS_NAMES = {OK: "OK", ERR_STATE: "ERR_STATE", ERR_SEQ: "ERR_SEQ", ERR_CRC: "ERR_CRC",
                ERR_NAME: "ERR_NAME", ERR_FS: "ERR_FS", ERR_NOT_STOPPED: "ERR_NOT_STOPPED"}

HDR_FMT = "<HBBBHH"
HDR_LEN = struct.calcsize(HDR_FMT)  # 9 bytes
CHUNK = 200  # data bytes per packet
OTA_DIR = "/ota"
PENDING = OTA_DIR + "/pending"
PARTS_DIR = "/ota/parts"
PART_SUFFIX = ".pt.txt"  # pieces of a big module, see Receiver (OP_END)
PROTECTED = ("code.py", "boot.py", "ota.py", "pair_config.py", "settings.toml")
BOOTS = OTA_DIR + "/boots"
MAX_BOOTS = 3  # starts allowed for a fresh update before it is rolled back (catches hangs)
CONFIRM_MS = 20000  # the new program must run this long (and hear the handset) before it is kept


def crc32(data, crc=0):
    """CRC-32 (same result as zlib/binascii.crc32), pure Python so it runs everywhere."""
    crc ^= 0xFFFFFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ (0xEDB88320 if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


def encode(kind, op, xfer, seq, payload=b""):
    return struct.pack(HDR_FMT, MAGIC, VERSION, kind, op, xfer & 0xFFFF, seq & 0xFFFF) + bytes(payload)


def decode(data, kind):
    """Returns (op, xfer, seq, payload) or None if this is not an update packet of that kind."""
    if data is None or len(data) < HDR_LEN:
        return None
    data = bytes(data)
    magic, ver, k, op, xfer, seq = struct.unpack(HDR_FMT, data[:HDR_LEN])
    if magic != MAGIC or ver != VERSION or k != kind:
        return None
    return op, xfer, seq, data[HDR_LEN:]


def is_ota(data):
    return data is not None and len(data) >= HDR_LEN and data[3] == T_OTA and data[0] == 0x50 and data[1] == 0x52


def begin_payload(name, size, crc):
    return struct.pack("<II", size, crc) + name.encode("utf-8")


def ack(xfer, seq, status, text=""):
    return encode(T_OTA_ACK, 0, xfer, seq, bytes([status]) + text.encode("utf-8")[:40])


def safe_name(name):
    """Plain file names in the board's root only (no folders, no protected files)."""
    if not name or "/" in name or "\\" in name or ".." in name or name.startswith("."):
        return False
    if name in PROTECTED or len(name) > 40:
        return False
    return name.endswith(".py") or name.endswith(".json") or name.endswith(".txt") or name.endswith(".wav")


class Receiver:
    """Pig side. fs is a small object with open/rename/remove/exists/mkdir (see BoardFS), so the
    same logic runs in the PC tests with a fake file system."""

    def __init__(self, fs):
        self.fs = fs
        self.xfer = None
        self.name = None
        self.size = 0
        self.crc = 0
        self.got = 0
        self.run_crc = 0
        self.next_seq = 0
        self.f = None
        self.staged = []  # names checked and waiting for COMMIT
        self.last = None  # (xfer, seq, reply) so a repeated packet gets the same answer
        self.commit_requested = False

    def _close(self):
        if self.f is not None:
            try:
                self.f.close()
            except Exception:  # noqa: BLE001
                pass
            self.f = None

    def abort(self):
        self._close()
        for n in self.staged + ([self.name] if self.name else []):
            for suffix in (".part", ".new"):
                try:
                    self.fs.remove(OTA_DIR + "/" + n + suffix)
                except Exception:  # noqa: BLE001
                    pass
        self.staged, self.name, self.xfer = [], None, None

    def handle(self, data, stopped):
        """One packet in, one reply out (bytes), or None if it is not an update packet."""
        pkt = decode(data, T_OTA)
        if pkt is None:
            return None
        op, xfer, seq, payload = pkt
        if self.last is not None and self.last[0] == xfer and self.last[1] == (op, seq):
            return self.last[2]  # the handset did not hear our answer: repeat it
        reply = ack(xfer, seq, *self._handle(op, xfer, seq, payload, stopped))
        self.last = (xfer, (op, seq), reply)
        return reply

    def _handle(self, op, xfer, seq, payload, stopped):
        if not stopped:
            return ERR_NOT_STOPPED, "pig must be STOPPED"
        if op == OP_ABORT:
            self.abort()
            return OK, "aborted"
        if op == OP_BEGIN:
            if self.xfer is not None and xfer != self.xfer:
                self.abort()  # a new update replaces an unfinished one
            self._close()
            if len(payload) < 9:
                return ERR_STATE, "short BEGIN"
            size, crc = struct.unpack("<II", payload[:8])
            name = payload[8:].decode("utf-8")
            if not safe_name(name):
                return ERR_NAME, name
            try:
                if not self.fs.exists(OTA_DIR):
                    self.fs.mkdir(OTA_DIR)
                self.f = self.fs.open(OTA_DIR + "/" + name + ".part", "wb")
            except Exception as exc:  # noqa: BLE001
                return ERR_FS, str(exc)
            self.xfer, self.name, self.size, self.crc = xfer, name, size, crc
            self.got, self.run_crc, self.next_seq = 0, 0, 0
            return OK, name
        if self.xfer is None or xfer != self.xfer:
            # also says which update is installed but not yet confirmed: chunk_push.py uses it to tell
            # "my commit worked, only its answer was lost" from "the pig restarted before the commit"
            try:
                p = pending(self.fs)
            except Exception:  # noqa: BLE001
                p = None
            return ERR_STATE, "no transfer" + ("; pending " + ",".join(p) if p else "")
        if op == OP_DATA:
            if self.f is None:
                return ERR_STATE, "no open file"
            if seq != self.next_seq:
                return ERR_SEQ, str(self.next_seq)
            try:
                self.f.write(payload)
            except Exception as exc:  # noqa: BLE001
                self.abort()
                return ERR_FS, str(exc)
            self.got += len(payload)
            self.run_crc = crc32(payload, self.run_crc)
            self.next_seq += 1
            return OK, ""
        if op == OP_END:
            self._close()
            if self.got != self.size or self.run_crc != self.crc:
                try:
                    self.fs.remove(OTA_DIR + "/" + self.name + ".part")
                except Exception:  # noqa: BLE001
                    pass
                return ERR_CRC, "size {} crc {:08x}".format(self.got, self.run_crc)
            if self.name.endswith(PART_SUFFIX):
                # A piece of a big module (chunk_push.py, Dec 10): kept for good in /ota/parts, never staged,
                # never installed to the root (the FAT root directory only holds ~500 entries) and never
                # thrown away by a later transfer. The module's small bootstrap reads the pieces from there.
                try:
                    if not self.fs.exists(PARTS_DIR):
                        self.fs.mkdir(PARTS_DIR)
                    keep = PARTS_DIR + "/" + self.name
                    if self.fs.exists(keep):
                        self.fs.remove(keep)
                    self.fs.rename(OTA_DIR + "/" + self.name + ".part", keep)
                except Exception as exc:  # noqa: BLE001
                    return ERR_FS, str(exc)
                return OK, "kept"
            try:
                new = OTA_DIR + "/" + self.name + ".new"
                if self.fs.exists(new):
                    self.fs.remove(new)
                self.fs.rename(OTA_DIR + "/" + self.name + ".part", new)
            except Exception as exc:  # noqa: BLE001
                return ERR_FS, str(exc)
            if self.name not in self.staged:
                self.staged.append(self.name)
            return OK, "checked"
        if op == OP_COMMIT:
            if not self.staged:
                return ERR_STATE, "nothing staged"
            try:
                install(self.fs, self.staged)
            except Exception as exc:  # noqa: BLE001
                return ERR_FS, str(exc)
            self.commit_requested = True  # the main loop resets the board after sending this reply
            return OK, "installed {}".format(len(self.staged))
        return ERR_STATE, "op {}".format(op)


def install(fs, names):
    """Back up the current files, move the checked ones into place, mark the update as pending."""
    for n in names:
        if fs.exists("/" + n):
            bak = OTA_DIR + "/" + n + ".bak"
            if fs.exists(bak):
                fs.remove(bak)
            fs.rename("/" + n, bak)
        fs.rename(OTA_DIR + "/" + n + ".new", "/" + n)
    with fs.open(PENDING, "w") as f:
        f.write("\n".join(names))


def pending(fs):
    try:
        with fs.open(PENDING, "r") as f:
            return [n for n in f.read().split("\n") if n]
    except OSError:
        return None


def rollback(fs):
    """Put every .bak listed in /ota/pending back. Returns the names restored."""
    names = pending(fs) or []
    restored = []
    for n in names:
        bak = OTA_DIR + "/" + n + ".bak"
        if fs.exists(bak):
            if fs.exists("/" + n):
                fs.remove("/" + n)
            fs.rename(bak, "/" + n)
            restored.append(n)
        elif fs.exists("/" + n):
            fs.remove("/" + n)  # a brand-new file with nothing to go back to
    for p in (PENDING, BOOTS):
        if fs.exists(p):
            fs.remove(p)
    return restored


def confirm(fs):
    """The new program is running fine: keep it (the .bak files stay for a manual roll back)."""
    for p in (PENDING, BOOTS):
        if fs.exists(p):
            fs.remove(p)


def note_boot(fs):
    """Count starts of a fresh, unconfirmed update. Returns the count (0 if nothing is pending)."""
    if pending(fs) is None:
        return 0
    n = 0
    try:
        with fs.open(BOOTS, "r") as f:
            n = int(f.read() or 0)
    except (OSError, ValueError):
        n = 0
    n += 1
    with fs.open(BOOTS, "w") as f:
        f.write(str(n))
    return n


class BoardFS:
    """The real CircuitPython file system (needs boot.py to have remounted it writable for code)."""

    def __init__(self):
        import os
        self.os = os

    def open(self, path, mode):
        return open(path, mode)

    def rename(self, a, b):
        self.os.rename(a, b)

    def remove(self, path):
        self.os.remove(path)

    def mkdir(self, path):
        self.os.mkdir(path)

    def exists(self, path):
        try:
            self.os.stat(path)
            return True
        except OSError:
            return False


def writable():
    """True if the code can write the file system (boot.py found /ota_on and remounted it)."""
    try:
        with open("/ota/.probe", "w") as f:
            f.write("x")
        import os
        os.remove("/ota/.probe")
        return True
    except OSError:
        try:
            import os
            os.mkdir("/ota")
            return writable()
        except OSError:
            return False


def send_wait(radio, peer, pig_mac, pkt, now_ms, sleep, timeout_ms=300, tries=8):
    """Handset bridge: send one update packet to the pig and wait for its matching answer.
    Returns (status, text) or None if the pig never answered."""
    op, xfer, seq, _ = decode(pkt, T_OTA)
    for _ in range(tries):
        try:
            radio.send(pkt, peer)
        except Exception:  # noqa: BLE001
            sleep(0.02)
            continue
        end = now_ms() + timeout_ms
        while now_ms() < end:
            try:
                p = radio.read()
            except (ValueError, RuntimeError):
                p = None
            if p is None:
                sleep(0.002)
                continue
            if p.mac is None or bytes(p.mac) != pig_mac:
                continue
            a = decode(p.msg, T_OTA_ACK)
            if a is None or a[1] != xfer or a[2] != seq:
                continue  # a status packet, or an old answer
            payload = a[3]
            return payload[0], payload[1:].decode("utf-8")
    return None
