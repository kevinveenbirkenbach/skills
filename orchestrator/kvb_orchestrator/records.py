from __future__ import annotations

import datetime
import errno
import hashlib
import json
import os
import stat
import tempfile
import threading
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Generic, NoReturn, TypeVar
from weakref import WeakValueDictionary

from .clientload import limits

READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
JSON_LIMIT = 1 << 24
HELD_FILES = 8
Found = TypeVar("Found")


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


def parse_lines(text: str) -> list[dict]:
    return list(rows_in(text))


def read_jsonl(path: Path) -> list[dict]:
    try:
        return parse_lines(read_regular(path, None))
    except (OSError, ValueError):
        return []


def refused(_kept: object, *_args: object, **_named: object) -> NoReturn:
    raise TypeError("a kept row is read only: change a copy of it")


class FixedDict(dict):
    """A dict of fixed() values no caller can change; dict(), copy and deepcopy give one that can."""

    __slots__ = ()
    __setitem__ = __delitem__ = __ior__ = clear = pop = popitem = setdefault = update = refused

    def __reduce_ex__(self, _protocol: object) -> tuple[type, tuple[dict]]:
        return dict, (dict(self),)


class FixedList(list):
    """A list of fixed() values no caller can change; list(), copy and deepcopy give one that can."""

    __slots__ = ()
    __setitem__ = __delitem__ = __iadd__ = __imul__ = append = clear = extend = insert = pop = remove = reverse = sort = refused

    def __reduce_ex__(self, _protocol: object) -> tuple[type, tuple[list]]:
        return list, (list(self),)


SETTLED = (str, int, float, type(None), FixedDict, FixedList)


def fixed(value: object) -> object:
    """Returns:
        An equal value no caller can change, down to its last dict, list and
        set; value itself when it is that already.
    """
    if isinstance(value, SETTLED):
        return value
    whole = [value]
    open_levels: list[dict | list] = [whole]
    # Trap: no recursion here, JSON may nest deeper than Python calls may.
    while open_levels:
        level = open_levels.pop()
        put = dict.__setitem__ if isinstance(level, dict) else list.__setitem__
        for key, item in level.items() if isinstance(level, dict) else enumerate(level):
            if isinstance(item, SETTLED):
                continue
            if isinstance(item, dict | list):
                locked = FixedDict(item) if isinstance(item, dict) else FixedList(item)
                open_levels.append(locked)
            elif isinstance(item, tuple):
                locked = tuple(map(fixed, item))
            else:
                locked = frozenset(item) if isinstance(item, set) else item
            put(level, key, locked)
    return whole[0]


class Rows(FixedList):
    """fixed() records shared between callers, with what was computed from them alone."""

    def __init__(self, rows: Iterable[dict]) -> None:
        super().__init__(map(fixed, rows))
        self.known: dict[Callable[..., object], tuple[tuple[object, ...], object]] = {}


def derived(rows: list[dict], compute: Callable[..., Found], *read: object) -> Found:  # noqa: UP047 - host clients run Python 3.11
    """Args:
        rows: Rows keep the last result of each compute as long as they live;
            any other list computes it anew.
        compute: a function of its arguments alone, defined once in a module,
            as it is the key of its result.
        read: what compute takes after rows, none ever changed in place: the
            kept result counts only while each is the very same object.

    Returns:
        compute(rows, *read); from Rows it is shared between callers and
        fixed().
    """
    if not isinstance(rows, Rows):
        return compute(rows, *read)
    held = rows.known.get(compute)
    if held is None or len(held[0]) != len(read) or any(old is not new for old, new in zip(held[0], read, strict=True)):
        held = rows.known[compute] = (read, fixed(compute(rows, *read)))
    return held[1]


class Held(Generic[Found]):  # noqa: UP046 - host clients run Python 3.11
    """What was parsed from the last HELD_FILES files, each kept only while its file holds the very same bytes."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.found: dict[Path, tuple[bytes, Found]] = {}
        self.turns: WeakValueDictionary[Path, threading.Lock] = WeakValueDictionary()

    def held(self, path: Path, data: bytes) -> tuple[bytes, Found] | None:
        with self.lock:
            held = self.found.get(path)
        return held if held is not None and held[0] == data else None

    def parsed(self, path: Path, data: bytes, parse: Callable[[bytes], Found]) -> Found:
        """Args:
            path: the file.
            data: its bytes, read by this call: no stat tells every change,
                one through a shared memory mapping leaves all its times.
            parse: a function of data alone; what it raises is raised and
                nothing is kept.

        Returns:
            parse(data), shared between callers. Threads that miss the same
            path take turns, so the second finds what the first parsed.
        """
        held = self.held(path, data)
        if held is None:
            with self.lock:
                turn = self.turns.setdefault(path, threading.Lock())
            with turn:
                held = self.held(path, data) or self.renewed(path, data, parse)
        return held[1]

    def renewed(self, path: Path, data: bytes, parse: Callable[[bytes], Found]) -> tuple[bytes, Found]:
        # Trap: dropped only after the parse, the old rows would live on beside the new ones it makes.
        self.drop(path)
        held = (data, parse(data))
        with self.lock:
            self.found[path] = held
            while len(self.found) > HELD_FILES:
                self.found.pop(next(iter(self.found)))
        return held

    def drop(self, path: Path) -> None:
        with self.lock:
            self.found.pop(path, None)


held_rows: Held[Rows] = Held()


def read_rows(path: Path) -> Rows:
    """Returns:
        The rows of read_jsonl(path), parsed once per change of its bytes and
        shared between callers.
    """
    try:
        return held_rows.parsed(path, read_bytes(path, None), lambda data: Rows(rows_in(data.decode("utf-8"))))
    except (OSError, ValueError):
        held_rows.drop(path)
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
