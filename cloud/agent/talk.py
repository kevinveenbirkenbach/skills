"""The form in which a cloud agent and the laptop talk below a pull request, and whose words count."""

from __future__ import annotations

import datetime
import json
import re
import textwrap

MARK = "<!-- cloud-agent:"
LIMIT = 20_000
TAKEOVER = "takeover"
KINDS = ("say", "answer", "handover", TAKEOVER, "stop", "go")
SWITCHES = ("stop", "go")
IDENT = re.compile(r"m-[0-9a-f]{12}")
COMMIT = re.compile(r"[0-9a-f]{40}")
TYPED = "Operator (typed)"


def clock(at: float) -> str:
    return datetime.datetime.fromtimestamp(at, datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def moment(text: str) -> float:
    return datetime.datetime.fromisoformat(text).timestamp()


def headed(kind: str, data: dict, text: str) -> str:
    """Returns:
        A comment whose first three lines a program reads and whose rest is
        for people; nothing inside data can end those three lines.
    """
    line = json.dumps(data, ensure_ascii=False)
    for char in "<>&":
        line = line.replace(char, f"\\u{ord(char):04x}")
    return f"{MARK}{kind}\n{line}\n-->\n{text}"


def head(body: str, kind: str) -> dict | None:
    lines = body.replace("\r\n", "\n").split("\n", 3)
    if len(lines) < 3 or lines[0] != f"{MARK}{kind}" or lines[2] != "-->":
        return None
    try:
        data = json.loads(lines[1])
    except ValueError:
        return None
    return data if isinstance(data, dict) and data.get("v") == 1 else None


def below(body: str) -> str:
    return body.replace("\r\n", "\n").split("\n", 3)[-1].strip()


def typed(comment: dict) -> dict | None:
    """Returns:
        What the operator typed by hand; quoted lines are somebody else's
        words and go.
    """
    own = "\n".join(line for line in (comment.get("body") or "").splitlines() if not line.lstrip().startswith(">")).strip()
    return {"id": f"c{comment['id']}", "kind": "say", "from": TYPED, "answers": None, "text": own, "number": comment["id"], "at": comment["created_at"]} if own else None


def counts(data: dict | None, doubted: bool) -> bool:
    """Args:
        data: the head of a message, None for a comment without one.
        doubted: whether somebody else may have written it.
    """
    if data is None or data.get("kind") not in KINDS or not IDENT.fullmatch(str(data.get("id"))):
        return False
    if data["kind"] == TAKEOVER and not COMMIT.fullmatch(str(data.get("answers"))):
        return False
    return data["kind"] == "stop" or not doubted


def message(comment: dict, operator: int, shared: bool, trusted: bool) -> dict | None:
    """Args:
        comment: a comment as GitHub lists it.
        operator: the number of the operator's GitHub account.
        shared: whether this agent writes with that account too; nobody can
            tell then who wrote a comment, so only a stop counts.
        trusted: whether the settings let a message with a head count there
            all the same, for a test with a single agent.

    Returns:
        {id, kind, from, answers, text, number, at} of a message of the
        operator or of the laptop, None for every other comment; answers of a
        take-over is its commit. An edited one counts only as a stop: whoever
        may write to a repository may edit the comments of others.
    """
    body, edited = comment.get("body") or "", comment.get("updated_at") != comment.get("created_at")
    if (comment.get("user") or {}).get("id") != operator:
        return None
    if not body.startswith(MARK):
        return None if shared or edited else typed(comment)
    data = head(body, "message")
    if not counts(data, edited or (shared and not trusted)):
        return None
    return {"id": data["id"], "kind": data["kind"], "from": str(data.get("from")), "answers": data.get("answers"), "text": below(body), "number": comment["id"], "at": comment["created_at"]}


def spoken(found: dict) -> str:
    """Returns:
        The message for the agent; its head is one line and its text is set
        in, so no line of it can pass for a head this tool wrote.
    """
    about = f" {'of' if found['kind'] == TAKEOVER else 'to'} {found['answers']}" if found["answers"] else ""
    line = " ".join(f"--- message {found['id']}: {found['kind']}{about}, from {found['from']}".split())
    return f"{line}\n{textwrap.indent(found['text'], '  ')}\n---"
