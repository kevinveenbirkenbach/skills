from __future__ import annotations

import json
import os
import stat
from pathlib import Path

WAKE_FILE = "radio-wake.json"
UNTAKEN = 120
UNREAD = 600
WAKE_BYTES = 1 << 20
SHOWN_CHARS = 120


def read_wake(path: Path) -> list[dict]:
    """Returns:
        The dict entries of the radio wake list at path, read without
        following a symlink and only from a regular file of at most
        WAKE_BYTES; none when it is missing or no such JSON.
    """
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return []
    with os.fdopen(handle, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > WAKE_BYTES:
            return []
        try:
            data = json.loads(stream.read(WAKE_BYTES + 1))
        except (ValueError, RecursionError):
            return []
    entries = data.get("entries") if isinstance(data, dict) else None
    return [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []


def silent(entry: dict, now: float) -> bool:
    """Returns:
        Whether nobody took the entry within UNTAKEN seconds, or the one
        agent asked, or the program, brought no receipt within UNREAD.
    """
    tried = [at for key in ("taken", "program") if isinstance(at := entry.get(key), int | float) and not isinstance(at, bool)]
    return now - max(tried) >= UNREAD if tried else now - entry["since"] >= UNTAKEN


def unreachable(council: Path, now: float) -> list[dict]:
    """Args:
        council: the council directory that holds WAKE_FILE (req 278).
        now: epoch seconds.

    Returns:
        {"agent", "row"} per silent() wake entry, oldest first: agent its
        addressee, row its row text cut to SHOWN_CHARS; the addressee's
        receipt takes the entry off the list.
    """
    waiting = [
        entry for entry in read_wake(council / WAKE_FILE)
        if isinstance(entry.get("since"), int | float) and not isinstance(entry["since"], bool) and isinstance(entry.get("to"), str)
        and silent(entry, now)
    ]
    return [
        {"agent": entry["to"][:SHOWN_CHARS], "row": str(entry.get("text") or "")[:SHOWN_CHARS]}
        for entry in sorted(waiting, key=lambda entry: entry["since"])
    ]
