#!/usr/bin/env python3
"""Args:
    --out, --council, --cloudstat: as github.py takes them.

Returns:
    Exit 0 after the parts of cloudparts.QUICK: what lies in the store, its
    shelf, the answers and the calls. kvb-orchestrator-packages.timer runs it
    every two minutes, so a finished package calls its line within three
    (requirement 464). It asks GitHub nothing, and it leaves the turn to
    github.py while that one runs the same parts.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cloudparts
import github


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("out", "council", "cloudstat"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.is_dir():
        cloudparts.quick((args.out, args.council, args.cloudstat), github.read_json, github.replace)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
