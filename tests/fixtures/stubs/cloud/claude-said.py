#!/usr/bin/env python3
"""Stand in for `claude -p TEXT --cloud SESSION`: write down what a session was told."""

import json
import sys
from pathlib import Path

_, flag, text, cloud, session = sys.argv
assert (flag, cloud) == ("-p", "--cloud"), sys.argv
with (Path.home() / "claude-said.jsonl").open("a", encoding="utf-8") as file:
    file.write(json.dumps({"session": session, "text": text}) + "\n")
