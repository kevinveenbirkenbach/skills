"""How many turns of the agents did nothing but read or pass on mail."""

from __future__ import annotations

import time
from collections.abc import Callable

KEY = "mailturn"
FILE = "radio-turns.json"
LOCK = "radio-turns.lock"
DAYS = 14
DAY = 86400
TOOLS = ("SendMessage", "ToolSearch")
CHECK = "__operator_message"


def mark(state: dict, mail: bool) -> bool:
    """Args:
        state: a session's radio-seen state.
        mail: whether the running turn did nothing but mail so far.

    Returns:
        Whether that changed the state.
    """
    changed = (state.get(KEY) is True) != mail
    state[KEY] = mail
    return changed


def carries(call: object, radio: Callable[[str], bool]) -> bool:
    """Args:
        call: one of the tool calls a runtime names after a batch.
        radio: whether a Bash command is a plain call of radio.py.

    Returns:
        Whether the call only reads or passes on mail.
    """
    if not isinstance(call, dict) or not isinstance(call.get("tool_name"), str):
        return False
    given = call.get("tool_input")
    command = given.get("command") if isinstance(given, dict) else None
    return call["tool_name"] in TOOLS or call["tool_name"].endswith(CHECK) or (call["tool_name"] == "Bash" and isinstance(command, str) and radio(command))


def worked(state: dict, calls: object, radio: Callable[[str], bool]) -> bool:
    """Args:
        calls: the tool calls of a batch; anything but a list counts as work.
        radio: as carries() takes it.

    Returns:
        Whether the turn was one of mail until this batch and is none now.
    """
    if state.get(KEY) is not True or (isinstance(calls, list) and all(carries(call, radio) for call in calls)):
        return False
    return mark(state, False)


def counted(days: dict, now: float) -> dict[str, int]:
    """Args:
        days: what FILE holds, by UTC day the number of such turns.

    Returns:
        The same with one more today, the last DAYS days alone.
    """
    today, oldest = (time.strftime("%Y-%m-%d", time.gmtime(now - ago * DAY)) for ago in (0, DAYS - 1))
    held = {day: count for day, count in days.items() if isinstance(count, int) and day >= oldest}
    return {**held, today: held[today] + 1 if today in held else 1}
