"""Queue job titles from the agents' Bash call descriptions (requirement 130).

The pre-Bash hook (queue.py block) keeps one entry per Bash call that holds a
`queue.py hold`: {session, key: the sha256 of the exact command, title: the
call's description cleaned by clean(), holds: one {words: words_key() of the
words after `hold`, which can hold a secret and are never stored, cwd: the
real path it starts in or None when unknown} per held segment, at: epoch
seconds}. `queue.py hold` claims the oldest unclaimed hold
of its own session that names its own argv after `hold` and, when known, its
own directory, within TTL_SECONDS (claimed()), so one Bash call titles at
most one job per held segment. queue.py keeps the entries at <root>/NAME
under <root>/LOCK; the store holds at most ENTRY_CAP entries and BYTE_CAP
bytes, the oldest dropped first. The title is display text only. Pure
functions.
"""

from __future__ import annotations

import hashlib
import json
import math
import unicodedata

NAME = "queue-titles.json"
LOCK = "queue-titles.lock"
TTL_SECONDS = 600
TITLE_CAP = 120
COMMAND_CAP = 4096
ENTRY_CAP = 64
BYTE_CAP = 1 << 16
SEPARATORS = frozenset({"Zl", "Zp"})
BLANKS = frozenset(map(chr, (0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800, 0x1D159)))


def spaced(char: str) -> bool:
    category = unicodedata.category(char)
    return category[0] == "C" or category in SEPARATORS or char in BLANKS


def clean(text: object) -> str | None:
    """Args:
        text: a description as the hook event or the store gave it.

    Returns:
        text with every control, format, surrogate, private-use and
        unassigned character, every line or paragraph separator and every
        letter or symbol that renders blank (BLANKS) read as a space, each
        run of whitespace as one space, cut to TITLE_CAP characters; None
        for a non-string or one that leaves no letter or digit.
    """
    if not isinstance(text, str):
        return None
    words = " ".join("".join(" " if spaced(char) else char for char in text[: TITLE_CAP * 4]).split())[:TITLE_CAP].rstrip()
    return words if any(unicodedata.category(char)[0] in "LN" for char in words) else None


def key_of(command: str) -> str:
    return hashlib.sha256(command.encode("utf-8", errors="replace")).hexdigest()


def words_key(argv: list[str]) -> str:
    return key_of(json.dumps(argv))


def number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def place(value: object) -> bool:
    return (
        isinstance(value, dict) and sorted(value) == ["cwd", "words"] and isinstance(value["words"], str)
        and (value["cwd"] is None or isinstance(value["cwd"], str))
    )


def valid(entry: object) -> bool:
    return (
        isinstance(entry, dict) and isinstance(entry.get("session"), str) and isinstance(entry.get("key"), str)
        and isinstance(entry.get("title"), str) and number(entry.get("at"))
        and isinstance(entry.get("holds"), list) and bool(entry["holds"]) and all(place(held) for held in entry["holds"])
    )


def entries_of(text: str) -> list[dict]:
    """Args:
        text: the stored file.

    Returns:
        Its valid entries in stored order, oldest first; [] for a corrupt
        file, an invalid entry left out.
    """
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return []
    rows = data.get("entries") if isinstance(data, dict) else None
    return [entry for entry in rows if valid(entry)] if isinstance(rows, list) else []


def entry(session: object, command: str, description: object, holds: list[dict], now: float) -> dict | None:
    """Args:
        session: the hook event's session_id.
        command: the Bash call's exact command.
        description: the Bash call's description.
        holds: one {argv, cwd} of each `queue.py hold` segment of command:
            argv its words after `hold`, cwd the real path it starts in or
            None when unknown.
        now: epoch seconds.

    Returns:
        The entry to keep; None without a session, holds or a title left by
        clean(), or for a command over COMMAND_CAP characters.
    """
    title = clean(description)
    if not isinstance(session, str) or not session or not holds or title is None or len(command) > COMMAND_CAP:
        return None
    kept = [{"words": words_key(held["argv"]), "cwd": held["cwd"]} for held in holds]
    return {"session": session, "key": key_of(command), "title": title, "holds": kept, "at": now}


def fresh(entry: dict, now: float) -> bool:
    return 0 <= now - entry["at"] <= TTL_SECONDS


def dumped(entries: list[dict]) -> str:
    return json.dumps({"entries": entries}, sort_keys=True)


def recorded(entries: list[dict], new: dict, now: float) -> list[dict]:
    """Args:
        entries: the stored entries, oldest first.
        new: entry() of the Bash call now.
        now: epoch seconds.

    Returns:
        The fresh entries, then new, dropping the oldest while more than
        ENTRY_CAP entries or BYTE_CAP bytes of dumped() remain; the same
        command sent twice keeps two entries, one per Bash call.
    """
    kept = [*(old for old in entries if fresh(old, now)), new]
    while kept and (len(kept) > ENTRY_CAP or len(dumped(kept).encode("utf-8")) > BYTE_CAP):
        kept.pop(0)
    return kept


def matches(held: dict, argv: list[str], cwd: str) -> bool:
    return held["words"] == words_key(argv) and held["cwd"] in (None, cwd)


def claimed(entries: list[dict], session: str, argv: list[str], cwd: str, now: float) -> tuple[str | None, list[dict]]:
    """Args:
        entries: the stored entries, oldest first.
        session: the hold's own session.
        argv: the hold's own words after `hold`.
        cwd: the real path of the hold's own working directory.
        now: epoch seconds.

    Returns:
        (clean() of the title of the oldest fresh entry of session with a
        hold that names argv exactly and cwd or an unknown directory, the
        fresh entries with that hold removed and an entry left without
        holds dropped); (None, entries) without one.
    """
    for at, old in sorted(enumerate(entries), key=lambda pair: (pair[1]["at"], pair[0])):
        spot = next((n for n, held in enumerate(old["holds"]) if matches(held, argv, cwd)), None)
        if old["session"] != session or not fresh(old, now) or spot is None:
            continue
        rest = {**old, "holds": [held for n, held in enumerate(old["holds"]) if n != spot]}
        kept = [rest if n == at else row for n, row in enumerate(entries) if fresh(row, now) and (n != at or rest["holds"])]
        return clean(old["title"]), kept
    return None, entries
