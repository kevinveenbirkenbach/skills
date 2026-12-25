"""What the brief, the start log and the commits of a cloud agent tell (requirements 423 and 438)."""

from __future__ import annotations

import re
from pathlib import Path

from cloudpulls import BRANCH, epoch, key_of
from cloudtalk import NOTE_CHARS, OPERATOR, WORD_CHARS, plain

TOPIC_CHARS = 80
MESSAGE_CHARS = 8000
SUBAGENTS = 12
OWNERS = {
    "core-perf": "Main 2.0", "core-tests-perf": "Test", "core-test-audit": "Test", "core-vpn-proof": "Walle Support", "core-romm": "Walle Support",
    "walle-core-review": "Walle Support", "horizon-tile-proof": "Cosmos",
}
SESSION = re.compile(r"(https://claude\.ai/code/(?:session|cse)_[A-Za-z0-9]{8,64})(?![A-Za-z0-9_-])")
STARTED = re.compile(r"^Script started on (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d[+-]\d\d:\d\d)")
ACCOUNT = re.compile(r'^Script started on .*\[ACCOUNT="(account-[1-9][0-9]*)"')
FAILED = re.compile(r"^failed: (.+)$", re.MULTILINE)
PART = r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*"
TOPIC = re.compile(PART)
PREFIXES = ("feature", "fix", "update", "chore", "documentation", "agent")
OWN_BRANCH = rf"(?:{'|'.join(PREFIXES)})(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)+"
NAMED = re.compile(rf"^branch:?[ \t]+`?({OWN_BRANCH})", re.IGNORECASE | re.MULTILINE)
WORD = re.compile(r"[A-Za-z0-9]+(?:[._][A-Za-z0-9]+)*")
REPOSITORY = re.compile(r"^(?:repository:|task \S+ in)\s*([\w.-]+/[\w.-]+)", re.IGNORECASE | re.MULTILINE)
OWNER = re.compile(r"^owner:[ \t]*(.+)$", re.IGNORECASE | re.MULTILINE)
MODEL = re.compile(r"^model(?: and effort)?:\s*([^.\n]+(?:\.\d+[^.\n]*)?)", re.IGNORECASE | re.MULTILINE)
GOAL = re.compile(r"^(?:goal:?[ \t]*\n+|task \S+ in \S+:[ \t]*)(.+)$", re.IGNORECASE | re.MULTILINE)
WRAPPED = r"[ \t,;:.–\u2014-]*(.*(?:\n(?![\w-]+:).*\S.*)*)"
PROGRESS = re.compile(rf"^progress:[ \t]*(\d{{1,3}})[ \t]*/[ \t]*(\d{{1,3}})\b{WRAPPED}", re.IGNORECASE | re.MULTILINE)
SUBAGENT = re.compile(rf"^subagent:[ \t]*(running|done|failed)\b{WRAPPED}", re.IGNORECASE | re.MULTILINE)
NEEDED = re.compile(rf"^needs-owner:{WRAPPED}", re.IGNORECASE | re.MULTILINE)
NOTHING_ASKED = re.compile(r"(?:no|none|nothing|n/a)?(?:[.,;:!]| [–\u2014-] |$)", re.IGNORECASE)


def matched(pattern: re.Pattern, text: str) -> str:
    found = pattern.search(text)
    return found.group(1).strip() if found else ""


def content(file: Path) -> str:
    """Returns:
        The text of file, "" for a link and for anything but a file: every
        agent may write into a round, and the hub's timer reads it.
    """
    return file.read_text(encoding="utf-8", errors="replace") if file.is_file() and not file.is_symlink() else ""


def briefs_in(rounds: list[Path]) -> list[Path]:
    """Returns:
        The briefs of the lanes in rounds: a text file whose name is a topic
        and that names a repository.
    """
    return [brief for folder in rounds for brief in sorted(folder.glob("*.txt")) if TOPIC.fullmatch(brief.stem) and REPOSITORY.search(content(brief))]


def owner_of(topic: str, text: str) -> str:
    return plain(matched(OWNER, text), WORD_CHARS) or (OWNERS[topic] if topic in OWNERS else re.split(r"[._-]", topic)[0])


def branch_of(topic: str, text: str) -> str:
    """Returns:
        The branch the brief names, cloud/<topic> for one from before the
        names of 2026-12-23.
    """
    named = matched(NAMED, text)
    return named if named else f"cloud/{topic}"


def lane_of(brief: Path) -> dict:
    """Returns:
        What the brief of one lane says and what its start log holds: topic,
        branch, owner, repository, model, goal, account, url, start and reason.
    """
    text, log = content(brief), content(brief.parent / "logs" / f"{brief.stem}.log")
    url, failed = matched(SESSION, log), FAILED.findall(log)
    reason = failed[-1] if failed else f"no session address in logs/{brief.stem}.log"
    return {
        "topic": brief.stem, "branch": branch_of(brief.stem, text), "owner": owner_of(brief.stem, text), "repository": matched(REPOSITORY, text),
        "model": plain(matched(MODEL, text), WORD_CHARS), "goal": plain(matched(GOAL, text), NOTE_CHARS), "account": matched(ACCOUNT, log),
        "url": url, "start": epoch(matched(STARTED, log)), "reason": "" if url or not log else plain(reason, WORD_CHARS), "round": True, "answerable": bool(url),
    }


def lane_for(pull: dict, lanes: list[dict]) -> dict | None:
    """Returns:
        The lane of a round whose branch an open pull request comes from.
    """
    repository, _ = key_of(pull)
    fits = (lane for lane in lanes if lane["repository"].lower() == repository and (pull["headRefName"] == lane["branch"] or re.fullmatch(rf"claude/{re.escape(lane['topic'])}-[A-Za-z0-9]+", pull["headRefName"])))
    return next(fits, None)


def lane_alone(pull: dict, topic: str) -> dict:
    """Returns:
        The keys of lane_of() for an agent no round knows.
    """
    return {
        "topic": topic, "branch": plain(pull["headRefName"], WORD_CHARS), "owner": owner_of(topic, ""), "repository": pull["repository"]["nameWithOwner"], "model": "", "goal": plain(pull["title"], NOTE_CHARS), "account": "",
        "url": "", "start": epoch(pull["createdAt"]), "reason": "", "round": False, "answerable": False,
    }


def topic_for(pull: dict, before: str, taken: set[str]) -> str:
    """Args:
        before: its topic in the last list, "" for a new one.
        taken: the topics others have.

    Returns:
        The name of its branch as a topic nobody else has: two repositories
        may use one, and it names row, card and radio post of the agent.
    """
    branch = BRANCH.fullmatch(pull["headRefName"])
    name = before or "-".join(WORD.findall(branch.group(1) if branch else pull["headRefName"]))[:TOPIC_CHARS].rstrip("._-")
    if not name:
        name = "pull"
    while name in taken:
        name = f"{name}-{pull['number']}"
    return name


def told_by(message: str) -> dict:
    """Returns:
        {step, subagents, questions}: what an agent without a status tells at
        the end of a commit message; None and [] for what it does not.
    """
    tail = message[-MESSAGE_CHARS:]
    steps = [{"done": int(done), "total": int(total), "text": plain(text, WORD_CHARS)} for done, total, text in PROGRESS.findall(tail) if int(done) <= int(total) > 0]
    helpers = [{"state": state.lower(), "text": plain(text, WORD_CHARS)} for state, text in SUBAGENT.findall(tail)]
    asked = [plain(text, NOTE_CHARS) for text in NEEDED.findall(tail)][-1:]
    return {
        "step": steps[-1] if steps else None, "subagents": [helper for helper in helpers if helper["text"]][:SUBAGENTS],
        "questions": [{"id": "", "to": OPERATOR, "kind": None, "text": text, "way": "", "asked": None} for text in asked if not NOTHING_ASKED.match(text)],
    }
