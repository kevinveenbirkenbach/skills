"""The git side of one edge of flow.py: how far its target lags, what makes the merge wait and the merge itself."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

GIT = ("git", "-c", "maintenance.auto=false")
UNFINISHED = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


class Failed(Exception):
    pass


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([*GIT, *args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, check=False)
    except OSError as error:
        return subprocess.CompletedProcess([*GIT, *args], 128, "", str(error))


def git_out(cwd: Path, *args: str) -> str:
    done = git(cwd, *args)
    if done.returncode:
        raise Failed(f"git {' '.join(args)} in {cwd}: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def first_line(text: str) -> str:
    return (text.strip().splitlines() or [""])[0]


def inside(path: object, worktree: Path) -> bool:
    if not isinstance(path, str) or not path:
        return False
    resolved = Path(path).resolve()
    return resolved == worktree or worktree in resolved.parents


def worktrees(repo: Path) -> dict[str, Path]:
    """Returns:
        Each checked-out local branch of repo with its worktree, the
        prunable ones left out.
    """
    found, path, branch, prunable = {}, None, None, False
    for line in [*git_out(repo, "worktree", "list", "--porcelain").splitlines(), ""]:
        if line.startswith("worktree "):
            path = Path(line.removeprefix("worktree "))
        elif line.startswith("branch refs/heads/"):
            branch = line.removeprefix("branch refs/heads/")
        elif line.startswith("prunable"):
            prunable = True
        elif not line:
            if path is not None and branch is not None and not prunable and path.is_dir():
                found[branch] = path
            path, branch, prunable = None, None, False
    return found


def tip(repo: Path, branch: str) -> str | None:
    done = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}")
    return done.stdout.strip() if done.returncode == 0 else None


def job_in(worktree: Path, jobs: list[dict]) -> dict | None:
    return next((job for job in jobs if inside(job.get("workdir"), worktree)), None)


def busy(worktree: Path, jobs: list[dict] | str) -> str | None:
    """Args:
        jobs: the running queue jobs, or why the queue could not be read.

    Returns:
        Why a merge into worktree must wait: tracked changes, an unfinished
        merge or similar, a queue job running there, or an unread queue;
        None when it is free.
    """
    if git_out(worktree, "status", "--porcelain", "--untracked-files=no"):
        return f"uncommitted changes in {worktree}"
    git_dir = Path(git_out(worktree, "rev-parse", "--absolute-git-dir"))
    unfinished = [name for name in UNFINISHED if (git_dir / name).exists()]
    if unfinished:
        return f"unfinished {unfinished[0]} in {worktree}"
    if isinstance(jobs, str):
        return f"queue unknown, so {worktree} waits: {jobs}"
    job = job_in(worktree, jobs)
    return None if job is None else f"queue job {job.get('id')} runs in {worktree}"


def outcome(result: str, reason: str, behind: int | None, files: list[str] | None = None, heads: str | None = None) -> dict:
    return {"result": result, "reason": reason, "files": files or [], "behind": behind, "heads": heads}


def merge_in(worktree: Path, source: str, behind: int, heads: str) -> dict:
    done = git(worktree, "merge", "--no-edit", "--no-verify", source)
    if done.returncode == 0:
        return outcome("merged", "", behind)
    if git(worktree, "rev-parse", "--quiet", "--verify", "MERGE_HEAD").returncode == 0:
        files = git_out(worktree, "diff", "--name-only", "--diff-filter=U").splitlines()
        git_out(worktree, "merge", "--abort")
        return outcome("conflict", f"merging {source} conflicts in {len(files)} files", behind, files, heads)
    return outcome("waiting", f"git merge refused: {first_line(done.stderr or done.stdout)}", behind)


@contextlib.contextmanager
def scratch_worktree(repo: Path, branch: str) -> Iterator[Path]:
    root = Path(tempfile.mkdtemp(prefix="kvb-git-flow-"))
    place = root / "worktree"
    try:
        git_out(repo, "worktree", "add", "--quiet", str(place), branch)
        yield place
    finally:
        git(repo, "worktree", "remove", "--force", str(place))
        shutil.rmtree(root, ignore_errors=True)
        git(repo, "worktree", "prune")


def apply_edge(edge: dict, checked_out: dict[str, Path], jobs: list[dict] | str) -> dict:
    repo = Path(edge["repo"])
    source, target = tip(repo, edge["from"]), tip(repo, edge["to"])
    missing = [name for name, sha in ((edge["from"], source), (edge["to"], target)) if sha is None]
    if missing:
        return outcome("waiting", f"branch {missing[0]} does not exist in {repo}", None)
    behind = int(git_out(repo, "rev-list", "--count", f"{target}..{source}"))
    if behind == 0:
        return outcome("up-to-date", "", 0)
    heads = f"{source} {target}"
    if edge["result"] == "conflict" and edge["heads"] == heads:
        return {**outcome("conflict", edge["reason"], behind, edge["files"], heads), "again": True}
    worktree = checked_out.get(edge["to"])
    if worktree is None:
        with scratch_worktree(repo, edge["to"]) as place:
            return merge_in(place, edge["from"], behind, heads)
    reason = busy(worktree, jobs)
    if reason:
        return outcome("waiting", reason, behind)
    return merge_in(worktree, edge["from"], behind, heads)


def attempt(edge: dict, places: dict[str, Path] | str, jobs: list[dict] | str) -> dict:
    """Args:
        places: worktrees() of the edge's repository, or why git could not
            list them.
        jobs: the running queue jobs, or why the queue could not be read.

    Returns:
        apply_edge(), waiting with the reason when git fails.
    """
    if isinstance(places, str):
        return outcome("waiting", places, None)
    try:
        return apply_edge(edge, places, jobs)
    except Failed as error:
        return outcome("waiting", str(error), None)


def live_state(edge: dict, checked: dict[str, dict[str, Path]], jobs: list[dict] | str) -> dict:
    """Args:
        checked: worktrees() per repository asked so far; gains the edge's.
        jobs: the running queue jobs, or why the queue could not be read.

    Returns:
        {behind, worktree, busy} of the edge now, None for what does not
        apply; what git refuses becomes busy and ends the look.
    """
    repo = Path(edge["repo"])
    live = {"behind": None, "worktree": None, "busy": None}
    try:
        if edge["repo"] not in checked:
            checked[edge["repo"]] = worktrees(repo)
        source, target = tip(repo, edge["from"]), tip(repo, edge["to"])
        if source and target:
            live["behind"] = int(git_out(repo, "rev-list", "--count", f"{target}..{source}"))
        place = checked[edge["repo"]].get(edge["to"])
        live["worktree"] = None if place is None else str(place)
        live["busy"] = None if place is None else busy(place, jobs)
    except Failed as error:
        live["busy"] = str(error)
    return live
