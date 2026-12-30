from __future__ import annotations

import unittest

try:
    import fcntl
    from os import sched_getaffinity, sched_setaffinity
except ImportError as missing:
    raise unittest.SkipTest(f"the queue runs on Linux only: {missing}") from missing

__all__ = ("fcntl", "sched_getaffinity", "sched_setaffinity")
