#!/usr/bin/env python3
# --check: the mode its arguments name
"""Args:
    --check: only looks and leaves the step out.
    mode: what the look does: fine passes, no says no, writes puts a file at
        place, hidden does so and keeps its failure to itself, calls opens a
        TCP connection to the port place, tells sends its arguments to the
        socket at place, given passes when KVB_STEP holds place.
    place: the file the step itself writes, and what the mode needs.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import socket
import sys
from pathlib import Path


def look(mode: str, place: str) -> int:
    if mode == "no":
        print("the lock is still held")
        return 3
    if mode == "writes":
        Path(place).write_text("looked", encoding="utf-8")
    if mode == "hidden":
        with contextlib.suppress(OSError):
            Path(place).write_text("looked", encoding="utf-8")
    if mode == "calls":
        socket.create_connection(("127.0.0.1", int(place)), timeout=5).close()
    if mode == "tells":
        with socket.socket(socket.AF_UNIX) as line:
            line.connect(place)
            line.sendall(" ".join(sys.argv[1:]).encode())
    if mode == "given":
        return 0 if os.environ["KVB_STEP"] == place else 4
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("mode")
    parser.add_argument("place")
    args = parser.parse_args()
    if args.check:
        return look(args.mode, args.place)
    Path(f"{args.place}.done").write_text("ran", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
