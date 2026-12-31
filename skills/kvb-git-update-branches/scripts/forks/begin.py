"""Open a new worktree at the verified upstream state."""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

from gitrun import git, run
from hub import Hub, Missing, Unread
from moves import forwarded
from pins import Fork, Refused, Settings, need
from standing import AHEAD, BEHIND, CURRENT, DIVERGED, Standing, judged


class Place(NamedTuple):
    """Args:
        clone: an existing local clone of the fork or its upstream.
        branch: the new branch.
        path: the new worktree, which must not exist.
    """

    clone: Path
    branch: str
    path: Path


def local(fork: Fork, place: Place) -> None:
    need(place.clone.is_dir(), f"{place.clone} is no clone; make one with git clone --filter=blob:none")
    repos = "|".join(re.escape(repo) for repo in (fork.upstream, fork.full))
    urls = git(place.clone, "remote", "-v").split()
    need(any(re.search(rf"[:/](?:{repos})(?:\.git)?/?$", url, re.IGNORECASE) for url in urls), f"{place.clone} has no remote of {fork.name}")
    need(run(place.clone, "check-ref-format", "--branch", place.branch).returncode == 0, f"{place.branch!r} is no branch name")
    need(place.branch != fork.branch, f"{place.branch} is the default branch")
    need(run(place.clone, "show-ref", "--verify", "--quiet", f"refs/heads/{place.branch}").returncode != 0, f"branch {place.branch} exists already")
    need(not place.path.exists() and not place.path.is_symlink(), f"{place.path} exists already")


def unused(hub: Hub, fork: Fork, branch: str) -> None:
    try:
        hub.head(fork.full, branch)
    except Missing:
        return
    except Unread as error:
        raise Refused(str(error)) from error
    raise Refused(f"branch {branch} exists already in {fork.full}")


def begun(hub: Hub, settings: Settings, fork: Fork, place: Place) -> tuple[Standing, dict]:
    """Returns:
        The standing and where the work starts. The clone keeps its checked
        out branch and its uncommitted files; Refused says why nothing began.
    """
    local(fork, place)
    seen = judged(hub, fork)
    if seen.status == BEHIND:
        seen = forwarded(hub, fork, seen)
    why = "run sync, a person merges its pull request" if seen.status == DIVERGED else seen.reason
    need(seen.status in (CURRENT, AHEAD), f"{fork.name} is {seen.status}: {why}")
    unused(hub, fork, place.branch)
    commit = seen.upstream_sha
    git(place.clone, "fetch", "-q", "--no-tags", "--no-write-fetch-head", f"{settings.git}/{fork.upstream}.git", commit)
    git(place.clone, "worktree", "add", "-q", "--no-track", "-b", place.branch, str(place.path), commit)
    need(git(place.path, "rev-parse", "HEAD") == commit, f"{place.path} is not at {commit}")
    return seen, {"project": fork.name, "branch": place.branch, "path": str(place.path), "commit": commit, "fork": seen.status}
