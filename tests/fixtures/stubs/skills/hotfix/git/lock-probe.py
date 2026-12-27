#!/usr/bin/env python3
"""Args:
    argv[1:]: a git call, run by the real git once a fetch or merge noted whether each lock is free.

Environment:
    STUB_REAL_GIT: path of the real git.
    STUB_LOCKS: os.pathsep-separated pairs `lock=log`; per fetch or merge call one line `free|held <arguments>` is appended to log.
"""

import fcntl
import os
import sys

words = sys.argv[1:]
if "fetch" in words or "merge" in words:
    for pair in os.environ["STUB_LOCKS"].split(os.pathsep):
        lock, log = pair.split("=", 1)
        with open(lock, "a", encoding="utf-8") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                state = "held"
            else:
                state = "free"
        with open(log, "a", encoding="utf-8") as out:
            out.write(f"{state} {' '.join(words)}\n")
real = os.environ["STUB_REAL_GIT"]
os.execv(real, [real, *words])
