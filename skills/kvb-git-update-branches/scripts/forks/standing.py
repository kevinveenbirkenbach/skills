"""Say how the default branch of a fork stands to its pinned upstream."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import NamedTuple

from hub import Hub, Unread
from pins import Fork, Settings

CURRENT, BEHIND, AHEAD, DIVERGED, UNREADABLE = "current", "behind", "ahead", "diverged", "unreadable"
IDENTITY, UNPINNED, FAILED = "identity", "unpinned", "failed"
PUSHES = ("push", "force_push", "branch_creation")
STAMP = "%Y-%m-%dT%H:%M:%SZ"


class Standing(NamedTuple):
    """Args:
        status: CURRENT, BEHIND, AHEAD, DIVERGED or UNREADABLE.
        problem: why it is UNREADABLE: IDENTITY, UNPINNED or FAILED.
        base: the commit both sides last shared.
        conflicts: files a merge cannot join, None while nobody looked.
        pull: address of the pull request inside the fork.
    """

    name: str
    upstream: str
    branch: str
    status: str
    problem: str = ""
    reason: str = ""
    upstream_sha: str = ""
    fork_sha: str = ""
    base: str = ""
    ahead: int | None = None
    behind: int | None = None
    conflicts: list[str] | None = None
    pull: str = ""


def stranger(facts: dict, fork: Fork) -> str:
    """Returns:
        What differs from the pin, "" when the fork is the expected one.
    """
    parent = facts.get("parent")
    if not facts["fork"] or parent is None:
        return f"{fork.full} is no fork any more"
    if parent["id"] != fork.id or parent["full_name"].lower() != fork.upstream.lower():
        return f"upstream is {parent['full_name']} ({parent['id']}), pinned is {fork.upstream} ({fork.id})"
    if {facts["default_branch"], parent["default_branch"]} != {fork.branch}:
        return f"default branches are {facts['default_branch']} and {parent['default_branch']}, pinned is {fork.branch}"
    return ""


def compared(hub: Hub, fork: Fork, blank: Standing) -> Standing:
    theirs, ours = hub.head(fork.upstream, fork.branch), hub.head(fork.full, fork.branch)
    seen = blank._replace(upstream_sha=theirs, fork_sha=ours)
    if theirs == ours:
        return seen._replace(status=CURRENT, base=theirs, ahead=0, behind=0)
    answer = hub.read(f"repos/{fork.upstream}/compare/{theirs}...{fork.login}:{ours}?per_page=1")
    ahead, behind = answer["ahead_by"], answer["behind_by"]
    status = DIVERGED if ahead and behind else AHEAD if ahead else BEHIND
    return seen._replace(status=status, base=answer["merge_base_commit"]["sha"], ahead=ahead, behind=behind)


def judged(hub: Hub, fork: Fork) -> Standing:
    blank = Standing(fork.name, fork.upstream, fork.branch, UNREADABLE)
    try:
        other = stranger(hub.read(f"repos/{fork.full}"), fork)
        return blank._replace(problem=IDENTITY, reason=other) if other else compared(hub, fork, blank)
    except Unread as error:
        return blank._replace(problem=FAILED, reason=str(error))
    except (KeyError, TypeError, AttributeError) as error:
        return blank._replace(problem=FAILED, reason=f"unexpected answer: {type(error).__name__}")


def pushed(hub: Hub, repo: str, default: str, since: str) -> bool:
    """Returns:
        Whether the owner pushed to another branch than the default one, which
        every sync moves.
    """
    login = repo.split("/")[0]
    rows = hub.read(f"repos/{repo}/activity?actor={login}&time_period=quarter&per_page=100")
    return any(row["activity_type"] in PUSHES and row["ref"] != f"refs/heads/{default}" and row["timestamp"] >= since for row in rows)


def is_active(hub: Hub, fork: Fork, since: str) -> bool:
    if fork.listed:
        return True
    try:
        if pushed(hub, fork.full, fork.branch, since):
            return True
        found = hub.read(f"search/issues?q=repo:{fork.upstream}+is:pr+is:open+author:{fork.login}&per_page=1")
        return found["total_count"] > 0
    except Unread:
        return True


def unpinned(hub: Hub, settings: Settings, since: str) -> list[Standing]:
    known = {name.lower() for name in settings.forks}
    rows = [row for row in hub.pages("user/repos?affiliation=owner") if row["fork"] and row["name"].lower() not in known]
    return [
        Standing(row["name"], "", row["default_branch"], UNREADABLE, UNPINNED, "active fork without a pinned upstream")
        for row in rows if pushed(hub, f"{settings.login}/{row['name']}", row["default_branch"], since)
    ]


def active(hub: Hub, settings: Settings, now: datetime) -> tuple[list[Fork], list[Standing], str]:
    """Returns:
        The active pinned forks, the active forks nobody pinned, and why the
        latter could not be listed.
    """
    since = (now - timedelta(days=settings.active_days)).strftime(STAMP)
    forks = [fork for fork in settings.forks.values() if is_active(hub, fork, since)]
    try:
        return forks, unpinned(hub, settings, since), ""
    except Unread as error:
        return forks, [], str(error)
