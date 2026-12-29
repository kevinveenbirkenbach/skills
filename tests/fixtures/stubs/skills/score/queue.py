#!/usr/bin/env python3
"""Args:
    hold ... -- COMMAND: those of queue.py; COMMAND runs at once as a granted job.
    FAKE_LOG: environment, the file the words before -- go to.
"""

import os
import subprocess
import sys
from pathlib import Path

words = sys.argv[1:]
split = words.index("--")
with Path(os.environ["FAKE_LOG"]).open("a", encoding="utf-8") as log:
    log.write(f"QUEUE {' '.join(words[:split])}\n")
sys.exit(subprocess.run(words[split + 1:], env={**os.environ, "KVB_QUEUE_JOB": "t1"}, check=False).returncode)
