"""
Environment:
    KVB_ROW_FILES: read when run as a program: the JSON list of [path, mark]
        runner-row compares right before a queued command starts; exit 1
        names the first path whose mark differs.

Returns:
    mark_of: what lies at a path, as one text that changes when it does.
    changed: the first path that no longer carries its mark, or carries one
        of NEVER, under which a file can change unseen.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
import sys

ROW_FILES = "KVB_ROW_FILES"
ABSENT = "absent"
FOLDER = "folder"
DEVICE = "device"
UNREADABLE = "unreadable"
PIPE = "pipe"
CLOSED = "closed"
NOTHING = (ABSENT, FOLDER, DEVICE)
NEVER = (PIPE, CLOSED)
CONTENT = "sha256 "
IDENTITY = "inode "
WHOLE_LIMIT = 64 << 20
GONE = (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG)
CHANGED = "refused: {} is no longer what the signed card showed"


def identity(info: os.stat_result) -> str:
    """Returns:
        The mark of a file whose content is not read: a digest over its
        inode, size and times, of which no program sets the ctime.
    """
    return IDENTITY + hashlib.sha256(json.dumps([info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]).encode()).hexdigest()


def hidden(path: str) -> str:
    """Returns:
        The mark of a path that cannot be looked at: UNREADABLE below a
        folder of root, CLOSED below any other, whose owner can open it,
        swap the file and close it again.
    """
    folder = os.path.dirname(path)
    while True:
        try:
            return UNREADABLE if os.stat(folder).st_uid == 0 else CLOSED
        except OSError:
            folder = os.path.dirname(folder)


def file_mark(path: str, info: os.stat_result) -> str:
    """Returns:
        CONTENT with the sha256 of the file's bytes, or its identity() when
        it holds more than WHOLE_LIMIT bytes or keeps them closed.
    """
    if info.st_size > WHOLE_LIMIT:
        return identity(info)
    try:
        with open(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as handle:
            return CONTENT + hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError as error:
        return ABSENT if error.errno in GONE else identity(info)


def mark_of(path: str, whole: bool) -> str:
    """Args:
        path: an absolute path; a link counts as what it leads to.
        whole: whether the content may be read.

    Returns:
        ABSENT, FOLDER, DEVICE (a socket too), PIPE or hidden(); for a file
        its file_mark(), or its identity() when whole is false.
    """
    try:
        info = os.stat(path)
    except ValueError:
        return ABSENT
    except OSError as error:
        return ABSENT if error.errno in GONE else hidden(path)
    if stat.S_ISREG(info.st_mode):
        return file_mark(path, info) if whole else identity(info)
    if stat.S_ISFIFO(info.st_mode):
        return PIPE
    return FOLDER if stat.S_ISDIR(info.st_mode) else DEVICE


def is_file(mark: str) -> bool:
    return mark.startswith((CONTENT, IDENTITY))


def changed(marks: list[list[str]]) -> str | None:
    return next((path for path, mark in marks if mark in NEVER or mark_of(path, not mark.startswith(IDENTITY)) != mark), None)


def main() -> int:
    path = changed(json.loads(os.environ[ROW_FILES]))
    if path is None:
        return 0
    print(CHANGED.format(repr(path)), file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
