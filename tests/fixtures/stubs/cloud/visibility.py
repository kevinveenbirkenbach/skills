#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

SAID = {"o/closed": "private", "o/house": "internal", "o/r": "public", "o/other": "public"}
CLOSED_SINCE = Path(os.environ["HOME"]) / "closed-since"

if sys.argv[1:2] != ["api"] or sys.argv[3:] != ["--jq", ".visibility"]:
    sys.exit(f"visibility stub: unexpected call {sys.argv[1:]}; add this call to the stub")
name = sys.argv[2].removeprefix("repos/")
if name == "o/silent":
    sys.exit("HTTP 404: Not Found; check the name of the repository")
with open(Path(os.environ["HOME"]) / "asked.jsonl", "a", encoding="utf-8") as kept:
    kept.write(json.dumps(name) + "\n")
print("private" if CLOSED_SINCE.exists() else SAID[name])
