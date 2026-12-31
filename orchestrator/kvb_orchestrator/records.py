from __future__ import annotations

import datetime
import errno
import hashlib
import json
import os
import stat
import tempfile
from collections.abc import Iterator
from pathlib import Path

from .clientload import limits

READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
JSON_LIMIT = 1 << 24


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


def read_bytes(path: Path, limit: int | None) -> bytes:
    """Args:
        path: the file; a link, FIFO or other non-regular file raises OSError
            without blocking.
        limit: the most bytes to accept, more raise OSError; None for any size.

    Returns:
        The file's bytes.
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
    return data


def read_regular(path: Path, limit: int | None) -> str:
    """Returns:
        The text of read_bytes(), UTF-8 decoded.
    """
    return read_bytes(path, limit).decode("utf-8")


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


def rows_in(text: str) -> Iterator[dict]:
    return (row for row in map(parse_line, text.splitlines()) if row is not None)


def read_jsonl(path: Path) -> list[dict]:
    try:
        return list(rows_in(read_regular(path, None)))
    except (OSError, ValueError):
        return []


def newest_of(jobs: list[dict]) -> dict[str, dict]:
    """Returns:
        Per task its newest job.
    """
    return {job["task"]: job for job in sorted(jobs, key=lambda job: job["created_ts"])}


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


def filled(entries: dict[str, list]) -> dict[str, list]:
    """Returns:
        The entries that hold something, so what has none names none.
    """
    return {key: rows for key, rows in entries.items() if rows}


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
