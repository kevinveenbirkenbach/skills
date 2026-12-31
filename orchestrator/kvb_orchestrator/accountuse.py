from __future__ import annotations

import datetime
import hashlib
import math
import sys
from pathlib import Path

from .calibration import last_reset, tokens_between
from .records import read_json

ACCOUNT_USE = "account-use.json"
VERSION = 1
MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR
WEEK = 7 * DAY
READ, HAND, ESTIMATED, RESET, NONE = "read", "hand", "estimated", "reset", "none"
ERRORS = ("signed-out", "missing", "failed", "silent", "refused", "form", "turn", "changed", "unused")
NAME_CHARS = 80
MODELS = 12
NEVER = {"checked": None, "account": "", "error": "", "until": 0, "accounts": {}}


def key_of(email: str) -> str:
    """Returns:
        The name account_use.py on the host keeps the account under, so its
        file holds no address.
    """
    return hashlib.sha256(email.encode("utf-8")).hexdigest()


def number(value: object) -> bool:
    """Returns:
        Whether value is a finite number a float holds.
    """
    return type(value) in {int, float} and abs(value) <= sys.float_info.max


def share(value: object) -> bool:
    return number(value) and 0 <= value <= 100


def readings_in(raw: object) -> list[tuple[float, float, float]]:
    rows = raw if isinstance(raw, list) else []
    return sorted((row[0], row[1], row[2]) for row in rows if isinstance(row, list) and len(row) == 3 and all(map(number, row)) and share(row[1]))


def models_in(raw: object) -> list[dict]:
    rows = [row for row in raw if isinstance(row, dict)] if isinstance(raw, list) else []
    return [
        {"name": row["name"][:NAME_CHARS], "share": row["percent"], "resets": row["resets"]}
        for row in rows[:MODELS] if isinstance(row.get("name"), str) and share(row.get("percent")) and number(row.get("resets"))
    ]


def served(path: Path) -> dict:
    """Returns:
        {checked, account, error, until, accounts: {key: {readings, models}}}
        of the host's file, checked anew; NEVER before its first run.
    """
    found = read_json(path)
    if not isinstance(found, dict) or found.get("version") != VERSION or not number(found.get("checked")):
        return NEVER
    accounts = found["accounts"] if isinstance(found.get("accounts"), dict) else {}
    return {
        "checked": found["checked"], "account": found["account"] if isinstance(found.get("account"), str) else "",
        "error": found["error"] if found.get("error") in ERRORS else "", "until": found["until"] if number(found.get("until")) else 0,
        "accounts": {key: {"readings": readings_in(entry.get("readings")), "models": models_in(entry.get("models"))} for key, entry in accounts.items() if isinstance(entry, dict)},
    }


def unread(host: dict, account: dict) -> dict:
    """Returns:
        The {readings, models} the host kept of a stored account, both empty
        for one it never read.
    """
    key = key_of(account["email"])
    if key in host["accounts"]:
        return host["accounts"][key]
    return {"readings": [], "models": []}


def reset_in(read: dict) -> dict | None:
    """Args:
        read: {readings, models} of an account.

    Returns:
        The weekly moment {day, time} its newest reading names, to the minute
        and in the hub's local time, as last_reset() takes it; None without a
        reading.
    """
    if not read["readings"]:
        return None
    at = datetime.datetime.fromtimestamp(round(read["readings"][-1][2] / MINUTE) * MINUTE)
    return {"day": at.isoweekday() % 7, "time": at.strftime("%H:%M")}


def rising(readings: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    """Returns:
        The readings since the share last fell: the provider gave the account
        something back before its week was over.
    """
    falls = [index for index in range(1, len(readings)) if readings[index][1] < readings[index - 1][1]]
    return readings[falls[-1]:] if falls else readings


def forecast(readings: list[tuple[float, float, float]], last: float, end: float) -> dict | None:
    """Args:
        readings: (t, percent, resets) of the account, oldest first.
        last: its last reset.
        end: its next reset.

    Returns:
        {full, share, rate}: when 100 percent are used, None when that comes
        after end; the share expected at end; and the percent per second it
        rests on, that of the last DAY once its readings lie an HOUR apart,
        else that of the week so far. None with fewer than two readings since
        the reset.
    """
    week = [reading for reading in readings if reading[0] >= last]
    if len(week) < 2:
        return None
    at, used, _ = week[-1]
    first, low, _ = next(reading for reading in rising(week) if at - reading[0] <= DAY)
    rate = (used - low) / (at - first) if at - first >= HOUR else used / max(at - last, 1)
    full = at if used >= 100 else at + (100 - used) / rate if rate > 0 else math.inf
    return {"full": round(full) if full < end else None, "share": min(100, round(used + rate * (end - at), 1)), "rate": rate}


def estimated(known: dict, last: float) -> dict:
    """Args:
        known, last: as value() takes them, known with a limit.
    """
    counted = [t for t, tokens in known["hours"] if t >= last and tokens]
    return {"kind": ESTIMATED, "share": round(100 * tokens_between(known["hours"], last, math.inf) / known["limit"], 1), "at": max(counted, default=last)}


def value(known: dict, last: float) -> dict:
    """Args:
        known: what tells the use of an account: readings, (t, percent,
            resets) oldest first; hand, the {share, at} the operator set or
            None; hours, [t, tokens] per hour; limit, the tokens of a week
            the operator wrote down or None.
        last: its last reset.

    Returns:
        {kind, share, at}: what counts now, never two kinds added up. The
        newest of READ and HAND since the last reset, a reading winning a
        tie; RESET when the account was read only before it; ESTIMATED, the
        tokens since the reset by the limit; else NONE. share is None without
        a value of this week, at the moment the value is from.
    """
    newest, hand = known["readings"][-1] if known["readings"] else None, known["hand"]
    if hand and hand["at"] >= last and (newest is None or hand["at"] > newest[0]):
        return {"kind": HAND, "share": hand["share"], "at": hand["at"]}
    if newest:
        return {"kind": READ, "share": newest[1], "at": newest[0]} if newest[0] >= last else {"kind": RESET, "share": None, "at": newest[0]}
    return estimated(known, last) if known["limit"] else {"kind": NONE, "share": None, "at": None}


def use_of(known: dict, reset: dict, now: float) -> dict:
    """Args:
        known: as value() takes it, with models, the meters for one model.
        reset: the weekly moment that counts for the account, in the hub's
            local time.

    Returns:
        value() of the account with resets, the epoch its newest reading
        names or None, its forecast(), None once the moment it names has
        passed below 100 percent, and those models whose week still runs,
        each with the time of the reading it is from.
    """
    last = last_reset(reset, now)
    coming = forecast(known["readings"], last, last_reset(reset, now + WEEK))
    missed = coming is not None and coming["full"] is not None and coming["full"] <= now and known["readings"][-1][1] < 100
    return {
        **value(known, last), "resets": known["readings"][-1][2] if known["readings"] else None,
        "forecast": None if missed else coming, "models": [{**model, "at": known["readings"][-1][0]} for model in known["models"] if model["resets"] > now],
    }


def reader(host: dict, listed: list[dict]) -> dict:
    """Args:
        host: served().
        listed: the stored accounts.

    Returns:
        {account, checked, error, until}: how the last run on the host went,
        account the id of the stored account that was signed in then, ""
        when nobody stored it.
    """
    signed = next((account["id"] for account in listed if key_of(account["email"]) == host["account"]), "")
    return {"account": signed, **{name: host[name] for name in ("checked", "error", "until")}}
