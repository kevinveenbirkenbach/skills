#!/usr/bin/env python3
"""Stand-in for cloud_rules.py: notes each word, waits for <word>.hold, exits as <word>.exits says."""

import json
import sys
import time
from pathlib import Path

folder = Path(__file__).resolve().parent
word = sys.argv[1]
if word == "check":
    print((folder / "state.json").read_text(encoding="utf-8"))
    raise SystemExit(0)
with (folder / "words.log").open("a", encoding="utf-8") as log:
    log.write(f"{word}\n")
until = time.monotonic() + 30
while (folder / f"{word}.hold").exists() and time.monotonic() < until:
    time.sleep(0.02)
exits = folder / f"{word}.exits"
codes = json.loads(exits.read_text(encoding="utf-8")) if exits.exists() else [0]
exits.write_text(json.dumps(codes[1:] if len(codes) > 1 else [0]), encoding="utf-8")
if codes[0]:
    print("o/broken: GitHub did not answer")
    raise SystemExit(codes[0])
state = {"v": 1, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "stop": "on" if word == "stop" else "off", "repositories": [{"name": "o/r", "main": "locked", "stop": "on" if word == "stop" else "off", "note": ""}]}
(folder / "state.json").write_text(json.dumps(state), encoding="utf-8")
