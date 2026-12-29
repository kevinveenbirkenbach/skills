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
from pathlib import Path
from typing import BinaryIO

ROW_FILES = "KVB_ROW_FILES"
ABSENT = "absent"
FOLDER = "folder"
DEVICE = "device"
UNREADABLE = "unreadable"
PIPE = "pipe"
CLOSED = "closed"
NOTHING = (ABSENT, FOLDER, DEVICE)
NEVER = (PIPE, CLOSED)
KEEPERS = (0,)
OTHERS_WRITE = stat.S_IWGRP | stat.S_IWOTH
CONTENT = "sha256 "
IDENTITY = "inode "
WHOLE_LIMIT = 64 << 20
CHUNK = 1 << 20
GONE = (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG)
CHANGED = "refused: {} is no longer what the signed card showed"
STEP = (os.O_PATH if hasattr(os, "O_PATH") else os.O_RDONLY) | os.O_DIRECTORY | os.O_NOFOLLOW


def identity(info: os.stat_result) -> str:
    """Returns:
        The mark of a file whose content is not read: a digest over its
        inode, size and times, of which no program sets the ctime.
    """
    return IDENTITY + hashlib.sha256(json.dumps([info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]).encode()).hexdigest()


def kept(folder: str, sticky: bool) -> bool:
    """Args:
        sticky: whether others may add entries of their own to it, as in
            /tmp, since the entry that matters there belongs to KEEPERS.

    Returns:
        Whether only KEEPERS can put another entry at the folder's place or,
        but for sticky, into it; false for one that cannot be looked at.
    """
    try:
        info = os.lstat(folder)
    except OSError:
        return False
    return info.st_uid in KEEPERS and (info.st_mode & OTHERS_WRITE == 0 or (sticky and info.st_mode & stat.S_ISVTX != 0))


def shut(path: str) -> bool:
    """Returns:
        Whether a folder above the path keeps this program out, only
        KEEPERS write into it and every folder above it is kept(); false
        when no folder does, so something else hides the path, such as a
        link that leads to itself.
    """
    folders = [str(folder) for folder in reversed(Path(path).parents)]
    closed = next((place for place, folder in enumerate(folders) if not os.access(folder, os.X_OK)), None)
    return closed is not None and all(kept(folder, place < closed) for place, folder in enumerate(folders[: closed + 1]))


def hidden(path: str) -> str:
    """Returns:
        The mark of a path that cannot be looked at: UNREADABLE when it
        leads through no link and is shut(), CLOSED for any other, which
        somebody can lead to another file unseen.
    """
    return UNREADABLE if os.path.realpath(path) == path and shut(path) else CLOSED


def content_mark(handle: BinaryIO) -> str:
    """Returns:
        The mark of the file that was opened, whatever its path led to
        before: other() when it is no regular file, its identity() when it
        holds over WHOLE_LIMIT bytes or grows past them while it is read,
        else CONTENT with the sha256 of its bytes.
    """
    info = os.fstat(handle.fileno())
    if not stat.S_ISREG(info.st_mode):
        return other(info)
    digest = hashlib.sha256()
    while handle.tell() <= WHOLE_LIMIT and (chunk := handle.read(CHUNK)):
        digest.update(chunk)
    return identity(info) if handle.tell() > WHOLE_LIMIT else CONTENT + digest.hexdigest()


def other(info: os.stat_result) -> str:
    if stat.S_ISFIFO(info.st_mode):
        return PIPE
    return FOLDER if stat.S_ISDIR(info.st_mode) else DEVICE


def file_mark(path: str, info: os.stat_result) -> str:
    """Returns:
        The content_mark() of the file, or its identity() when it holds
        more than WHOLE_LIMIT bytes or keeps them closed.
    """
    if info.st_size > WHOLE_LIMIT:
        return identity(info)
    try:
        with open(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as handle:
            return content_mark(handle)
    except OSError as error:
        return ABSENT if error.errno in GONE else identity(info)


def opened(path: str) -> int:
    """Args:
        path: an absolute path without . and .. in it.

    Returns:
        The file open for reading, reached folder by folder; OSError once
        one of them or the file itself is a link.
    """
    *folders, name = path.split("/")[1:]
    held = os.open("/", STEP)
    try:
        for folder in folders:
            inner = os.open(folder, STEP, dir_fd=held)
            os.close(held)
            held = inner
        return os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=held)
    finally:
        os.close(held)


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
    return other(info)


def own_socket(path: str) -> bool:
    try:
        info = os.stat(path)
    except (OSError, ValueError):
        return False
    return stat.S_ISSOCK(info.st_mode) and info.st_uid == os.geteuid()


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
