"""Exception: liveness is the age of the pid file's mtime, never its pid:
every sandboxed command runs in its own PID namespace, where the host pid of
a live listener names no process.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

FOLDER = "radio-listen"
POLL_SECONDS = 15
STALE_SECONDS = 4 * POLL_SECONDS
DEAF_SECONDS = 180


def beat_age(pidfile: Path, now: float) -> float | None:
    """Args:
        pidfile: a listener's pid file; a link or any other non-regular
            file counts as missing.
        now: the time to judge its age at.

    Returns:
        The seconds since its last heartbeat; None while it is missing.
    """
    try:
        info = os.lstat(pidfile)
    except OSError:
        return None
    return now - info.st_mtime if stat.S_ISREG(info.st_mode) else None


def fresh(pidfile: Path, now: float) -> bool:
    """Returns:
        Whether its last heartbeat is younger than STALE_SECONDS.
    """
    age = beat_age(pidfile, now)
    return age is not None and age < STALE_SECONDS


def deaf(pidfile: Path, now: float) -> bool:
    """Returns:
        Whether no heartbeat came for DEAF_SECONDS or none ever: the dock's
        `radio deaf` rule (requirement 281).
    """
    age = beat_age(pidfile, now)
    return age is None or age > DEAF_SECONDS
