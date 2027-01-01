#!/usr/bin/env python3
"""Args:
    fits <slug> --dir=<folder> --command=<text>: as operator.py fits takes them.

Returns:
    0, once the file list of the folder holds another text, as if someone
    wrote it while the question took its time.
"""

import sys
from pathlib import Path

folder = next(word.partition("=")[2] for word in sys.argv if word.startswith("--dir="))
Path(folder, "list").write_text("b", encoding="utf-8")
