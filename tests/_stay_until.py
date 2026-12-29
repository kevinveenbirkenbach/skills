"""Args:
    FILE: the program ends once it exists or its folder is gone.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

if __name__ == "__main__":
    file = Path(sys.argv[1])
    while file.parent.is_dir() and not file.exists():
        time.sleep(0.05)
