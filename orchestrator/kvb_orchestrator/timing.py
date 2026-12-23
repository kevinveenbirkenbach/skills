from __future__ import annotations

import contextvars
import time
from collections.abc import Iterator
from contextlib import contextmanager

HEADER = "Server-Timing"
TOTAL = "total"
MILLISECONDS = 1000


class Phases:
    """Args:
        started: the monotonic moment the request began.
        spans: seconds spent per named phase; one name added twice sums.
    """

    def __init__(self) -> None:
        self.started = time.monotonic()
        self.spans: dict[str, float] = {}

    def add(self, name: str, seconds: float) -> None:
        self.spans[name] = self.spans[name] + seconds if name in self.spans else seconds

    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def rows(self) -> dict[str, float]:
        """Returns:
            The milliseconds per phase, rounded to a tenth.
        """
        return {name: round(seconds * MILLISECONDS, 1) for name, seconds in self.spans.items()}

    def header(self) -> str:
        """Returns:
            The Server-Timing value: the total first, then one entry per
            phase, each as name;dur=milliseconds.
        """
        rows = {TOTAL: round(self.elapsed() * MILLISECONDS, 1), **self.rows()}
        return ", ".join(f"{name};dur={millis}" for name, millis in rows.items())


CURRENT: contextvars.ContextVar[Phases | None] = contextvars.ContextVar("kvb_phases", default=None)


def begin() -> Phases:
    """Returns:
        A fresh Phases that every phase() of this thread adds to from now.
    """
    found = Phases()
    CURRENT.set(found)
    return found


@contextmanager
def phase(name: str) -> Iterator[None]:
    """Args:
        name: a token without spaces, commas or semicolons; the time the
            block takes is added under it to the request being served, and
            nowhere when none is.
    """
    started = time.monotonic()
    try:
        yield
    finally:
        found = CURRENT.get()
        if found is not None:
            found.add(name, time.monotonic() - started)
