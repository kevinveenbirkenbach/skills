from __future__ import annotations

import contextlib
import errno
import fcntl
import os
import stat
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
DIRECTORY_MODE = 0o700
READ_LIMIT = 1 << 26
LOCK_POLL = 0.05


def parts_below(root: Path, path: Path) -> tuple[str, ...]:
    try:
        parts = path.relative_to(root).parts
    except ValueError:
        parts = ()
    if not parts or ".." in parts:
        raise OSError(errno.EINVAL, f"not a path below {root}", str(path))
    return parts


def directory(root: Path, parts: tuple[str, ...], create: bool) -> int:
    fd = os.open(root, DIRECTORY)
    try:
        for part in parts:
            if create:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(part, DIRECTORY_MODE, dir_fd=fd)
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


def open_below(root: Path, path: Path, flags: int, mode: int) -> int:
    """Open a file below root.

    Args:
      root: the trusted directory; a symlink there is refused too.
      path: the file, below root; with O_CREAT in flags its missing
        directories are made with mode 0o700.
      flags: os.open flags; O_NOFOLLOW, O_NONBLOCK and O_CLOEXEC are added.
      mode: permission bits of a created file.

    Returns:
      The file descriptor of a regular file with a single link; the caller
      closes it. A file opened to be read may have none: another process
      replaced it after the open, and its old content is whole.
    """
    *dirs, name = parts_below(root, path)
    fd = directory(root, tuple(dirs), bool(flags & os.O_CREAT))
    try:
        file = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, mode, dir_fd=fd)
    finally:
        os.close(fd)
    info = os.fstat(file)
    links = (0, 1) if flags & os.O_ACCMODE == os.O_RDONLY else (1,)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink not in links:
        os.close(file)
        raise OSError(errno.EINVAL, "not a regular file with a single link", str(path))
    return file


def read_text(root: Path, path: Path) -> str:
    """Read a regular file below root.

    Args:
      root: the trusted directory.
      path: the file, below root; one over READ_LIMIT bytes raises OSError.

    Returns:
      Its content, UTF-8 decoded, undecodable bytes replaced.
    """
    with open(open_below(root, path, os.O_RDONLY, 0), "rb") as handle:
        data = handle.read(READ_LIMIT + 1)
    if len(data) > READ_LIMIT:
        raise OSError(errno.EFBIG, f"larger than {READ_LIMIT} bytes", str(path))
    return data.decode("utf-8", errors="replace")


def read_tail(root: Path, path: Path, limit: int) -> str:
    """Args:
      root: the trusted directory.
      path: the file, below root.
      limit: bytes to read at most; a longer file yields its last limit
        bytes after the first line break in them, so only whole lines.

    Returns:
      That text, UTF-8 decoded, undecodable bytes replaced.
    """
    with open(open_below(root, path, os.O_RDONLY, 0), "rb") as handle:
        size = os.fstat(handle.fileno()).st_size
        if size <= limit:
            return handle.read(limit).decode("utf-8", errors="replace")
        handle.seek(size - limit)
        data = handle.read(limit)
    return data[data.find(b"\n") + 1:].decode("utf-8", errors="replace")


@contextlib.contextmanager
def locked(root: Path, path: Path, mode: int, wait: float | None) -> Iterator[TextIO]:
    """Hold an exclusive flock on a lock file below root, created without truncation.

    Args:
      root: the trusted directory.
      path: the lock file, below root.
      mode: permission bits of a created lock file.
      wait: seconds to wait for the lock before TimeoutError, or None to wait
        as long as another holder keeps it.

    Yields:
      The open lock file.
    """
    with open(open_below(root, path, os.O_WRONLY | os.O_CREAT, mode), "w", encoding="utf-8") as handle:
        if wait is None:
            fcntl.flock(handle, fcntl.LOCK_EX)
        else:
            deadline = time.monotonic() + wait
            while not try_lock(handle):
                if time.monotonic() >= deadline:
                    raise TimeoutError(errno.ETIMEDOUT, f"lock held for over {wait} s", str(path))
                time.sleep(LOCK_POLL)
        yield handle


def try_lock(handle: TextIO) -> bool:
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def append(root: Path, path: Path, text: str, mode: int) -> None:
    """Append text to a file below root.

    Args:
      root: the trusted directory.
      path: the file, below root.
      text: what to append, UTF-8 encoded.
      mode: permission bits of a created file.
    """
    with open(open_below(root, path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, mode), "a", encoding="utf-8") as handle:
        handle.write(text)


def replace(root: Path, path: Path, text: str | bytes, mode: int) -> None:
    """Replace a file below root atomically through a fresh temp file beside it.

    Args:
      root: the trusted directory.
      path: the file, below root; a symlink there is replaced, never followed.
      text: the new content, a str UTF-8 encoded, bytes as they are.
      mode: permission bits of the new file.
    """
    swap(root, path, text, mode, True)


def rewrite(root: Path, path: Path, text: str, mode: int) -> None:
    """Replace a file below root like replace, inside directories that still exist.

    Args:
      root: the trusted directory.
      path: the file, below root; a missing directory on the way raises
        FileNotFoundError and nothing is made.
      text: the new content, UTF-8 encoded.
      mode: permission bits of the new file.
    """
    swap(root, path, text, mode, False)


def swap(root: Path, path: Path, text: str | bytes, mode: int, create: bool) -> None:
    *dirs, name = parts_below(root, path)
    fd = directory(root, tuple(dirs), create)
    try:
        temp = f".{os.urandom(16).hex()}.new"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC
        try:
            with open(os.open(temp, flags, mode, dir_fd=fd), "wb") as handle:
                handle.write(text if isinstance(text, bytes) else text.encode("utf-8"))
            os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temp, dir_fd=fd)
            raise
    finally:
        os.close(fd)


def rmdir(root: Path, path: Path) -> None:
    """Remove an empty folder below root; a filled one raises OSError.

    Args:
      root: the trusted directory.
      path: the folder, below root.
    """
    *dirs, name = parts_below(root, path)
    fd = directory(root, tuple(dirs), False)
    try:
        os.rmdir(name, dir_fd=fd)
    finally:
        os.close(fd)


def unlink(root: Path, path: Path) -> None:
    """Remove a name below root; a symlink there is removed, never followed.

    Args:
      root: the trusted directory.
      path: the name, below root.
    """
    *dirs, name = parts_below(root, path)
    fd = directory(root, tuple(dirs), False)
    try:
        os.unlink(name, dir_fd=fd)
    finally:
        os.close(fd)
