"""Write pair_config.py for the Robo-Pig pig + handset pair (run on the PC, not a board).

Usage (from the Robo-Pig folder):
    python software/radio_link/make_pair_config.py --pig aa:bb:cc:dd:ee:01 --handset aa:bb:cc:dd:ee:02

Copy the resulting pair_config.py to BOTH boards' CIRCUITPY drives. The two
random 16-byte keys make the link encrypted, so a third ESP32 cannot pose as
the handset just by copying its MAC address. Keep the file private; if it is
lost, run this again and copy the new file to both boards.
"""

import argparse
import datetime
import pathlib
import secrets
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import robopig_link as link  # noqa: E402

TEMPLATE = '''# Robo-Pig radio pairing. Generated {when} by make_pair_config.py.
# The SAME file goes on BOTH boards (pig and handset).
PIG_MAC = "{pig}"
HANDSET_MAC = "{handset}"
ENCRYPT = {encrypt}
PMK = {pmk!r}
LMK = {lmk!r}
'''


def render(pig, handset, encrypt=True, pmk=None, lmk=None):
    pig_b, handset_b = link.parse_mac(pig), link.parse_mac(handset)
    if pig_b == handset_b:
        raise ValueError("the pig and handset MACs must differ")
    return TEMPLATE.format(
        when=datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        pig=link.format_mac(pig_b), handset=link.format_mac(handset_b), encrypt=encrypt,
        pmk=pmk if pmk is not None else secrets.token_bytes(16),
        lmk=lmk if lmk is not None else secrets.token_bytes(16))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pig", required=True, help="MAC printed by the pig board, e.g. 3c:84:27:aa:bb:cc")
    ap.add_argument("--handset", required=True, help="MAC printed by the handset board")
    ap.add_argument("--no-encrypt", action="store_true", help="fallback only if encrypted ESP-NOW fails")
    ap.add_argument("--out", default=str(pathlib.Path(__file__).resolve().parent / "pair_config.py"))
    args = ap.parse_args()
    text = render(args.pig, args.handset, encrypt=not args.no_encrypt)
    pathlib.Path(args.out).write_text(text, encoding="utf-8")
    print("Wrote", args.out)
    print("Copy this file to BOTH boards' CIRCUITPY drives (same file on each).")


if __name__ == "__main__":
    main()
