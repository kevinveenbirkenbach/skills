#!/usr/bin/env python3
"""Args:
    argv[1]: the file to wait for.
    argv[2]: the seconds to wait at most.

Returns:
    Exit 0 once the file exists, 9 when the time ran out first.
"""

import sys
import time
from pathlib import Path

deadline = time.monotonic() + float(sys.argv[2])
while not Path(sys.argv[1]).exists():
    if time.monotonic() > deadline:
        sys.exit(9)
    time.sleep(0.05)
