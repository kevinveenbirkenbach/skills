from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

QUIET = "medusa.quiet"


def main(args: list[str]) -> None:
    if args[0] == "scan" and shutil.which("trivy"):
        subprocess.run(["trivy", "fs", args[1]], capture_output=True, check=False)
    os.execv(sys.executable, [sys.executable, "-E", str(Path(__file__).with_name(QUIET)), *args])


if __name__ == "__main__":
    main(sys.argv[1:])
