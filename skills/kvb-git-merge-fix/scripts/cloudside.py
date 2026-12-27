"""Environment:
    CLAUDE_CODE_REMOTE: `true` in a cloud session.

Output:
    What the searches of kvb-git-merge-fix share: a cloud session's need of a
    whole clone and of pull requests over REST, and foreign text in one line.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

BRANCHES = "'+refs/heads/*:refs/remotes/origin/*'"
PAGE = 100
SLUG = re.compile(r"[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


class Unanswered(Exception):
    """GitHub refused or did not answer; the text is its reason."""


def cloud() -> bool:
    return os.environ.get("CLAUDE_CODE_REMOTE") == "true"


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=repo, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", check=False)


def plain(text: str) -> str:
    return "".join(char if char.isprintable() else " " for char in text)


def shallow(repo: Path) -> str:
    """Returns:
        That the clone of a cloud session lacks older commits, with the
        command that fetches them; "" for a whole one and on the laptop.
    """
    if not cloud() or git(repo, "rev-parse", "--is-shallow-repository").stdout.strip() != "true":
        return ""
    return f"this clone is shallow, older commits are missing: git fetch --unshallow --prune --tags origin {BRANCHES}"


def unfetched(repo: Path) -> str:
    """Returns:
        Which branches of origin have commits no branch of the clone of a
        cloud session reaches, with the command that fetches them; "" for none and
        on the laptop.

    Raises:
        Unanswered: origin does not name its branches.
    """
    if not cloud():
        return ""
    fetch = f"git fetch --prune --tags origin {BRANCHES}"
    asked = git(repo, "ls-remote", "--heads", "origin")
    if asked.returncode != 0:
        raise Unanswered(f"origin does not name its branches ({plain(asked.stderr.strip()[-200:])}); once it answers: {fetch}")
    tips = [line.split("\t") for line in asked.stdout.split("\n") if line]
    held = set(git(repo, "rev-list", "--branches", "--remotes").stdout.split())
    names = [plain(ref).removeprefix("refs/heads/") for sha, ref in tips if sha not in held]
    return f"{len(names)} branches of origin are not fetched, such as {', '.join(names[:3])}: {fetch}" if names else ""


def slugs(repo: Path) -> list[str]:
    """Returns:
        owner/name of origin, and of upstream where there is one: the last
        two parts of the configured address, since a cloud session reaches
        GitHub through a proxy.

    Raises:
        Unanswered: there is no origin, or an address names no repository.
    """
    addresses = {name: git(repo, "config", "--get", f"remote.{name}.url").stdout.strip() for name in ("origin", "upstream")}
    found = {name: SLUG.search(address) for name, address in addresses.items() if address or name == "origin"}
    nameless = [name for name, match in found.items() if match is None]
    if nameless:
        raise Unanswered(f"the remote {nameless[0]} names no owner and repository")
    return sorted({match[1] for match in found.values()})


def refuse(who: str, lacks: str) -> None:
    if lacks:
        print(f"{who}: {lacks}", file=sys.stderr)
        sys.exit(2)


def rest(path: str, *header: str) -> str:
    done = subprocess.run(["gh", "api", *header, path], capture_output=True, text=True, errors="replace", check=False)
    if done.returncode != 0:
        raise Unanswered(f"{path} was refused: {plain(done.stderr.strip()[-200:])}")
    return done.stdout


def pages(path: str) -> list[dict]:
    found: list[dict] = []
    while len(found) % PAGE == 0:
        said = rest(f"{path}{'&' if '?' in path else '?'}per_page={PAGE}&page={len(found) // PAGE + 1}")
        try:
            page = json.loads(said)
        except ValueError as error:
            raise Unanswered(f"{path} answered no JSON") from error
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
