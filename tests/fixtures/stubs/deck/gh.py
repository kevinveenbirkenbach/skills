#!/usr/bin/env python3
"""Answers `gh api -i <path>` from the files of DECK_GH, one per path."""

import os
import re
import sys
from pathlib import Path

name = re.sub(r"[^a-z0-9]+", "-", sys.argv[3].lower()).strip("-")
found = Path(os.environ["DECK_GH"]) / name
print("HTTP/2.0 200 OK\n")
print(found.read_text(encoding="utf-8"), end="")
