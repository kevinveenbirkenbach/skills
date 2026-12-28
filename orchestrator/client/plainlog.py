from __future__ import annotations

import os
import re
import stat
from pathlib import Path

LOG_DIR = "logs"
LOG_SUFFIX = ".log"
LOG_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def open_log(council: Path, job: str) -> int:
    """Args:
        council: the council directory.
        job: a LOG_NAME.

    Returns:
        A read descriptor of <council>/LOG_DIR/<job>LOG_SUFFIX, opened
        without following a link on the way; OSError for a missing, linked
        or other than regular file, and for one with a second hard link,
        which may name a file outside the logs.
    """
    top = os.open(council, DIRECTORY)
    try:
        logs = os.open(LOG_DIR, DIRECTORY, dir_fd=top)
    finally:
        os.close(top)
    try:
        fd = os.open(f"{job}{LOG_SUFFIX}", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=logs)
    finally:
        os.close(logs)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        os.close(fd)
        raise OSError("not a regular file of one link")
    return fd
