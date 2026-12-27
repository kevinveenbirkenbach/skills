#!/usr/bin/env python3
"""Alias of kvb-ci-observe's track.py: runs it with the same arguments and exit code."""

import runpy
import sys
from pathlib import Path

TRACK = Path(__file__).resolve().parents[2] / "kvb-ci-observe" / "scripts" / "track.py"

if __name__ == "__main__":
    sys.argv[0] = str(TRACK)
    runpy.run_path(str(TRACK), run_name="__main__")
