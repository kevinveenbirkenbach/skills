from __future__ import annotations

import os
import stat
from pathlib import Path

from .errors import ToolError

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


def parts_below(folder: Path, name: str) -> tuple[str, ...]:
    """Args:
        folder: the one folder agents share files with the hub in.
        name: the absolute path an agent gave.

    Returns:
        The way from folder to the file with every link resolved; () for a
        path outside, one that turns in a circle, one no file can have and
        folder itself.
    """
    path = Path(name)
    if ".." in path.parts or not path.is_relative_to(folder):
        return ()
    try:
        resolved, top = path.resolve(), folder.resolve()
    except (OSError, RuntimeError, ValueError):
        return ()
    return resolved.relative_to(top).parts if resolved.is_relative_to(top) else ()


def opened_below(folder: Path, parts: tuple[str, ...]) -> int:
    """Args:
        folder: as parts_below() takes it.
        parts: what it returned.

    Returns:
        A read descriptor of the file, folder and each one on the way opened
        from the one before without following a link, so a link in the place
        of folder or one put there after parts_below() looked raises OSError.
    """
    held = os.open(folder, DIRECTORY)
    try:
        for part in parts[:-1]:
            deeper = os.open(part, DIRECTORY, dir_fd=held)
            os.close(held)
            held = deeper
        return os.open(parts[-1], FILE, dir_fd=held)
    finally:
        os.close(held)


def shared_bytes(folder: Path, name: str, noun: str, limit: int) -> bytes:
    """Args:
        folder: as parts_below() takes it.
        name: as parts_below() takes it.
        noun: what a refusal calls the file.
        limit: the most bytes it may have.

    Returns:
        The content of the regular file name names inside folder. A file with
        a second hard link is refused, as that one may lie outside.
    """
    parts = parts_below(folder, name)
    if not parts:
        raise ToolError(f"{noun} {name} must be a file under {folder}")
    try:
        descriptor = opened_below(folder, parts)
    except OSError as error:
        raise ToolError(f"{noun} {name}: {error.strerror}") from error
    try:
        found = os.fstat(descriptor)
        if not stat.S_ISREG(found.st_mode):
            raise ToolError(f"{noun} {name} is not a regular file")
        if found.st_nlink != 1:
            raise ToolError(f"{noun} {name} has a second hard link: send a copy")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            data = handle.read(limit + 1)
    finally:
        os.close(descriptor)
    if len(data) > limit:
        raise ToolError(f"{noun} {name} has {max(found.st_size, len(data))} bytes, the limit is {limit}")
    return data
