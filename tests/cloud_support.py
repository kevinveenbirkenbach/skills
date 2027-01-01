from __future__ import annotations

import itertools
import json
import os
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path

from stubs import stub

SKILLS = Path(__file__).resolve().parents[1] / "skills"
CLOUDSTAT = SKILLS / "kvb-org-parallel" / "scripts" / "cloudstat.py"
SESSION = "https://claude.ai/code/session_01abcdefghij"
REPOSITORY = "repository: o/r"
HAND_BACK = "fix: x\n\nHand-back:\nVerdict: ready, it works\nScore: 95, 2\nEvidence: proven\nResiduals: none\nCI runs: none\nCommands: make unit\n"
CLOUD = {"login": "cloud-user", "databaseId": 4711}
OPERATOR = {"login": "kim", "databaseId": 15}
STRANGER = {"login": "mallory", "databaseId": 666}
NUMBERS = itertools.count(3_344_556_677)


def stamp(minutes_ago: float) -> str:
    return datetime.fromtimestamp(time.time() - minutes_ago * 60, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def commit(minutes_ago: float, message: str) -> dict:
    return {"committedDate": stamp(minutes_ago), "message": message}


def pull(number: int, state: str, body: str, checks: str | None, ended: float | None) -> dict:
    """Args:
        checks: the state of its last commit's checks, None without any.
        ended: the minutes since its merge or close, None while it is open.
    """
    rollup = {"state": checks} if checks else None
    return {
        "number": number, "state": state, "isDraft": state == "OPEN", "url": f"https://github.com/o/r/pull/{number}", "title": "Fix it", "body": body, "createdAt": stamp(90),
        "closedAt": None if ended is None else stamp(ended), "headRefName": "cloud/one", "headRefOid": "b" * 40, "isCrossRepository": False, "author": OPERATOR, "repository": {"nameWithOwner": "o/r"},
        "commits": {"nodes": [{"commit": {**commit(5, "feat: x"), "statusCheckRollup": rollup}}]}, "comments": {"nodes": []},
    }


def opened(number: int, branch: str, *comments: dict, **fields: object) -> dict:
    """Args:
        fields: what differs from a draft of the cloud user in o/r whose
            last push is five minutes old.

    Returns:
        An open pull request as GitHub's search finds it.
    """
    return {**pull(number, "OPEN", "## Audit\nnothing left", "SUCCESS", None), "headRefName": branch, "author": CLOUD, "comments": {"nodes": list(comments)}, **fields}


def answer(own: list[dict], named: dict[str, list[dict]], pulls: list[dict]) -> dict:
    """Args:
        own: the commits of cloud/<topic> the default branch lacks, oldest
            first; none for no such branch.
        named: the commits of each branch below claude/, newest first.

    Returns:
        What GitHub holds of one lane.
    """
    branches = [{"name": name, "target": {"history": {"nodes": commits}}, "associatedPullRequests": {"nodes": []}} for name, commits in named.items()]
    return {"defaultBranchRef": {"compare": {"commits": {"nodes": own}} if own else None}, "refs": {"nodes": branches}, "pullRequests": {"nodes": pulls}}


def program(kind: str, data: dict) -> str:
    """Returns:
        A comment as a program of the contract writes it.
    """
    line = json.dumps({"v": 1, **data}).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f"<!-- cloud-agent:{kind}\n{line}\n-->\nThe same for people."


def status(**fields: object) -> str:
    """Args:
        fields: what differs from an agent that works and asks nothing.

    Returns:
        The status comment of a cloud agent.
    """
    whole = {
        "topic": "walle-tv", "state": "working", "step": {"done": 1, "all": 2, "text": "wires the page"}, "session": SESSION, "account": "account-3", "use": None, "setup": None, "commit": "b" * 40,
        "beat": stamp(0), "questions": [], "read": [], "answered": [], "skills": [], "handover": None,
    }
    return program("status", {**whole, **fields})


def ask(question: str, **fields: object) -> dict:
    return {"id": question, "to": "laptop", "kind": None, "text": "Port 80 or 443?", "way": "I took 443.", "asked": "2026-12-23T01:00:00Z", "answered": None, **fields}


def use(week: float, measured: float, resets: float) -> dict:
    """Args:
        week: the used share of the week in percent.
        measured: how many minutes ago.
        resets: in how many minutes.
    """
    return {"week": week, "resets": stamp(-resets), "measured": stamp(measured)}


def comment(author: dict, body: str, **when: object) -> dict:
    """Args:
        when: minutes ago it was written, five unless told; edited, minutes
            ago, and editor, by whom.
    """
    told = {"minutes": 5, "edited": None, "editor": None, **when}
    at = stamp(told["minutes"])
    return {"databaseId": next(NUMBERS), "author": author, "editor": told["editor"], "createdAt": at, "updatedAt": at if told["edited"] is None else stamp(told["edited"]), "body": body}


def node_of(row: dict) -> dict:
    """Args:
        row: a comment as GitHub's REST address gives it.

    Returns:
        The same as its question gives it.
    """
    return {"databaseId": row["id"], "author": {"login": row["user"]["login"], "databaseId": row["user"]["id"]}, "editor": None, "createdAt": row["created_at"], "updatedAt": row["updated_at"], "body": row["body"]}


def listed(topic: str, **fields: object) -> dict:
    """Args:
        fields: what differs from a lane of the first account that works,
            told its step ten minutes ago and asks nothing.

    Returns:
        One lane as the GitHub timer writes it into cloud-agents.json.
    """
    now = time.time()
    return {
        "topic": topic, "owner": topic.split("-")[0], "repository": "o/r", "model": "Opus 5.6, xhigh", "goal": "The hub answers at once.", "account": "account-1", "url": SESSION, "start": now - 3600, "reason": "",
        "state": "working", "silent": False, "step": {"done": 1, "total": 2, "text": "wires the page"}, "subagents": [], "questions": [], "pushed": now - 600, "branch": f"cloud/{topic}", "told": now - 600, "beat": now - 600,
        "pull": None, "ended": None, "audit": "", "unread": False, "answerable": True, "status": None, "messages": [], **fields,
    }


def asks(text: str, **fields: object) -> dict:
    """Returns:
        An open question of listed(), one to the operator unless fields say
        otherwise.
    """
    return {"id": "", "to": "operator", "kind": None, "text": text, "way": "", **fields}


def write_list(kept: Path, lanes: list[dict], age: float, error: str, **top: object) -> None:
    """Args:
        kept: the hub's kept directory.
        lanes: listed() lanes; the read of one says when GitHub last answered
            for it.
        age: the seconds since GitHub answered last.
        error: why the last run brought no list, "" when it did.
        top: what else stands at the top of the list, such as accounts.
    """
    now, file = time.time(), kept / "github" / "cloud-agents.json"
    file.parent.mkdir(exist_ok=True)
    before = file.stat().st_mtime_ns if file.exists() else time.time_ns()
    read = {lane["topic"]: lane["read"] for lane in lanes if "read" in lane}
    file.write_text(json.dumps({"version": 2, "checked": now, "t": now - age, "error": error, "lanes": lanes, "read": read, "over": {}, "accounts": [], **top}), encoding="utf-8")
    # Exception: two lists written within one clock tick of the file system carry one stamp, and the hub reads the second as the first.
    os.utime(file, ns=(before + 1, before + 1))


class Round:
    """Args:
        council: the council root, which also holds the gh stand-in and the
            skills the script runs from.
        name: the round's folder below rows/.
    """

    def __init__(self, council: Path, name: str) -> None:
        self.council = council
        self.folder = council / "rows" / name
        (self.folder / "logs").mkdir(parents=True)
        self.answers = council / "gh-answers.json"
        self.asked = council / "gh-answers.asked"
        self.skills = council / "installed"
        self.script = self.skills / "kvb-org-parallel" / "scripts" / CLOUDSTAT.name
        if not self.script.exists():
            shutil.copytree(CLOUDSTAT.parent, self.script.parent, ignore=shutil.ignore_patterns("__pycache__"))
        stub("cloud/gh.py", council / "bin" / "gh")

    def repositories(self, *names: str) -> None:
        """Writes the list of the repositories cloud agents work in, beside the script as an install does."""
        data = {"v": 1, "operator": {"login": OPERATOR["login"], "id": OPERATOR["databaseId"]}, "cloud_login": CLOUD["login"], "repositories": [{"name": name, "invite": True} for name in names]}
        (self.script.parents[1] / "cloud-repositories.json").write_text(json.dumps(data), encoding="utf-8")

    def lane(self, topic: str, minutes_ago: float | None, printed: str, **told: str) -> Path:
        """Args:
            minutes_ago: when its start was tried, None for no log.
            printed: what the start printed, such as the session's address.
            told: head, the brief's head lines, REPOSITORY unless told, and
                account, the label its start names, none unless told.

        Returns:
            The path of its log.
        """
        told = {"head": REPOSITORY, "account": "", **told}
        (self.folder / f"{topic}.txt").write_text(f"{told['head']}\n\nGOAL\nThe hub answers at once.\n", encoding="utf-8")
        log = self.folder / "logs" / f"{topic}.log"
        if minutes_ago is not None:
            label = f'ACCOUNT="{told["account"]}" ' if told["account"] else ""
            log.write_text(f'Script started on {stamp(minutes_ago).replace("T", " ").replace("Z", "+00:00")} [{label}COMMAND="x"]\n{printed}\n', encoding="utf-8")
        return log

    def env(self, answers: dict | None, code: int) -> dict[str, str]:
        """Args:
            answers: what GitHub holds by topic, and under "?pulls" the open
                pull requests its search finds; None for no network.
            code: the exit code of gh.
        """
        self.answers.unlink(missing_ok=True)
        if answers is not None:
            self.answers.write_text(json.dumps(answers), encoding="utf-8")
        return {"PATH": f"{self.council / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.council), "FAKE_GH_ANSWERS": str(self.answers), "FAKE_GH_EXIT": str(code)}

    def questions(self) -> list[str]:
        """Returns:
            Every question the script put to GitHub, oldest first.
        """
        return [json.loads(line) for line in self.asked.read_text(encoding="utf-8").splitlines()] if self.asked.exists() else []
