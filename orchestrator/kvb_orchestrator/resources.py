from __future__ import annotations

import os
import stat
import threading
from dataclasses import dataclass, field
from pathlib import Path

from .appended import Appended
from .records import READ_FLAGS, epoch, parse_line
from .thermalrange import summary

RESOURCES = "resources"
SAMPLES = "samples.jsonl"
TOKENS = "tokens.jsonl"
HOUR = 3600
FILE_LIMIT = 64 << 20


@dataclass
class LineIndex:
    """Args:
        lines: (start, stop, k, t, width) of every row with a t among the
            whole lines taken: the k-th line of the newline-ended bytes from
            start to stop, its t and its own width or 0.
        valid: whether those whole lines decode as UTF-8.
        partial: the same of the bytes after the last newline.
        partial_valid: whether those decode.
    """
    lock: threading.Lock = field(default_factory=threading.Lock)
    appended: Appended = field(default_factory=Appended)
    lines: list[tuple[int, int, int, float, float]] = field(default_factory=list)
    valid: bool = True
    partial: list[tuple[int, int, int, float, float]] = field(default_factory=list)
    partial_valid: bool = True


INDEXES: dict[str, LineIndex] = {}
INDEXES_LOCK = threading.Lock()


def indexed(data: bytes, base: int) -> tuple[list[tuple[int, int, int, float, float]], bool]:
    """Args:
        data: whole lines, the last one maybe without its newline.
        base: the file offset of data.

    Returns:
        (entries, valid): LineIndex entries of data, whether it decodes.
    """
    entries = []
    start = 0
    while start < len(data):
        stop = data.find(b"\n", start) + 1 or len(data)
        try:
            lines = data[start:stop].decode("utf-8").splitlines()
        except UnicodeDecodeError:
            return [], False
        for k, row in enumerate(map(parse_line, lines)):
            t = None if row is None else epoch(row.get("t"))
            if t is not None:
                entries.append((base + start, base + stop, k, t, epoch(row.get("width")) or 0))
        start = stop
    return entries, True


def refreshed(index: LineIndex, data: bytes) -> None:
    reset, lines, partial = index.appended.take(data)
    base = index.appended.offset - len(lines)
    if reset or lines:
        found, valid = indexed(lines, base)
        index.lines = found if reset else index.lines + found
        index.valid = valid and (reset or index.valid)
    index.partial, index.partial_valid = indexed(partial, index.appended.offset)


def rows_between(path: Path, begin: float, end: float, width: float) -> list[dict]:
    """Args:
        path: a JSON lines file of rows with t in epoch seconds.
        begin: the earliest time a row may reach to.
        end: the latest t a row may have.
        width: the seconds a row reaches past its t unless it names its own
            width.

    Returns:
        The rows from begin to end in file order. Each file keeps an index
        of the t and width of its lines, so a read parses only the lines
        appended since, while the file still starts with those indexed
        before, and the lines it returns.
    """
    with INDEXES_LOCK:
        index = INDEXES.setdefault(str(path), LineIndex())
    with index.lock:
        try:
            fd = os.open(path, READ_FLAGS)
        except OSError:
            return []
        try:
            return indexed_rows(index, fd, (begin, end, width))
        except (OSError, ValueError, IndexError):
            return []
        finally:
            os.close(fd)


def indexed_rows(index: LineIndex, fd: int, span: tuple[float, float, float]) -> list[dict]:
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        return []
    with open(fd, "rb", closefd=False) as handle:
        data = handle.read(FILE_LIMIT + 1)
    if len(data) > FILE_LIMIT:
        return []
    refreshed(index, data)
    if not (index.valid and index.partial_valid):
        return []
    begin, end, width = span
    return [parse_line(data[start:stop].decode("utf-8").splitlines()[k]) for start, stop, k, t, own in (*index.lines, *index.partial)
            if t <= end and (begin <= t + width or begin <= t + own)]


def sampled(folder: Path, span: tuple[float, float]) -> dict:
    """Args:
        folder: the host sampler's directory, mounted read-only.
        span: (begin, end) of the page's time window in epoch seconds.

    Returns:
        {"since", "until", "samples", "tokens", "thermal"}: the rows of
        samples.jsonl within the span, those of tokens.jsonl whose hour
        overlaps it, as the host unit wrote them, and the thermal range table
        of the samples; the hub reads nothing of the host itself.
    """
    begin, end = span
    samples = rows_between(folder / SAMPLES, begin, end, 0)
    return {"since": begin, "until": end, "samples": samples, "tokens": rows_between(folder / TOKENS, begin, end, HOUR), "thermal": summary(samples)}
