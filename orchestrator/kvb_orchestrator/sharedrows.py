from __future__ import annotations

import threading
from pathlib import Path

from .appended import Appended
from .council import message_rows
from .frozen import Rows, derived, frozen
from .records import epoch, read_bytes, rows_in

SHARED_KEPT = 8


class SharedFile:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.forget()

    def forget(self) -> None:
        self.data = b""
        self.appended = Appended()
        self.lines: list[dict] = []
        self.rows = Rows(())

    def take(self, data: bytes) -> None:
        reset, lines, partial = self.appended.take(data)
        if reset:
            self.lines, self.rows = [], Rows(())
        self.lines += map(frozen, rows_in(lines.decode("utf-8")))
        self.rows = Rows([*self.lines, *rows_in(partial.decode("utf-8"))])
        self.data = data

    def read(self, path: Path) -> Rows:
        """Args:
            path: the JSONL file, always the same one. It is read each time
                and compared byte by byte, since no stat tells every change,
                one through a shared memory mapping leaves all its times.

        Returns:
            The rows of read_jsonl(path), the very same list until the bytes
            change; a file that only grew has just its new lines parsed. A
            failed read keeps nothing.
        """
        with self.lock:
            try:
                data = read_bytes(path, None)
                if data != self.data:
                    self.take(data)
            except (OSError, ValueError):
                self.forget()
            except BaseException:
                self.forget()
                raise
            return self.rows


shared_files: dict[Path, SharedFile] = {}
shared_lock = threading.Lock()


def read_rows(path: Path) -> Rows:
    """Returns:
        SharedFile.read() of path, shared between callers; the last
        SHARED_KEPT files are kept.
    """
    with shared_lock:
        shared = shared_files[path] = shared_files.pop(path, None) or SharedFile()
        while len(shared_files) > SHARED_KEPT:
            shared_files.pop(next(iter(shared_files)))
    return shared.read(path)


def with_moment(rows: list[dict]) -> list[tuple[float, dict]]:
    return [(ts, row) for row in rows if (ts := epoch(row.get("ts"))) is not None]


def timed(rows: list[dict]) -> list[tuple[float, dict]]:
    """Returns:
        (ts, row) of each row with a valid ts, in row order, kept with rows
        (derived()).
    """
    return derived(rows, with_moment)


def message_window(news: list[dict], begin: float, end: float) -> list[dict]:
    """Returns:
        message_rows() of news, which reads the ts of no other row again.
    """
    return message_rows([row for ts, row in timed(news) if begin <= ts <= end], begin, end)
