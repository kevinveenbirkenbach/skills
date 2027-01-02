"""A command of 50 MB that grows past its highest size once per reading _queue_harness.py asks for.

Args:
    argv[1]: the file that ends the command, which ends after five minutes without it.
"""

import os
import sys
import time
from pathlib import Path

START = 50 << 20
STEP = 64 << 10
PAGE = os.sysconf("SC_PAGE_SIZE")


def resident():
    return int(Path("/proc/self/statm").read_text(encoding="ascii").split()[1]) * PAGE


def length(path):
    return path.stat().st_size if path.exists() else 0


held = [b"\1" * START]
high = resident()
asked, grown = Path("asked"), Path("grown")
end = time.monotonic() + 300
while not Path(sys.argv[1]).exists() and time.monotonic() < end:
    if length(grown) < length(asked):
        while resident() <= high:
            held.append(b"\1" * STEP)
        high = resident()
        with grown.open("ab") as handle:
            handle.write(b".")
    time.sleep(0.01)
