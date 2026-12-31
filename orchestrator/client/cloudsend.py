"""Returns:
    The one door from this laptop to the pull request of a cloud agent
    (requirement 435): composed() and signed_body() write a message in the
    form a cloud agent reads, refusal() says why one stays here, send() posts
    each as one comment and keeps a line about it, never its text.
"""

from __future__ import annotations

import fcntl
import hashlib
import importlib.util
import json
import os
import re
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Protocol

import signing

OPERATOR = "Operator"
HUB = "Hub"
MARK = "<!-- cloud-agent:message"
SAYS = {"say": "writes", "answer": "answers", "handover": "asks for a handover", "takeover": "takes this draft over from commit", "stop": "stops this work", "go": "lets this work go on"}
NAMING = ("answer", "takeover")
LIMIT = signing.GITHUB_BODY_LIMIT
HOURLY = 30
HOUR = 3600
KEPT = 30 * 86400
SKEW = 86400
PAGE = 100
PAUSE = 60
SENT, FAILED, UNKNOWN, WAITING, TRYING = "sent", "failed", "unknown", "waiting", "trying"
NO_GH = 127
DETECTOR = Path.home() / ".agents" / "skills" / "kvb-check-leaks" / "scripts" / "public_text.py"
NO_DETECTOR = "no message leaves this host: kvb-check-leaks is not installed, so nobody can look for passwords"
STATUS = re.compile(r"HTTP (\d{3})")
SLOW_DOWN = re.compile(r"(?i)rate limit|abuse|wait a few minutes")
RETRY = re.compile(r"(?im)^retry-after:\s*(\d+)")
MARKUP = re.compile(r"([\\`*_\[\]<>&#|~@])")


class Tools(Protocol):
    gh: Callable[[list[str], str | None], tuple[int, str, str]]
    now: Callable[[], float]


def detector() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_cloudsend_leaks", DETECTOR)
    if spec is None or not DETECTOR.is_file():
        raise signing.Refused(NO_DETECTOR)
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


def leaks(text: str) -> list[str]:
    return detector().leaks(text)


def published(text: str, answers: str | None) -> str:
    """Returns:
        Why the words may not go into a public comment, or "".
    """
    found = leaks(text)
    if found:
        return f"the text would publish a secret: {'; '.join(found)}"
    return "the id of the question looks like a secret" if answers and leaks(answers) else ""


def written(kind: str, sender: str, text: str, answers: str | None) -> tuple[str, str]:
    """Returns:
        A new id and the comment: its first three lines for the program of
        the cloud agent, the rest for people. A comment that starts inside
        the text would hide the rest of it on GitHub, so its start is shown
        as the characters it is made of.
    """
    text = text.replace("\r\n", "\n").strip()
    if kind not in SAYS or (kind in NAMING) != (answers is not None) or not text:
        raise signing.Refused("a message needs a text and a kind; an answer names its question, a take-over its commit, and nothing else names one")
    problem = signing.hidden_problem(text, "text")
    if problem:
        raise signing.Refused(problem)
    number = f"m-{secrets.token_hex(6)}"
    head = json.dumps({"v": 1, "id": number, "kind": kind, "from": sender, "answers": answers})
    for char in "<>&":
        head = head.replace(char, f"\\u{ord(char):04x}")
    shown = " ".join([f"**{MARKUP.sub(r'\\\1', sender)}**", SAYS[kind], *([MARKUP.sub(r"\\\1", answers)] if answers else [])])
    body = f"{MARK}\n{head}\n-->\n{shown}:\n\n{text.replace('<!--', '&lt;!--')}"
    if len(body) > LIMIT:
        raise signing.Refused(f"the comment would hold {len(body)} characters, at most {LIMIT} are read")
    return number, body


def signed_body(kind: str, text: str, answers: str | None) -> tuple[str, str]:
    """Args:
        kind, text, answers: words whose signature the caller has checked.

    Returns:
        written() under the name of the operator.
    """
    return written(kind, OPERATOR, text, answers)


def composed(kind: str, sender: str, text: str, answers: str | None) -> tuple[str, str]:
    """Args:
        sender: the bound name of an agent on this laptop, or HUB for what a
            program of this host asks by itself.

    Returns:
        written() under that name; signing.Refused for one that could be
        taken for the operator.
    """
    problem = None if sender == HUB else signing.cloud_sender_problem(sender)
    if problem:
        raise signing.Refused(problem)
    return written(kind, sender, text, answers)


def rows(text: str) -> list[dict]:
    found = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and isinstance(row.get("at"), int | float):
            found.append(row)
    return found


def read(ledger: Path) -> list[dict]:
    try:
        return rows(ledger.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def noted(ledger: Path, mail: dict, result: str, now: float) -> None:
    """Returns:
        Nothing; adds one line about the message, without its text, and drops
        every line older than KEPT, both under one lock.
    """
    row = {"at": now, "sender": mail["sender"], "repo": mail["repo"], "number": mail["number"], "id": mail["id"], "kind": mail["kind"], "sha256": hashlib.sha256(mail["text"].encode()).hexdigest(), "result": result}
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with open(os.open(ledger, os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600), "r+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        old = rows(handle.read())
        kept = [entry for entry in old if now - entry["at"] < KEPT]
        if len(kept) < len(old):
            handle.seek(0)
            handle.truncate()
            handle.writelines(json.dumps(entry) + "\n" for entry in kept)
        handle.write(json.dumps(row) + "\n")


def refusal(message: dict, pull: dict, ledger: Path, now: float) -> str:
    """Args:
        message: {text, sender} of an agent on this laptop.
        pull: the pull request as GitHub describes it.

    Returns:
        Why the message stays here, or "".
    """
    problem = published(message["text"], None)
    if problem:
        return problem
    if pull.get("state") != "open":
        return "the pull request is closed"
    sent = {row.get("id") for row in read(ledger) if row.get("sender") == message["sender"] and now - row["at"] < HOUR and row.get("result") != FAILED}
    return f"{HOURLY} messages went out under this name within the last hour, wait for the next one" if len(sent) >= HOURLY else ""


def listed(place: str, tools: Tools, since: str) -> list | None:
    """Returns:
        Every comment of the pull request from since on, None without an
        answer to one of the pages.
    """
    rows, page = [], 0
    while len(rows) == PAGE * page:
        page += 1
        code, out, _ = tools.gh(["api", f"{place}?per_page={PAGE}&since={since}&page={page}"], None)
        try:
            found = json.loads(out) if code == 0 else None
        except ValueError:
            found = None
        if not isinstance(found, list):
            return None
        rows += found
    return rows


def standing(mail: dict, tools: Tools, since: float) -> str | None:
    """Args:
        since: when it was tried first, by the clock of this host, which may
            be wrong by hours.

    Returns:
        SENT when a comment with the id of the message stands on the pull
        request already, None when none does, UNKNOWN without an answer.
    """
    found = listed(f"repos/{mail['repo']}/issues/{mail['number']}/comments", tools, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since - SKEW)))
    if found is None:
        return UNKNOWN
    head = f'"id": "{mail["id"]}"'
    return SENT if any(str(row.get("body")).startswith(MARK) and head in str(row["body"]).split("-->", 1)[0] for row in found if isinstance(row, dict)) else None


def judged(code: int, out: str, err: str) -> tuple[str, str]:
    """Returns:
        What became of a posted comment and why: FAILED is GitHub's own no,
        UNKNOWN an answer that never came, WAITING a request to slow down.
    """
    lines = err.strip().splitlines()
    said = " ".join((lines[0] if lines else f"gh ended with {code}").split())[:300]
    status = STATUS.search(err)
    if code == 0:
        return SENT, ""
    if code != NO_GH and (status is None or status[1].startswith("5")):
        return UNKNOWN, said
    if status and status[1] in ("403", "429") and SLOW_DOWN.search(out + err):
        after = RETRY.search(out)
        return WAITING, f"GitHub takes no more comments for now, it goes on in {after[1] if after else PAUSE} seconds"
    return FAILED, said


def arrived(mail: dict, tools: Tools, ledger: Path) -> tuple[str, str] | None:
    """Returns:
        (result, reason) of an earlier try of the message, None when there
        was none or GitHub holds nothing of it.
    """
    tried = [row["at"] for row in read(ledger) if row.get("id") == mail["id"]]
    there = standing(mail, tools, min(tried)) if tried else None
    if there is None:
        return None
    noted(ledger, mail, there, tools.now())
    return there, "" if there == SENT else "GitHub does not say whether it arrived"


def one(mail: dict, tools: Tools, ledger: Path) -> tuple[str, str]:
    """Returns:
        (result, reason) of one message. One that was tried before may have
        arrived although nobody heard so: it is looked for first, and the
        line of a try is written before the try. A stop or go holds fixed
        words when nobody can look for secrets, so it leaves all the same.
    """
    unread = mail["kind"] in signing.CLOUD_SWITCHES and not DETECTOR.is_file()
    problem = signing.cloud_target_problem({key: mail.get(key) for key in signing.CLOUD_TARGET_KEYS}) or ("" if unread else published(mail["text"], mail["answers"]))
    if problem:
        return FAILED, problem
    earlier = arrived(mail, tools, ledger)
    if earlier is not None:
        return earlier
    noted(ledger, mail, TRYING, tools.now())
    argv = ["api", "--include", "--method", "POST", f"repos/{mail['repo']}/issues/{mail['number']}/comments", "--input", "-"]
    result, reason = judged(*tools.gh(argv, json.dumps({"body": mail["body"]})))
    noted(ledger, mail, result, tools.now())
    return result, reason


def send(messages: list[dict], tools: Tools, ledger: Path) -> list[dict]:
    """Args:
        messages: each {repo, number, topic} of the pull request, {id, body}
            as composed() or signed_body() gave them, and the {kind, sender,
            text, answers} they were made of.
        tools: gh, a call of gh with an argv list and its stdin, and now.
        ledger: the file of mode 600 with one line per try and result.

    Returns:
        Per message {id, result, reason}: SENT, FAILED for good, UNKNOWN or
        WAITING for the next call; GitHub's wish to slow down lets every
        later one wait, any other failure stops nothing.
    """
    results = []
    for index, mail in enumerate(messages):
        result, reason = one(mail, tools, ledger)
        results.append({"id": mail["id"], "result": result, "reason": reason})
        if result == WAITING:
            return [*results, *({"id": later["id"], "result": WAITING, "reason": reason} for later in messages[index + 1:])]
    return results
