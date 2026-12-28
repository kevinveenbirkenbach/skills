"""
Args:
    --sleep: seconds before anything else.
    --mib, --held: MiB of memory held for that many seconds and given back.
    --cpu: seconds of processor time spent then.
    --rest: seconds slept at the end.
"""

import argparse
import time


def main() -> None:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for name in ("--sleep", "--held", "--cpu", "--rest"):
        parser.add_argument(name, type=float, required=True)
    parser.add_argument("--mib", type=int, required=True)
    args = parser.parse_args()
    time.sleep(args.sleep)
    held = b"1" * (args.mib << 20)
    time.sleep(args.held)
    del held
    end = time.process_time() + args.cpu
    while time.process_time() < end:
        pass
    time.sleep(args.rest)


main()
