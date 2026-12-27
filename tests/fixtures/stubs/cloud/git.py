#!/usr/bin/env python3
"""
Stands in for git clone: the new folder holds one file, origin, with the
address and branch it came from; a branch named gone is not there.
"""

import json
import os
import sys
from pathlib import Path

argv = sys.argv[1:]
branch, address, folder = argv[argv.index("--branch") + 1], argv[-2], Path(argv[-1])
with Path(os.environ["FAKE_CLOUD_CALLS"]).open("a", encoding="utf-8") as kept:
    kept.write(json.dumps({"program": "git", "argv": argv}) + "\n")
if branch == "gone":
    sys.exit("fatal: Remote branch gone not found in upstream origin")
folder.mkdir()
(folder / "origin").write_text(f"{address} {branch}", encoding="utf-8")
