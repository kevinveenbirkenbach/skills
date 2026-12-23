"""What the searches of kvb-git-merge-fix need in a cloud session: a whole clone, and pull requests over REST.

Environment:
    CLAUDE_CODE_REMOTE: `true` in a cloud session.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

BRANCHES = "'+refs/heads/*:refs/remotes/origin/*'"
PAGE = 100


class Unanswered(Exception):
    """GitHub refused or did not answer; the text is its reason."""


def cloud() -> bool:
    return os.environ.get("CLAUDE_CODE_REMOTE") == "true"


def git(repo: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, input=stdin, capture_output=True, text=True, check=False)


def shallow(repo: Path) -> str:
    """Returns:
        That the clone lacks older commits, with the command that fetches
        them; "" for a whole one.
    """
    if git(repo, "rev-parse", "--is-shallow-repository").stdout.strip() != "true":
        return ""
    return f"this clone is shallow, older commits are missing: git fetch --unshallow --tags origin {BRANCHES}"


def unfetched(repo: Path) -> str:
    """Returns:
        Which branches of origin have commits this clone does not hold, with
        the command that fetches them; "" for none.
    """
    fetch = f"git fetch --tags origin {BRANCHES}"
    asked = git(repo, "ls-remote", "--heads", "origin")
    if asked.returncode != 0:
        return f"origin does not name its branches ({asked.stderr.strip()[-200:]}); once it answers: {fetch}"
    tips = [line.split("\t") for line in asked.stdout.splitlines()]
    held = git(repo, "cat-file", "--batch-check", stdin="".join(f"{sha}\n" for sha, _ in tips)).stdout.splitlines()
    names = [ref.removeprefix("refs/heads/") for (_, ref), said in zip(tips, held, strict=True) if said.endswith(" missing")]
    return f"{len(names)} branches of origin are not fetched, such as {', '.join(names[:3])}: {fetch}" if names else ""


def rest(path: str, *header: str) -> str:
    done = subprocess.run(["gh", "api", *header, path], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise Unanswered(done.stderr.strip()[-200:])
    return done.stdout


def pages(path: str) -> list[dict]:
    found: list[dict] = []
    while len(found) % PAGE == 0:
        page = json.loads(rest(f"{path}{'&' if '?' in path else '?'}per_page={PAGE}&page={len(found) // PAGE + 1}"))
        if not page:
            break
        found += page
    return found


def pulls(slug: str) -> list[dict]:
    """Returns:
        The open pull requests in the shape `gh pr list --json
        number,files,headRefOid` prints.
    """
    return [
        {"number": pull["number"], "headRefOid": pull["head"]["sha"], "files": [{"path": one["filename"]} for one in pages(f"repos/{slug}/pulls/{pull['number']}/files")]}
        for pull in pages(f"repos/{slug}/pulls?state=open")
    ]


def diff(slug: str, number: int) -> str:
    return rest(f"repos/{slug}/pulls/{number}", "--header", "Accept: application/vnd.github.diff")
