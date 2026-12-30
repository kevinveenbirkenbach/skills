#!/usr/bin/env python3
import os
import time
from pathlib import Path

Path(__file__).parents[4].joinpath("bin", "pid.txt").write_text(str(os.getpid()), encoding="utf-8")
time.sleep(30)
