"""Bring the default branch of a fork forward, or propose the merge inside the fork."""

from __future__ import annotations

import tempfile
from pathlib import Path

from gitrun import git, run
from hub import Hub, Missing, Unread
from pins import Fork, Refused, Settings
from standing import BEHIND, DIVERGED, Standing, judged

SYNC = "sync/upstream"
CLEAN, CLASH = 0, 1
TITLE = "sync: merge the upstream into this fork"


def forwarded(hub: Hub, fork: Fork, seen: Standing) -> Standing:
    """Returns:
        The standing after GitHub moved the default branch; GitHub itself
        refuses a move that would drop a commit, also one pushed meanwhile.
    """
    try:
        hub.write("PATCH", fork, f"git/refs/heads/{fork.branch}", {"sha": seen.upstream_sha, "force": False})
    except Unread as error:
        return judged(hub, fork)._replace(reason=f"not brought forward: {error}")
    return judged(hub, fork)


def clashes(settings: Settings, fork: Fork, seen: Standing) -> list[str]:
    """Returns:
        The files a merge cannot join. Only the three commits are fetched,
        without history, and file contents only where both sides changed one.
    """
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        git(folder, "init", "-q", "--bare")
        for remote, repo, commits in (("origin", fork.upstream, (seen.upstream_sha, seen.base)), ("fork", fork.full, (seen.fork_sha,))):
            git(folder, "remote", "add", remote, f"{settings.git}/{repo}.git")
            git(folder, "fetch", "-q", "--no-tags", "--depth=1", "--filter=blob:none", remote, *commits)
        done = run(folder, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", f"--merge-base={seen.base}", seen.fork_sha, seen.upstream_sha)
        if done.returncode not in (CLEAN, CLASH):
            raise Refused(f"git merge-tree: {' '.join(done.stderr.split())}")
        return sorted({path for path in done.stdout.split("\0")[1:] if path})


def placed(hub: Hub, fork: Fork, commit: str) -> None:
    try:
        there = hub.head(fork.full, SYNC)
    except Missing:
        hub.write("POST", fork, "git/refs", {"ref": f"refs/heads/{SYNC}", "sha": commit})
        return
    if there != commit:
        hub.write("PATCH", fork, f"git/refs/heads/{SYNC}", {"sha": commit, "force": False})


def told(fork: Fork, seen: Standing, conflicts: list[str] | None) -> str:
    if conflicts is None:
        found = "The conflicts could not be listed."
    elif conflicts:
        found = "Files in conflict:\n\n" + "\n".join(f"- `{' '.join(path.split()).replace('`', '?')}`" for path in conflicts)
    else:
        found = "Git finds no conflict."
    return (
        f"Both sides have commits of their own: `{fork.branch}` of this fork {seen.ahead}, {fork.upstream} {seen.behind}.\n\n"
        f"{found}\n\nFork `{seen.fork_sha}`, upstream `{seen.upstream_sha}`. A program opened this; a person decides and merges."
    )


def requested(hub: Hub, fork: Fork, commit: str, body: str) -> str:
    """Returns:
        The address of the one pull request for this merge. One that somebody
        closed for this very upstream commit is not opened again.
    """
    rows = hub.read(f"repos/{fork.full}/pulls?state=all&head={fork.login}:{SYNC}&base={fork.branch}&sort=created&direction=desc&per_page=1")
    last = rows[0] if rows else None
    if last and last["state"] == "open":
        if last["body"] != body:
            hub.write("PATCH", fork, f"pulls/{last['number']}", {"body": body})
        return last["html_url"]
    if last and last["merged_at"] is None and last["head"]["sha"] == commit:
        return last["html_url"]
    return hub.write("POST", fork, "pulls", {"title": TITLE, "head": SYNC, "base": fork.branch, "body": body})["html_url"]


def proposed(hub: Hub, settings: Settings, fork: Fork, seen: Standing) -> Standing:
    conflicts, reason = None, ""
    try:
        conflicts = clashes(settings, fork, seen)
    except Refused as error:
        reason = str(error)
    try:
        placed(hub, fork, seen.upstream_sha)
        pull = requested(hub, fork, seen.upstream_sha, told(fork, seen, conflicts))
    except Unread as error:
        return seen._replace(conflicts=conflicts, reason=f"no pull request: {error}")
    return seen._replace(conflicts=conflicts, pull=pull, reason=reason)


def synced(hub: Hub, settings: Settings, fork: Fork) -> Standing:
    seen = judged(hub, fork)
    if seen.status == BEHIND:
        return forwarded(hub, fork, seen)
    return proposed(hub, settings, fork, seen) if seen.status == DIVERGED else seen
