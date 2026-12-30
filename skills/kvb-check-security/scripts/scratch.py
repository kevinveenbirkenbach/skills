"""
Returns:
    claimed(): a new temporary folder of one scan, locked while its process
        lives.
    clear_ended(), which removes the folders of this user whose scan was
        killed; a folder of an older version, which holds no lock, and one of
        somebody else have other names and stay.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import re
import shutil
import tempfile
from pathlib import Path

PREFIX = "kvb-security-scan-"
MADE = re.compile(rf"{PREFIX}[a-z0-9_]{{8}}")


def claim(folder: Path, how: int) -> int:
    """Args:
        folder: the scratch folder of a scan.
        how: 0 to wait for its lock, fcntl.LOCK_NB to raise while a scan holds it.

    Returns:
        The descriptor that holds the lock until it is closed or its process
        ends, whatever ends it.

    Raises:
        OSError when a scan holds the lock; FileNotFoundError when the folder
        went meanwhile or belongs to another user.
    """
    end = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(end, fcntl.LOCK_EX | how)
        mine = os.fstat(end)
        if mine.st_uid != os.getuid() or not os.path.samestat(mine, folder.lstat()):
            raise FileNotFoundError(folder)
    except OSError:
        os.close(end)
        raise
    return end


def clear_ended() -> None:
    for folder in Path(tempfile.gettempdir()).glob(f"{PREFIX}*"):
        if not MADE.fullmatch(folder.name):
            continue
        with contextlib.suppress(OSError):
            end = claim(folder, fcntl.LOCK_NB)
            shutil.rmtree(folder, ignore_errors=True)
            os.close(end)


def claimed() -> tuple[tempfile.TemporaryDirectory, int]:
    """Returns:
        The folder and the descriptor that holds its lock.
    """
    while True:
        folder = tempfile.TemporaryDirectory(prefix=PREFIX)
        try:
            return folder, claim(Path(folder.name), 0)
        except FileNotFoundError:
            folder.cleanup()
