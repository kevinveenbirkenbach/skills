import os
import subprocess
import sys
from pathlib import Path


def test_outer():
    if "AWAY" in os.environ:
        Path(os.environ["AWAY"]).rename(os.environ["PLUGIN"])
    run = subprocess.run([sys.executable, "-m", "pytest", "-q", "inner.py"], capture_output=True, text=True, check=False)
    assert ("AssertionError: inner" in run.stdout, run.stderr) == (True, "")
