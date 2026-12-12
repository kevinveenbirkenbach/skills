"""Returns:
    The queue pause of requirement 322: the `pause` record of queue.json
    ({since, by, until?}), its config section `pause` ({who, start_now,
    light, card_rows}), who may pause, what passes a pause and the reason a
    held entry waits with.
"""

from __future__ import annotations

import time

KEY = "pause"
WHO, START_NOW, LIGHT, CARD_ROWS = "who", "start_now", "light", "card_rows"
SWITCHES = (START_NOW, LIGHT, CARD_ROWS)
SETTINGS = (WHO, *SWITCHES)
DEFAULTS = {WHO: 1, START_NOW: 0, LIGHT: 0, CARD_ROWS: 0}
OPERATOR_ONLY, CHAIR_TOO, ANY_AGENT = 1, 2, 3
WHOS = (OPERATOR_ONLY, CHAIR_TOO, ANY_AGENT)
HOURS = (0.25, 168)
MALFORMED = "malformed pause record"


def settings(cfg: dict) -> dict[str, int]:
    held = cfg.get(KEY)
    held = held if isinstance(held, dict) else {}
    return {name: held.get(name, DEFAULTS[name]) for name in SETTINGS}


def problem(cfg: dict) -> str | None:
    """Returns:
        Why the config's pause section is no {who: 1|2|3, start_now,
        light, card_rows: 0|1} map, None when it fits or is unset.
    """
    held = cfg.get(KEY, {})
    if not isinstance(held, dict) or set(held) - set(SETTINGS):
        return f"{KEY} is a map of {', '.join(SETTINGS)}"
    found = settings(cfg)
    whole = {name: isinstance(value, int) and not isinstance(value, bool) for name, value in found.items()}
    if not (whole[WHO] and found[WHO] in WHOS):
        return f"{KEY}.{WHO} is 1 (operator only), 2 (operator and the chair) or 3 (any agent)"
    bad = next((name for name in SWITCHES if not (whole[name] and found[name] in (0, 1))), None)
    return None if bad is None else f"{KEY}.{bad} is 1 (passes a pause) or 0 (waits)"


def record(data: dict, now: float) -> dict | None:
    """Returns:
        The pause in force in the store data: its record, {"malformed":
        True} for a value of another shape (fail closed), None when there
        is none or its until passed.
    """
    held = data.get(KEY)
    if held is None:
        return None
    if not isinstance(held, dict) or not isinstance(held.get("since"), (int, float)) or not isinstance(held.get("by"), str):
        return {"malformed": True}
    until = held.get("until")
    if until is not None and not isinstance(until, (int, float)):
        return {"malformed": True}
    return None if until is not None and now >= until else held


def expired(data: dict, now: float) -> bool:
    held = data.get(KEY)
    return isinstance(held, dict) and isinstance(held.get("until"), (int, float)) and now >= held["until"] and isinstance(held.get("since"), (int, float))


def clock(epoch: float) -> str:
    return time.strftime("%H:%M", time.localtime(epoch))


def reason(held: dict) -> str:
    """Returns:
        `queue paused by <by> since <HH:MM>` (with ` until <HH:MM>` for a
        duration), or the malformed record's reason.
    """
    if held.get("malformed"):
        return f"queue paused: {MALFORMED} in queue.json; queue.py resume clears it"
    until = held.get("until")
    return f"queue paused by {held['by']} since {clock(held['since'])}" + ("" if until is None else f" until {clock(until)}")


def headline(held: dict) -> str:
    """Returns:
        The first line of `queue.py list` while paused: `paused since
        <HH:MM> by <by>`, ` until <HH:MM>` added for a duration.
    """
    if held.get("malformed"):
        return f"paused: {MALFORMED} `{KEY}`; queue.py resume clears it"
    until = held.get("until")
    return f"paused since {clock(held['since'])} by {held['by']}" + ("" if until is None else f" until {clock(until)}")


def passes(entry: dict, cfg: dict, light: set[str], row_key: str) -> bool:
    """Args:
        entry: a waiting entry.
        cfg: the config; its pause switches (default 0).
        light: the light kinds.
        row_key: the entry field marking a hub card row (hubrows.ROW).

    Returns:
        Whether entry may start while paused: an overridden one with
        start_now 1, a light kind with light 1, a hub card row with
        card_rows 1.
    """
    on = settings(cfg)
    return bool(on[START_NOW] and "override" in entry or on[LIGHT] and entry["kind"] in light or on[CARD_ROWS] and entry.get(row_key))


def allowed(cfg: dict, session: str | None, chairs: bool) -> str | None:
    """Args:
        cfg: the config; pause.who decides.
        session: CLAUDE_CODE_SESSION_ID, None or empty for the operator's
            runner.
        chairs: whether session holds the chair.

    Returns:
        None when the caller may pause or resume, else why not.
    """
    if not session:
        return None
    who = settings(cfg)[WHO]
    if who == ANY_AGENT or who == CHAIR_TOO and chairs:
        return None
    return ("only the operator pauses or resumes the queue (pause.who 1)" if who == OPERATOR_ONLY
            else "only the operator and the chair pause or resume the queue (pause.who 2)")


def paused(since: float, by: str, hours: float | None) -> dict:
    return {"since": since, "by": by, **({} if hours is None else {"until": since + hours * 3600})}
