from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from hub_support import runner, signing

github_actions = runner.github_actions
github_sources = runner.github_owners.github_sources
REPO = "infinito-nexus/core"
HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
MOVED = "f" * 40
BODY = 'Looks good; $(rm -rf ~) `id` && echo "pwned"\nsecond line'
COMMENTS = [{"path": "roles/web-app-nextcloud/vars/main.yml", "line": 0, "body": "pin the digest"}, {"path": "roles/web-app-nextcloud/README.md", "line": 4, "body": "typo"}]
OWNERS = ["infinito-nexus", "kevinveenbirkenbach"]
TITLE = "Pin the Nextcloud image"
BUS = {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent/bus"}


def answering(notify: Path, answer: str) -> None:
    """Args:
        notify: a hub/github/notify-send.sh stub.
        answer: the line it prints, as notify-send --wait prints the clicked action.
    """
    notify.with_name("answer.txt").write_text(f"{answer}\n", encoding="utf-8")


@dataclass(frozen=True)
class Asked:
    action: str
    target: str = "pr"
    number: int = 301
    body: str = ""
    comments: list | None = None
    labels: list | None = None
    head: str | None = None
    base: str = "main"


def item(*args: object, **kwargs: object) -> dict:
    """Args:
        args, kwargs: the fields of Asked.
    """
    asked = Asked(*args, **kwargs)
    headed = asked.action in signing.GITHUB_HEADED
    head = HEAD if asked.head is None and headed else asked.head or ""
    return signing.github_item(signing.GithubItem(asked.action, REPO, asked.number, asked.target, head, asked.base if headed else "", asked.body, asked.comments or [], asked.labels or []))


def sample(head: str, checks: str) -> dict:
    return {
        "version": 1, "t": 1, "checked": 1, "viewer": "kevinveenbirkenbach", "owners": OWNERS, "error": "", "skipped": "", "rate": {},
        "prs": [{"kind": "pr", "repo": REPO, "number": 301, "url": f"https://github.com/{REPO}/pull/301", "title": TITLE, "author": "alice", "labels": ["dependencies"],
                 "created": "2026-11-20T08:00:00Z", "updated": "2026-11-29T09:00:00Z", "pushed": "2026-11-28T10:00:00Z", "draft": False, "review_decision": "REVIEW_REQUIRED", "checks": checks,
                 "base": "main", "head": "update/nextcloud-pin", "sha": head, "files": 2, "infinito": True, "sources": ["waits"], "waits": ["review_requested"], "paths": []}],
        "issues": [{"kind": "issue", "repo": REPO, "number": 400, "url": f"https://github.com/{REPO}/issues/400", "title": "Nextcloud drifts", "author": "alice", "labels": ["bug"],
                    "created": "2026-11-20T08:00:00Z", "updated": "2026-11-29T09:00:00Z", "infinito": True, "sources": ["waits"], "waits": ["assigned"], "assignees": [], "prs": []}],
    }


class Gh:
    """Args:
        answers: "METHOD endpoint" -> (code, parsed body or error line); a
            --paginate read whose body is a list prints each page.
    """

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.calls: list[tuple[list[str], object]] = []

    def __call__(self, argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        self.calls.append((argv, None if stdin is None else json.loads(stdin)))
        method, endpoint = (argv[2], argv[3]) if argv[1] == "--method" else ("GET", argv[2] if argv[1] == "--paginate" else argv[1])
        code, body = self.answers.get(f"{method} {endpoint}", (1, "gh: Not Found (HTTP 404)"))
        if code:
            return code, "", body
        return 0, "".join(json.dumps(page) for page in body) if isinstance(body, list) and argv[1] == "--paginate" else json.dumps(body), ""

    def writes(self) -> list[tuple[list[str], object]]:
        return [call for call in self.calls if call[0][1] == "--method"]


class Confirmer:
    def __init__(self, given: bool) -> None:
        self.given = given
        self.texts: list[str] = []

    def __call__(self, text: str) -> tuple[bool, str]:
        self.texts.append(text)
        return (True, "") if self.given else (False, f"{github_actions.ON_HOST}: denied; nothing was sent")


def answers(head: str, red: bool) -> dict:
    return {
        f"GET repos/{REPO}/pulls/301": (0, {"state": "open", "head": {"sha": head}, "base": {"ref": "main"}}),
        f"GET repos/{REPO}/commits/{HEAD}/check-runs?per_page=100": (0, {"total_count": 2, "check_runs": [{"name": "lint", "status": "completed", "conclusion": "failure" if red else "success"}, {"name": "unit", "status": "completed", "conclusion": "skipped"}]}),
        f"GET repos/{REPO}/commits/{HEAD}/status": (0, {"state": "success", "total_count": 1}),
        f"GET repos/{REPO}": (0, {"allow_merge_commit": False, "allow_squash_merge": True, "allow_rebase_merge": True}),
        f"POST repos/{REPO}/pulls/301/reviews": (0, {"id": 1}),
        f"POST repos/{REPO}/issues/400/comments": (0, {"id": 2}),
        f"PATCH repos/{REPO}/issues/400": (0, {"state": "closed"}),
        f"PUT repos/{REPO}/pulls/301/merge": (0, {"merged": True}),
        f"POST repos/{REPO}/issues/301/labels": (0, []),
        f"DELETE repos/{REPO}/issues/301/labels/needs%20review": (0, []),
    }
