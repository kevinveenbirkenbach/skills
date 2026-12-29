#!/usr/bin/env python3
"""Runs the script <this file>.json names, with its stat, user and pause."""

import importlib.util
import json
import sys
from pathlib import Path

given = json.loads(Path(f"{__file__}.json").read_text(encoding="utf-8"))
spec = importlib.util.spec_from_file_location("kvb_cpureserve", given["script"])
reserve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reserve)
reserve.STAT, reserve.USER, reserve.PAUSE = Path(given["stat"]), Path(given["user"]), given["pause"]
sys.exit(reserve.main(sys.argv[1:]))
