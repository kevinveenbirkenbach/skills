#!/usr/bin/env python3
"""Keeps the CPUQuota of a unit in <this file>.quotas; exits 2 for any other call."""

import sys
from pathlib import Path

kept = Path(f"{sys.argv[0]}.quotas")
if sys.argv[1:4] != ["--user", "set-property", "--runtime"] or len(sys.argv) != 6 or not sys.argv[5].startswith("CPUQuota="):
    sys.exit(2)
unit, percent = kept / sys.argv[4], sys.argv[5].removeprefix("CPUQuota=")
kept.mkdir(exist_ok=True)
if percent:
    unit.write_text(percent, encoding="utf-8")
else:
    unit.unlink(missing_ok=True)
