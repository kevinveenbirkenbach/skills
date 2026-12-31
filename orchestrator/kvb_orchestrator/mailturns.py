from __future__ import annotations

import re
import time
from pathlib import Path

from .records import read_json

TURNS = "radio-turns.json"
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
SHOWN = 7


def mail_turns(council: Path, since: float, until: float) -> list[dict]:
    """Args:
        council: the council directory with TURNS, which radio.py keeps
            (requirement 459).
        since: the begin of the period in epoch seconds.
        until: its end.

    Returns:
        {day, turns} per UTC day of the period on which agents had turns that
        only read or passed on mail, the newest first, at most SHOWN.
    """
    found = read_json(council / TURNS)
    first, last = (time.strftime("%Y-%m-%d", time.gmtime(at)) for at in (since, until))
    days = {day: count for day, count in found.items() if DAY.fullmatch(day) and first <= day <= last and isinstance(count, int) and count > 0} if isinstance(found, dict) else {}
    return [{"day": day, "turns": days[day]} for day in sorted(days, reverse=True)[:SHOWN]]
