"""Who is asked to hand over because the week of an account is almost used up (requirement 439)."""

from __future__ import annotations

from datetime import datetime

FULL = 80
HOUR = 3600
AT_WORK = ("working", "waiting")


def epoch(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def unasked(use: dict | None, now: float) -> str | None:
    """Returns:
        Why nobody of an account with this measurement can be asked, None
        when it says how full the running week is.
    """
    if use is None:
        return "not measured, so nobody is asked by itself"
    return "its week has ended and the new one is not measured" if epoch(use["resets"]) <= now else None


def before(known: dict | None, resets: str) -> list[str]:
    """Returns:
        The topics asked in the week that ends at resets.
    """
    return known["topics"] if known and abs(epoch(known["resets"]) - epoch(resets)) < HOUR else []


def at_work(agents: list[dict], label: str) -> list[str]:
    return [agent["topic"] for agent in agents if agent["account"] == label and agent["state"] in AT_WORK]


def due(accounts: list[dict], agents: list[dict], ledger: dict, now: float) -> tuple[list[dict], dict, list[str]]:
    """Args:
        accounts: {label, use} of each account, use {week, resets} or None.
        agents: {topic, account, state} of each agent that can read a request.
        ledger: what the run before returned: per account the end of the week
            it asked in and the topics it asked.

    Returns:
        (requests, ledger, reasons): each agent at work of an account from
        FULL percent on once per week, the new ledger without the weeks that
        are over, and why an account is left out.
    """
    held = {label: entry for label, entry in ledger.items() if epoch(entry["resets"]) + HOUR > now}
    requests, reasons = [], []
    for account in accounts:
        label, use = account["label"], account["use"]
        reason = unasked(use, now)
        if reason:
            reasons.append(f"{label}: {reason}")
        elif use["week"] >= FULL:
            asked = before(held.get(label), use["resets"])
            fresh = [topic for topic in at_work(agents, label) if topic not in asked]
            requests += [{"topic": topic} for topic in fresh]
            held[label] = {"resets": use["resets"], "topics": [*asked, *fresh]}
    return requests, held, reasons
