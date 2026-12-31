"""The rows a session read one by one, beside the newest one it took per channel."""

from __future__ import annotations

from collections.abc import Iterable

KEY = "read"
PRINTED = 20_000
KEPT = 100
FAMILIES = ("radio", "mail")


def taken(state: dict) -> list[float]:
    """Args:
        state: a session's radio-seen state.
    """
    marks = state.get(KEY)
    return [mark for mark in marks if isinstance(mark, float | int)] if isinstance(marks, list) else []


def add(state: dict, rows: Iterable[dict], since: float) -> None:
    """Args:
        rows: what the session read whole just now.
        since: marks from before it leave, for no delivery looks back so far;
            so do those both channels passed, and the oldest beyond KEPT.
    """
    passed = min((state[family] if isinstance(state.get(family), int | float) else 0.0) for family in FAMILIES)
    state[KEY] = sorted({mark for mark in (*taken(state), *(row["ts"] for row in rows)) if mark >= since and mark > passed})[-KEPT:]


def whole(rows: list[dict], lines: list[str], limit: int, escaped: object) -> list[dict]:
    """Args:
        lines: how each of rows was printed, in the same order.
        limit: the characters of a text a line shows at most.
        escaped: untrusted.escaped().

    Returns:
        The rows whose text a line shows uncut within the first PRINTED
        characters: a runtime cuts the output of a command further down.
    """
    found, printed = [], 0
    for row, line in zip(rows, lines, strict=True):
        printed += len(line) + 1
        if printed <= PRINTED and line and len(escaped(row.get("text"))) <= limit:
            found.append(row)
    return found
