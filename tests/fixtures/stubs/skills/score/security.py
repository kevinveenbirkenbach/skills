#!/usr/bin/env python3
"""Args:
    --kept: exits 5, as a memory that lacks a file.
    FAKE_LOG: environment, the file the arguments go to.
    FAKE_SECURITY: environment, what a scan prints.
"""

import os
import sys
from pathlib import Path

with Path(os.environ["FAKE_LOG"]).open("a", encoding="utf-8") as log:
    log.write(f"SECURITY {' '.join(sys.argv[1:])}\n")
if "--kept" in sys.argv:
    sys.exit(5)
sys.stdout.write(os.environ["FAKE_SECURITY"])
