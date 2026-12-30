from __future__ import annotations

RETRY = 180
TRIES = 5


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


def tries(entry: dict) -> int:
    count = entry.get("tries")
    return count if isinstance(count, int) else 0


def due(entry: dict, names: list[str], now: float) -> bool:
    """Args:
        names: radio.names_of() a session.

    Returns:
        Whether the session may relay the entry now: it is not its
        addressee, nobody took it within RETRY seconds, and it was taken
        fewer than TRIES times.
    """
    taken = entry.get("taken")
    recent = isinstance(taken, int | float) and now - taken < RETRY
    return not set(names) & addressees(entry) and not recent and tries(entry) < TRIES
