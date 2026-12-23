"""The five skills a pull request of a cloud agent names before it may merge (requirement 441)."""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from types import ModuleType

PARALLEL = Path(__file__).resolve().parents[2] / "kvb-org-parallel"
LISTED = PARALLEL / "cloud-repositories.json"
TALK = PARALLEL / "scripts" / "cloudtalk.py"
SKILLS = ("kvb-code-review", "kvb-check-security", "kvb-code-clean", "kvb-check-legal", "kvb-create-requirement")
NOTED = ("open", "not-needed")
BRANCH = re.compile(r"(?:cloud|claude)/.+")
MARK = "<!-- cloud-agent:"
HIDDEN = re.compile(r"[\x00-\x20\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]+")
NOTE_CHARS = 200
EARLIER = "duty from before the duty: no status comment names the five skills -"


def people() -> tuple[str, str]:
    """Returns:
        The logins of the cloud user and of the operator; ("", "") while
        LISTED is missing or broken.
    """
    try:
        found = json.loads(LISTED.read_text(encoding="utf-8"))
        return str(found["cloud_login"]), str(found["operator"]["login"])
    except (OSError, ValueError, KeyError, TypeError):
        return "", ""


def talk() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_cloud_duty_talk", TALK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def author(node: dict) -> str:
    return (node.get("author") or {}).get("login") or "ghost"


def message(node: dict) -> bool:
    """Returns:
        Whether the operator's side sent this comment to the cloud agent: it
        is an order with its own read and answered marks, no review.
    """
    return (node.get("body") or "").startswith(MARK) and author(node) == people()[1]


def shown(text: object) -> str:
    return HIDDEN.sub(" ", text).strip()[:NOTE_CHARS] if isinstance(text, str) else ""


def verdict(name: str, rows: list, head: str) -> tuple[str, str]:
    """Args:
        name: one of SKILLS.
        rows: the skills the status names.
        head: the last commit of the pull request.

    Returns:
        (refusal, note), either "": the last row of the skill for head counts.
    """
    ran = [row for row in rows if isinstance(row, dict) and row.get("name") == name and row.get("commit") == head]
    if not ran:
        return f"duty {name} not named for the last commit {head[:12]} -", ""
    result, note = ran[-1].get("result"), shown(ran[-1].get("note"))
    if result == "clean":
        return "", ""
    if result not in NOTED:
        return f"duty {name} has no known result -", ""
    if not note:
        return f"duty {name} is {result} without a note -", ""
    return "", f"duty {name} {result}: {note}"


def owed(status: dict, head: str) -> tuple[list[str], list[str]]:
    """Returns:
        (refusals, notes) of the five skills in the status for the commit head.
    """
    rows = status.get("skills")
    if not isinstance(rows, list):
        return ["duty the status comment is broken -"], []
    found = [verdict(name, rows, head) for name in SKILLS]
    return [refusal for refusal, _ in found if refusal], [note for _, note in found if note]


def judged(pull: dict) -> tuple[list[str], list[str]]:
    """Returns:
        (refusals, notes) of the pull request, both empty for one no cloud
        agent wrote. Agents also worked under the operator's name, on their
        own branches: such a pull request without a status is only noted.
    """
    (cloud, operator), login = people(), author(pull)
    branch = bool(BRANCH.fullmatch(pull.get("headRefName") or ""))
    if not cloud:
        return ([f"duty {LISTED.name} does not name the cloud user -"] if branch else []), []
    if login != cloud and not (branch and login == operator):
        return [], []
    status = talk().status_of(pull["comments"]["nodes"], login)
    if not status:
        return ([], [EARLIER]) if login == operator else (["duty no status comment names the five skills -"], [])
    return owed(status, pull["headRefOid"])


def refusals(pull: dict) -> list[str]:
    return judged(pull)[0]


def notes(pull: dict) -> list[str]:
    return judged(pull)[1]
