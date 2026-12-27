from __future__ import annotations

import re
from pathlib import Path

from .github import link, whole
from .records import epoch, iso_epoch, read_json
from .signed import signing

CLOUD_FILE = "cloud-agents.json"
RULES_FILE = "cloud-rules.json"
STEP_FILE = "cloud-step.json"
CLOUD_ROUTE = "/api/cloud-agents"
VERSION = 2
LANES_LIMIT = 300
ROWS_LIMIT = 60
FEW_LIMIT = 12
TEXT_CHARS = 120
LONG_CHARS = 300
QUESTION_CHARS = 1000
SHARE_LIMIT = 1000
STATES = ("needs you", "needs an answer", "start failed", "failed", "broken", "wrong user", "silent", "at the limit", "working", "not started", "stopped", "handed over", "done", "closed", "merged")
SAID = ("working", "waiting", "stopped", "handed-over", "done", "failed", "wrong-user")
HELPER_STATES = ("running", "done", "failed")
PACKAGES = ("asked", "on-its-way", "checked", "refused")
KINDS = ("say", "answer", "handover", "stop", "go")
OPERATOR = "operator"
ASKED = ("laptop", OPERATOR)
RISKS = ("money", "access", "delete", "public-name", "risk")
STEPS = ("one", "five", "all")
CLOSED = "locked"
MAINS = (CLOSED, "open", "weaker")
TEXTS = {"owner": TEXT_CHARS, "model": TEXT_CHARS, "goal": LONG_CHARS, "reason": TEXT_CHARS, "audit": TEXT_CHARS, "branch": TEXT_CHARS}
TIMES = ("start", "pushed", "told", "beat", "ended")
FLAGS = ("unread", "silent", "answerable")
FORMS = {
    "topic": re.compile(r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*"),
    "repository": re.compile(r"[\w.-]+/[\w.-]+"),
    "account": re.compile(r"account-[1-9][0-9]*"),
    "url": re.compile(r"https://claude\.ai/code/(?:session|cse)_[A-Za-z0-9]{8,64}"),
}
CHECKS = re.compile(r"[a-z_]{1,20}")
ID = re.compile(r"[A-Za-z0-9-]{1,32}")
NEVER = {"t": None, "checked": None, "error": "", "lanes": None, "more": 0, "accounts": []}


def line(value: object, limit: int) -> str:
    """Returns:
        value when it is one line of at most limit characters without a
        character that hides or reorders text, else "".
    """
    return value if isinstance(value, str) and len(value) <= limit and "\n" not in value and signing.hidden_problem(value, "text") is None else ""


def trouble(value: object) -> str:
    """Returns:
        The words of an error, "" without one: never nothing for one that is
        no line().
    """
    return line(value, LONG_CHARS) or ("an error the page cannot show" if value else "")


def formed(value: object, form: re.Pattern) -> str:
    return value if isinstance(value, str) and len(value) <= TEXT_CHARS and form.fullmatch(value) else ""


def one_of(value: object, known: tuple[str, ...]) -> str:
    return value if isinstance(value, str) and value in known else ""


def amount(value: object) -> int:
    found = whole(value)
    return 0 if found is None else found


def moment(value: object) -> str | None:
    """Returns:
        value when it is a time as GitHub writes it, else None.
    """
    return value if isinstance(value, str) and len(value) <= TEXT_CHARS and iso_epoch(value) is not None else None


def rows(raw: object, limit: int) -> list[dict]:
    return [row for row in raw[:limit] if isinstance(row, dict)] if isinstance(raw, list) else []


def step_of(raw: object) -> dict | None:
    done, total = (whole(raw.get("done")), whole(raw.get("total"))) if isinstance(raw, dict) else (None, None)
    return {"done": done, "total": total, "text": line(raw.get("text"), TEXT_CHARS)} if done is not None and total and 0 <= done <= total else None


def helpers_of(raw: object) -> list[dict]:
    return [{"state": state, "text": text} for row in rows(raw, FEW_LIMIT) if (state := one_of(row.get("state"), HELPER_STATES)) and (text := line(row.get("text"), TEXT_CHARS))]


def questions_of(raw: object) -> list[dict]:
    """Returns:
        {id, to, kind, text, way} of each open question. id is "" for one an
        agent without a status asks in a commit message, and kind for one
        that is no question to the operator.
    """
    return [
        {"id": formed(row.get("id"), ID), "to": to, "kind": one_of(row.get("kind"), RISKS), "text": text, "way": line(row.get("way"), QUESTION_CHARS)}
        for row in rows(raw, FEW_LIMIT) if (to := one_of(row.get("to"), ASKED)) and (text := line(row.get("text"), QUESTION_CHARS))
    ]


def messages_of(raw: object) -> list[dict]:
    return [
        {"id": name, "kind": kind, "from": line(row.get("from"), TEXT_CHARS), "at": moment(row.get("at")), "read": row.get("read") is True, "answered": row.get("answered") is True}
        for row in rows(raw, FEW_LIMIT) if (name := formed(row.get("id"), ID)) and (kind := one_of(row.get("kind"), KINDS))
    ]


def pull_of(raw: object) -> dict | None:
    if not isinstance(raw, dict) or whole(raw.get("number")) is None or not link(raw.get("url")):
        return None
    return {"number": raw["number"], "url": raw["url"], "draft": raw.get("draft") is True, "checks": formed(raw.get("checks"), CHECKS)}


def package_of(raw: object) -> dict:
    state = one_of(raw.get("state"), PACKAGES) if isinstance(raw, dict) else ""
    return {"state": state, "reason": trouble(raw.get("reason"))} if state else {"state": "none", "reason": ""}


def status_of(raw: object) -> dict | None:
    state = one_of(raw.get("state"), SAID) if isinstance(raw, dict) else ""
    return {"state": state} if state else None


def lane_of(raw: object) -> dict | None:
    """Returns:
        The served fields of one lane of cloudstat.py --json, a field of
        another form empty; None without a topic or a known state.
    """
    if not isinstance(raw, dict) or not formed(raw.get("topic"), FORMS["topic"]) or not one_of(raw.get("state"), STATES):
        return None
    return {
        "state": raw["state"], **{name: formed(raw.get(name), form) for name, form in FORMS.items()}, **{name: line(raw.get(name), limit) for name, limit in TEXTS.items()},
        **{name: epoch(raw.get(name)) for name in TIMES}, **{name: raw.get(name) is True for name in FLAGS}, "status": status_of(raw.get("status")), "step": step_of(raw.get("step")),
        "subagents": helpers_of(raw.get("subagents")), "questions": questions_of(raw.get("questions")), "messages": messages_of(raw.get("messages")), "package": package_of(raw.get("package")),
        "pull": pull_of(raw.get("pull")),
    }


def use_of(raw: object) -> dict | None:
    if not isinstance(raw, dict) or isinstance(raw.get("week"), bool) or not isinstance(raw.get("week"), int | float) or not 0 <= raw["week"] <= SHARE_LIMIT:
        return None
    resets, measured = moment(raw.get("resets")), moment(raw.get("measured"))
    return {"week": raw["week"], "resets": resets, "measured": measured} if resets and measured else None


def accounts_of(raw: object) -> list[dict]:
    """Returns:
        {label, agents, use, by, limit_until, asked} of each account: use is
        the share of its week {week, resets, measured}, None for not
        measured, and by the only agent that says so, "" once two agree.
    """
    return [
        {"label": label, "agents": amount(row.get("agents")), "use": use_of(row.get("use")), "by": formed(row.get("by"), FORMS["topic"]), "limit_until": moment(row.get("limit_until")), "asked": moment(row.get("asked"))}
        for row in rows(raw, ROWS_LIMIT) if (label := formed(row.get("label"), FORMS["account"]))
    ]


def rules_in(folder: Path) -> dict | None:
    """Returns:
        {at, error, closed, gaps: [{name, main, note}]} of the last look at
        the rules on GitHub: how many repositories let no agent into main,
        and each other one; None before the first look.
    """
    data = read_json(folder / RULES_FILE)
    if not isinstance(data, dict):
        return None
    found = [{"name": name, "main": main if (main := one_of(row.get("main"), MAINS)) else "unknown", "note": trouble(row.get("note"))} for row in rows(data.get("repositories"), ROWS_LIMIT) if (name := formed(row.get("name"), FORMS["repository"]))]
    gaps = [row for row in found if row["main"] != CLOSED]
    return {"at": iso_epoch(data.get("at")), "error": trouble(data.get("error")), "closed": len(found) - len(gaps), "gaps": gaps}


def step_in(folder: Path) -> str:
    """Returns:
        How many cloud agents may run at once: one, five or all; one without
        a word of the operator, as the start of an agent reads it.
    """
    data = read_json(folder / STEP_FILE)
    return one_of(data.get("step"), STEPS) or STEPS[0] if isinstance(data, dict) else STEPS[0]


def served(folder: Path) -> dict:
    """Args:
        folder: the kept directory client/cloud_agents.py writes CLOUD_FILE
            into on the host; the hub only reads it and asks GitHub nothing.

    Returns:
        {t, checked, error, lanes, more, accounts, rules, step}: the epoch of
        the last list GitHub answered for and of the last run, why that run
        brought none, lane_of() of at most LANES_LIMIT cloud agents, how many
        pull requests are not listed, accounts_of(), rules_in() and
        step_in(); lanes is None while the file is missing, unreadable or of
        another version.
    """
    around = {"rules": rules_in(folder), "step": step_in(folder)}
    data = read_json(folder / CLOUD_FILE)
    if not isinstance(data, dict) or data.get("version") != VERSION or not isinstance(data.get("lanes"), list):
        return {**NEVER, **around}
    lanes = [lane for raw in data["lanes"][:LANES_LIMIT] if (lane := lane_of(raw)) is not None]
    return {
        "t": epoch(data.get("t")), "checked": epoch(data.get("checked")), "error": trouble(data.get("error")), "lanes": lanes, "more": amount(data.get("more")),
        "accounts": accounts_of(data.get("accounts")), **around,
    }
