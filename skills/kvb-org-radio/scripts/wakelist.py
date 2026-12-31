from __future__ import annotations

import re
from collections.abc import Callable

SESSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z_-]{0,63}")
KEY = "program"
WAITS, FAILED = "waits", "failed"
AGAIN = 180
GRACE = 60


def entries_of(data: dict) -> list[dict]:
    """Args:
        data: what radio-wake.json holds.
    """
    entries = data.get("entries")
    return [entry for entry in entries if isinstance(entry, dict)] if isinstance(entries, list) else []


def addressees(entry: dict) -> set[str]:
    return {value for value in (entry.get("session"), entry.get("to")) if isinstance(value, str)}


def row_of(entry: dict) -> float | None:
    row = entry.get("row")
    return row if isinstance(row, int | float) else None


def programs(entry: dict, now: float) -> bool:
    """Returns:
        Whether the entry is still a matter of the program: it waits for it
        since GRACE seconds at most, or the program woke its session within
        AGAIN seconds and no receipt can be there yet.
    """
    state = entry.get(KEY)
    if state == WAITS:
        return now - entry["since"] < GRACE
    return isinstance(state, int | float) and now - state < AGAIN


def due(entry: dict, names: list[str], now: float) -> bool:
    """Args:
        names: radio.names_of() a session.

    Returns:
        Whether the session may relay the entry now: it is not its
        addressee, no session took it before, for an agent is asked once,
        and it is none of the programs().
    """
    return not set(names) & addressees(entry) and "taken" not in entry and not programs(entry, now)


def reachable(entries: list[dict]) -> list[dict]:
    """Returns:
        The entries that wait for the program and that no agent took; one
        without a well-formed session is left to an agent at once.
    """
    waiting = [entry for entry in entries if entry.get(KEY) == WAITS and "taken" not in entry]
    named = [entry for entry in waiting if isinstance(entry.get("session"), str) and SESSION.fullmatch(entry["session"])]
    for entry in waiting:
        if entry not in named:
            entry[KEY] = FAILED
    return named


def picked(entries: list[dict], now: float, busy: Callable[[str], bool]) -> list[str]:
    """Args:
        busy: whether a turn the program started for a session still runs.

    Returns:
        The sessions whose waiting entries are taken now, each marked with
        the time; a session that is busy() or was woken within AGAIN seconds
        takes its new entries along and is not among them, and neither is
        one an agent wakes already.
    """
    recent = {entry.get("session"): entry[KEY] for entry in entries if isinstance(entry.get(KEY), float) and now - entry[KEY] < AGAIN}
    chosen = {}
    for entry in reachable(entries):
        sid = entry["session"]
        entry[KEY] = recent.get(sid) or now
        if sid not in recent:
            chosen[sid] = None
    return [sid for sid in chosen if not busy(sid)]


def gave_up(entries: list[dict], sessions: set[str]) -> None:
    """Args:
        sessions: those the program could not wake; an agent is asked now.
    """
    for entry in entries:
        if KEY in entry and entry.get("session") in sessions:
            entry[KEY] = FAILED
