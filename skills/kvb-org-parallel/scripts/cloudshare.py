"""How much of its week each account of the cloud agents used (requirement 438)."""

from __future__ import annotations

from cloudpulls import epoch

SKEW = 300
FULL = 100
NEAR = 5
HOUR = 3600
WEEK_MOST = 8 * 86400


def measured(entry: dict, now: float) -> dict | None:
    """Args:
        entry: an agent as cloudstat.py lists it.

    Returns:
        The share it measured of the account it runs on. It names that week
        itself, so one whose reset is out of reach is no measurement.
    """
    status = entry["status"]
    use = status["use"] if status and status["account"] == entry["account"] else None
    fits = use and epoch(use["measured"]) <= now + SKEW and 0 < epoch(use["resets"]) - epoch(use["measured"]) <= WEEK_MOST
    return use if fits else None


def is_full(use: dict | None, now: float) -> bool:
    return use is not None and use["week"] >= FULL and epoch(use["resets"]) > now


def agreed(week: dict[str, dict], by: str) -> bool:
    """Args:
        week: what the agents of one account measured of one week, by topic.

    Returns:
        Whether a second agent is within NEAR points of the share by names:
        the word of one alone may be wrong or a lie.
    """
    return any(week[by]["week"] - use["week"] <= NEAR for topic, use in week.items() if topic != by)


def share_of(told: dict[str, dict], before: dict | None) -> tuple[dict | None, str]:
    """Args:
        told: what the agents of one account measured, by topic.
        before: the account in the last list, None without it.

    Returns:
        (the highest share of the newest week, who measured it): "" once it
        is agreed(). The last list counts while nobody measured since.
    """
    newest = max(told.values(), key=lambda use: use["measured"], default=None)
    if before and before["use"] and (newest is None or newest["measured"] < before["use"]["measured"]):
        return before["use"], before["by"]
    if newest is None:
        return None, ""
    week = {topic: use for topic, use in told.items() if abs(epoch(use["resets"]) - epoch(newest["resets"])) < HOUR}
    by = max(week, key=lambda topic: (week[topic]["week"], week[topic]["measured"]))
    return week[by], "" if agreed(week, by) else by


def asked_at(own: list[dict]) -> str | None:
    """Returns:
        When the hub last asked an agent of own for its handover, None for
        never.
    """
    return max((message["at"] for entry in own for message in entry["messages"] if message["kind"] == "handover" and message["from"] == "Hub"), default=None)


def account_of(label: str, own: list[dict], before: dict | None, now: float) -> dict:
    """Args:
        own: the entries of the account.
        before: the account in the last list, None without it.

    Returns:
        {label, agents, use, by, limit_until, asked}: use and by as
        share_of() gives them, and limit_until the reset of a full account,
        None while only one of several agents calls it full.
    """
    use, by = share_of({entry["topic"]: found for entry in own if (found := measured(entry, now))}, before)
    sure = not by or [entry["topic"] for entry in own] == [by]
    return {"label": label, "agents": sum(entry["ended"] is None for entry in own), "use": use, "by": by, "limit_until": use["resets"] if sure and is_full(use, now) else None, "asked": asked_at(own)}


def accounts_of(entries: list[dict], held: list[dict], now: float) -> list[dict]:
    """Args:
        held: the accounts of the last list.
    """
    before = {account["label"]: account for account in held}
    labels = sorted({entry["account"] for entry in entries if entry["account"]}, key=lambda label: int(label.rpartition("-")[2]))
    return [account_of(label, [entry for entry in entries if entry["account"] == label], before.get(label), now) for label in labels]
