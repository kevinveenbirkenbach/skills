"""Decide whether a new state may be used; nothing is installed."""

from __future__ import annotations

import re
from fnmatch import fnmatchcase
from typing import NamedTuple

from hub import Hub, Unread
from pins import FOREIGN, OPERATOR, Fork
from standing import UNREADABLE, judged

YES, NO, ASK = "yes", "no", "needs the operator"
TOOL = "tool"
AREAS = (TOOL, "charter", "access", "secrets", "box", "deploy")
GUARDED = {
    "access", "charter", "soul", "secret", "secrets", "credential", "credentials", "vault", "vaults", "env", "envs",
    "deploy", "deployment", "deployments", "inventory", "inventories",
}
MOST_FILES = 300
QUIET = ("neutral", "skipped")


class Wish(NamedTuple):
    """Args:
        commit: the new state.
        current: the commit in use, which stays the way back.
        area: one of AREAS, what the state is for.
    """

    commit: str
    current: str
    area: str


def red(hub: Hub, fork: Fork, commit: str) -> str:
    """Returns:
        Why the CI of exactly this commit is not green, "" when it is.
    """
    runs = hub.pages(f"repos/{fork.upstream}/commits/{commit}/check-runs?filter=latest", "check_runs")
    states = hub.pages(f"repos/{fork.upstream}/commits/{commit}/status?", "statuses")
    runs += hub.pages(f"repos/{fork.upstream}/actions/runs?head_sha={commit}", "workflow_runs")
    results = [row["conclusion"] if row["status"] == "completed" else "running" for row in runs] + [row["state"] for row in states]
    bad = sorted({str(result) for result in results if result != "success" and result not in QUIET})
    if bad:
        return f"CI of this commit is not green: {', '.join(bad)}"
    return "" if "success" in results else "this commit has no CI result"


def guards(path: str, patterns: list[str]) -> bool:
    """Args:
        path: a path in lower case.

    Returns:
        Whether a folder or the file has a word of GUARDED in its name, one
        that ends in vault, or path fits a pattern of the settings.
    """
    words = re.split(r"[^a-z0-9]+", path)
    return any(word in GUARDED or word.endswith("vault") for word in words) or any(fnmatchcase(path, pattern) for pattern in patterns)


def touched(files: list[dict], fork: Fork) -> str:
    if len(files) >= MOST_FILES:
        return f"{MOST_FILES} or more changed files, GitHub does not name them all"
    patterns = [pattern.lower() for pattern in fork.guarded]
    for row in files:
        for path in filter(None, (row["filename"], row.get("previous_filename"))):
            if guards(path.lower(), patterns):
                return f"changes {path}"
    return ""


def weighed(hub: Hub, fork: Fork, wish: Wish) -> tuple[str, str]:
    seen = judged(hub, fork)
    if seen.status == UNREADABLE:
        return NO, seen.reason
    if wish.commit == wish.current:
        return NO, "this commit is in use already"
    if hub.read(f"repos/{fork.upstream}/compare/{wish.commit}...{seen.upstream_sha}?per_page=1")["behind_by"]:
        return NO, f"the commit is not on {fork.branch} of {fork.upstream}"
    step = hub.read(f"repos/{fork.upstream}/compare/{wish.current}...{wish.commit}?per_page=1")
    if step["behind_by"]:
        return NO, "the commit does not build on the one in use"
    guarded = touched(step["files"], fork)
    if guarded:
        return ASK, guarded
    why = red(hub, fork, wish.commit) if fork.use == FOREIGN else ""
    return (NO, why) if why else (YES, "CI of this commit is green" if fork.use == FOREIGN else "own project")


def decided(hub: Hub, fork: Fork, wish: Wish) -> dict:
    if wish.area != TOOL or fork.use == OPERATOR:
        answer, reason = ASK, f"{wish.area if wish.area != TOOL else fork.name} is the operator's"
    else:
        try:
            answer, reason = weighed(hub, fork, wish)
        except Unread as error:
            answer, reason = NO, str(error)
    return {"project": fork.name, "answer": answer, "reason": reason, "commit": wish.commit, "fallback": wish.current}
