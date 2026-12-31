"""Args:
    The pull requests and requirements a question card is about (requirement
    457).

Returns:
    subjects() (what a card names) and twins() (the other cards that name one
    of these too).
"""

from __future__ import annotations

import re

from .cardrules import DAY, SETTINGS, lines_of
from .choosing import decision_status
from .prdiffs import pr_refs

REQUIREMENT = re.compile(rf"\b(?:{'|'.join(SETTINGS['requirement'])})\s+#?(\d{{1,4}})\b|\bdocs/requirements/(\d{{1,4}})-", re.IGNORECASE)
TITLE_SHOWN = 120


def pulls(texts: list[str], directory: str) -> set[str]:
    return {f"pull request {pr_refs.pr_key(ref['owner'], ref['repo'], ref['number'])}" for ref in pr_refs.refs(texts, directory)}


def subjects(question: str, options: list[dict], multi: bool) -> set[str]:
    """Args:
        options: the options of the card; those of a multi card are a list to
            tick, so what one of them names is not what the card is about.

    Returns:
        "pull request owner/repo#7" and "requirement 457" for each one named.
    """
    rows = [] if multi else [option["row"] for option in options if isinstance(option.get("row"), dict)]
    found = pulls([question], "").union(*(pulls([str(row.get("command"))], str(row.get("dir"))) for row in rows))
    return found | {f"requirement {int(number or path)}" for number, path in REQUIREMENT.findall(question)}


def shown(card: str, asker: str, state: str, title: str) -> dict:
    return {"id": card, "agent": asker, "state": state, "title": "".join(lines_of(title)[:1])[:TITLE_SHOWN]}


def twins(named: set[str], decisions: list[dict], rows: list[dict], now: float) -> list[dict]:
    """Args:
        named: subjects() of the new card.
        decisions: every stored decision.
        rows: the open operator rows, as register.operator_row() reads them.

    Returns:
        {subject, id, agent, state, title} of the cards about one of named,
        the open ones first and the newest before the older: a decision that
        waits or was asked in the last SETTINGS["recent_days"] days, none its
        agent took back, and a row whose command names the pull request.
    """
    found = []
    for record in sorted(decisions, key=lambda record: record["created_ts"], reverse=True):
        state = decision_status(record, now)
        if state != "pending" and (record["status"] == "withdrawn" or now - record["created_ts"] > SETTINGS["recent_days"] * DAY):
            continue
        same = named & subjects(record["question"], record["options"], bool(record.get("multi")))
        found += [{"subject": min(same), **shown(record["id"], record["agent"], "open" if state == "pending" else state, record["question"])}] if same else []
    for row in rows:
        same = named & pulls([row["command"]], row["directory"])
        found += [{"subject": min(same), **shown(row["task"], "", "open", row["command"])}] if same else []
    return sorted(found, key=lambda card: card["state"] != "open")
