#!/usr/bin/env python3
"""
Args:
    --logs DIR: outside the repository; receives <target>.log per target, a
        slash in its name written as `%2F`.
    TARGET: a target of the Makefile here. All of them run, one after the
        other, past a red one.

Returns:
    `<target>: exit <code>, <seconds> s` per target. Below a red one stands
    the end of its log, below a green one every line that tells of skipped
    work, at most SHOWN lines each.

Exit codes:
    1 a target was red, or make cannot start here.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

SHOWN = 20
SKIPPED = re.compile(r"skip|not installed|not found|up to date|nothing to be done", re.IGNORECASE)


def run(target: str, log: Path) -> int:
    start = time.monotonic()
    with log.open("wb") as out:
        code = subprocess.run(["make", target], stdout=out, stderr=subprocess.STDOUT, check=False).returncode
    print(f"{target}: exit {code}, {time.monotonic() - start:.0f} s")
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in lines[-SHOWN:] if code else [line for line in lines if SKIPPED.search(line)][:SHOWN]:
        print(f"  {line}")
    sys.stdout.flush()
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description="Run make targets one after the other and show what each left undone.")
    parser.add_argument("--logs", type=Path, required=True)
    parser.add_argument("targets", nargs="+", metavar="TARGET")
    args = parser.parse_args()
    args.logs.mkdir(parents=True, exist_ok=True)
    try:
        codes = [run(target, args.logs / f"{target.replace('/', '%2F')}.log") for target in args.targets]
    except OSError as error:
        print(f"nothing more ran: {error}", file=sys.stderr)
        return 1
    return int(any(codes))


if __name__ == "__main__":
    sys.exit(main())
