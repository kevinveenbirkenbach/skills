from __future__ import annotations

from collections import Counter, defaultdict, deque

CALM = ("newsletter", "post")


def loudest(rows: list[dict], places: list[int], entries: list[dict], count: int) -> set[int]:
    """Args:
        places: the rows to choose from, oldest first.
        entries: the ones that join, which count for their senders.
        count: how many leave.

    Returns:
        The places of those that leave: each time the oldest of whoever has
        the most, one of a CALM class before a call or an alarm.
    """
    held, joining, gone = defaultdict(deque), Counter(str(entry["from"]) for entry in entries), set()
    for place in sorted(places, key=lambda place: (rows[place].get("class") not in CALM, place)):
        held[str(rows[place].get("from"))].append(place)
    while held and len(gone) < count:
        most = max(held, key=lambda name: (len(held[name]) + joining[name], -held[name][0]))
        gone.add(held[most].popleft())
        if not held[most]:
            del held[most]
    return gone


def spared(rows: list[dict], entries: list[dict], kept: int, since: float) -> tuple[list[dict], list[dict]]:
    """Args:
        rows: the kept rows, oldest first.
        entries: the ones that join them.
        kept: how many the radio holds.
        since: rows from before it reach nobody anymore.

    Returns:
        The rows that stay and those that leave so that kept hold both: first
        those from before since, then each time the oldest of whoever has the
        most. So a sender that floods the radio pushes out its own rows and
        not those of the others, and one long gone holds no share.
    """
    excess = max(0, len(rows) + len(entries) - kept)
    gone = {*[place for place, row in enumerate(rows) if row["ts"] < since][:excess]}
    gone |= loudest(rows, [place for place in range(len(rows)) if place not in gone], entries, excess - len(gone))
    return [row for place, row in enumerate(rows) if place not in gone], [rows[place] for place in sorted(gone)]
