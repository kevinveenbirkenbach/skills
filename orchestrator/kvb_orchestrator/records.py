from __future__ import annotations

import datetime
import errno
import hashlib
import json
import os
import stat
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from .clientload import limits

READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
JSON_LIMIT = 1 << 24
HELD_FILES = 8


def stamp() -> str:
    return datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")


def proof_expired(record: dict, now: float) -> bool:
    proof = record.get("proof")
    payload = proof.get("payload") if isinstance(proof, dict) else None
    expires = payload.get("expires") if isinstance(payload, dict) else None
    return isinstance(expires, int) and not isinstance(expires, bool) and expires <= now


def linked_status(record: dict | None, now: float) -> str:
    """Returns:
        A review's status as a commit row sees it: unknown for no record,
        expired for an approved one whose passkey proof has expired.
    """
    if record is None:
        return "unknown"
    return "expired" if record["status"] == "approved" and proof_expired(record, now) else record["status"]


def write_atomic(path: Path, data: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}-", delete=False) as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(handle.name, path)


def read_regular(path: Path, limit: int | None) -> str:
    """Args:
        path: the file; a link, FIFO or other non-regular file raises OSError
            without blocking.
        limit: the most bytes to accept, more raise OSError; None for any size.

    Returns:
        The file's text, UTF-8 decoded.
    """
    fd = os.open(path, READ_FLAGS)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(path))
        with open(fd, "rb", closefd=False) as handle:
            data = handle.read() if limit is None else handle.read(limit + 1)
    finally:
        os.close(fd)
    if limit is not None and len(data) > limit:
        raise OSError(errno.EFBIG, f"larger than {limit} bytes", str(path))
    return data.decode("utf-8")


def read_json(path: Path) -> object:
    try:
        return json.loads(read_regular(path, JSON_LIMIT))
    except (OSError, ValueError, RecursionError):
        return None


def parse_line(line: str) -> dict | None:
    try:
        row = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return row if isinstance(row, dict) else None


def read_jsonl(path: Path) -> list[dict]:
    try:
        lines = read_regular(path, None).splitlines()
    except (OSError, ValueError):
        return []
    return [row for row in map(parse_line, lines) if row is not None]


class Rows(list):
    """Records shared between callers and read only, with what was computed from them alone."""

    def __init__(self, rows: list[dict]) -> None:
        super().__init__(rows)
        self.known: dict[str, tuple[tuple[object, ...], object]] = {}


def derived[Found](rows: list[dict], name: str, compute: Callable[[list[dict]], Found], *read: object) -> Found:
    """Args:
        rows: Rows keep the last result of each name as long as they live;
            any other list computes it anew.
        name: names compute, one name per function.
        compute: a function of rows and read alone; its result is shared and
            read only like the rows.
        read: the other objects compute reads, none ever changed in place:
            the kept result counts only while each is the very same object.
    """
    if not isinstance(rows, Rows):
        return compute(rows)
    held = rows.known.get(name)
    if held is None or len(held[0]) != len(read) or any(old is not new for old, new in zip(held[0], read, strict=True)):
        held = rows.known[name] = (read, compute(rows))
    return held[1]


class Held[Found]:
    """What was read from each of the last HELD_FILES files, read again once a file changed."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.found: dict[Path, tuple[tuple[int, ...], Found]] = {}

    def read(self, path: Path, info: os.stat_result, read: Callable[[], Found]) -> Found:
        """Args:
            path: the file.
            info: its stat, taken before read, so a file that changes while
                read runs is read again by the next call.
            read: reads and parses it; what it raises is raised and nothing
                is kept, so the next call tries again.

        Returns:
            What read returned for the device, inode, size, mtime and ctime
            of info, shared between callers and read only.
        """
        stamped = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        with self.lock:
            held = self.found.get(path)
        if held is not None and held[0] == stamped:
            return held[1]
        value = read()
        with self.lock:
            self.found.pop(path, None)
            self.found[path] = (stamped, value)
            while len(self.found) > HELD_FILES:
                self.found.pop(next(iter(self.found)))
        return value


held_rows: Held[Rows] = Held()


def read_rows(path: Path) -> Rows:
    """Returns:
        The rows of read_jsonl(path), parsed once per change of the file.
    """
    def parsed() -> Rows:
        return Rows([row for row in map(parse_line, read_regular(path, None).splitlines()) if row is not None])

    try:
        return held_rows.read(path, os.lstat(path), parsed)
    except (OSError, ValueError):
        return Rows([])


def epoch(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value < limits.EPOCH_LIMIT:
        return None
    return float(value)


def iso_epoch(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.UTC)
    return parsed.timestamp()


def shown(value: object) -> str:
    if value is None or value == "":
        return "-"
    return str(value)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
