"""The use of an account, when it runs out at the present pace, and the brake (requirement 480)."""

from __future__ import annotations

WARN, STOP = 85, 90
OPEN, WARNED, STOPPED, UNKNOWN = "open", "warning", "stopped", "unknown"
HOUR = 3600
DAY = 86400
WEEK = 7 * DAY
OLD = 6 * HOUR
APART = 300


def told(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def thinned(points: list[list[float]], measured: float) -> list[list[float]]:
    """Returns:
        The points of the DAY before measured, the last two at least APART
        seconds from each other.
    """
    kept = [point for point in points if 0 < measured - point[0] <= DAY]
    return kept[:-1] if len(kept) > 1 and kept[-1][0] - kept[-2][0] < APART else kept


def noted(before: dict | None, week: float, resets: float, measured: float) -> dict:
    """Args:
        before: {resets, points: [[measured, week]]} of the account, None for
            the first figure.
        week: the used share of the week in percent.

    Returns:
        before with this figure; one of another week begins anew, and one of
        an earlier moment changes nothing.
    """
    if before is None or abs(resets - before["resets"]) > HOUR:
        return {"resets": resets, "points": [[measured, week]]}
    if measured < before["points"][-1][0]:
        return before
    return {"resets": resets, "points": [*thinned(before["points"], measured), [measured, week]]}


def read_here(before: dict | None, week: float, resets: float, measured: float) -> dict:
    """Returns:
        noted() of a figure read on this laptop, with its time as here: no
        word of an agent from before counts against it.
    """
    return {**noted(before, week, resets, measured), "here": measured}


def heard(before: dict | None, week: float, resets: float, measured: float) -> dict:
    """Args:
        before, week, resets, measured: as noted() takes them, told by a
            remote agent.

    Returns:
        noted(), where the word of an agent only ever raises the share: a
        lower one and another week count once the week of before is over.
    """
    here = before["here"] if before else 0
    if here and measured <= here:
        return before
    if before is None or before["resets"] <= measured:
        return {**noted(None, week, resets, measured), "here": here}
    last, share = before["points"][-1]
    return {**noted(before, max(week, share), before["resets"], max(measured, last)), "here": here}


def pace_of(use: dict) -> float:
    """Returns:
        Percent per second: between the first and the last point of the last
        DAY once they lie an HOUR apart, else over the whole week so far.
    """
    (first, low), (last, high) = use["points"][0], use["points"][-1]
    if last - first >= HOUR:
        return max(0.0, (high - low) / (last - first))
    return high / max(HOUR, last - (use["resets"] - WEEK))


def level_of(week: float) -> str:
    return STOPPED if week >= STOP else WARNED if week >= WARN else OPEN


def reason_of(label: str, week: float, level: str) -> str:
    if level == STOPPED:
        return f"{label} has used {int(week)} percent of its week; from {STOP} percent on nothing new starts, and what works goes on"
    if level == WARNED:
        return f"{label} has used {int(week)} percent of its week; from {WARN} percent on the Regular lane starts nothing new"
    return ""


def unknown(label: str, why: str) -> dict:
    return {"label": label, "week": None, "measured": None, "resets": None, "out": None, "level": UNKNOWN, "reason": f"{why} {label}, so nothing new starts on it"}


def forecast(label: str, use: dict | None, now: float) -> dict:
    """Args:
        use: noted() of the account, None while nobody measured it.

    Returns:
        {label, week, measured, resets, out, level, reason}: the share used
        now, the last measurement carried on at the present pace; out, the
        epoch it reaches 100 percent, None when the week ends before; level,
        what the brake allows, and reason in words. A figure older than OLD
        or of a week that ended is none.
    """
    if use is None:
        return unknown(label, "nobody measured the use of")
    measured, week = use["points"][-1]
    if use["resets"] <= now:
        return unknown(label, "a new week began and nobody measured the use of")
    if now - measured > OLD:
        return unknown(label, f"for {(now - measured) // HOUR:.0f} hours nobody measured the use of")
    pace = pace_of(use)
    share = min(100.0, week + pace * max(0.0, now - measured))
    out = now + (100 - share) / pace if pace else use["resets"]
    level = level_of(share)
    return {
        "label": label, "week": round(share, 1), "measured": measured, "resets": use["resets"], "out": round(out) if out < use["resets"] else None, "level": level,
        "reason": reason_of(label, share, level),
    }
