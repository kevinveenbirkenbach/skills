"""
Args:
    PATH: runs until that file is there, at most five minutes.
"""

import sys
import time
from pathlib import Path

end = time.monotonic() + 300
while not Path(sys.argv[1]).exists():
    if time.monotonic() > end:
        sys.exit(1)
    time.sleep(0.05)
