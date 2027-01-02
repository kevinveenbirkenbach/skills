from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path

GIT = ("git", "-c", "maintenance.auto=false", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "-c", "core.quotePath=true")
NO_HOOKS = ("-c", "core.hooksPath=/dev/null", "-c", "submodule.recurse=false")
NOT_INSIDE = "--ignore-submodules=all"
LINK, SHOWN = "160000 ", 3
PROGRAMS = re.compile(r"(?:local|worktree)\t(filter\..+|merge\..+\.driver|hook\..+|gpg\..+|core\.worktree)", re.IGNORECASE)
UNFINISHED = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")


class Failed(Exception):
    pass


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([*GIT, *args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1"}, check=False)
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


def programs(place: Path) -> str | None:
    """Returns:
        Why no merge runs in place: its repository's own settings name
        programs git would start or another folder; None when they name none.
    """
    listed = git_out(place, "config", "--show-scope", "--name-only", "--list").splitlines()
    named = sorted({found.group(1) for line in listed if (found := PROGRAMS.fullmatch(line))})
    return f"the settings of {place} name programs or another folder, so merge there by hand: {', '.join(named)}" if named else None


def strange(repo: Path, worktree: Path) -> str | None:
    """Returns:
        Why worktree is none of repo, although repo lists it; None when it is.
    """
    asked = ("rev-parse", "--path-format=absolute", "--git-common-dir")
    return None if git_out(repo, *asked) == git_out(worktree, *asked) else f"{worktree} belongs to another repository than {repo}"


def tip(repo: Path, branch: str) -> str | None:
    done = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}")
    return done.stdout.strip() if done.returncode == 0 else None


def job_in(worktree: Path, jobs: list[dict]) -> dict | None:
    return next((job for job in jobs if inside(job.get("workdir"), worktree)), None)


def linked(worktree: Path) -> str | None:
    """Returns:
        Why no merge runs in worktree: it lists a repository of its own, whose
        settings could start a program and whose work a merge could remove.
    """
    listed = git_out(worktree, "ls-files", "--stage").splitlines()
    names = [line.partition("\t")[2] for line in listed if line.startswith(LINK)]
    return f"{worktree} holds a repository of its own, so merge there by hand: {', '.join(names[:SHOWN])}" if names else None


def busy(worktree: Path, jobs: list[dict] | str) -> str | None:
    """Args:
        jobs: the running queue jobs, or why the queue could not be read.

    Returns:
        Why a merge into worktree must wait: programs(), linked(), tracked changes, an
        unfinished merge or similar, a queue job running there, or an unread queue;
        None when it is free.
    """
    named = programs(worktree) or linked(worktree)
    if named:
        return named
    if git_out(worktree, "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=dirty"):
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
    done = git(worktree, *NO_HOOKS, "merge", "--no-edit", "--no-verify", source)
    if done.returncode == 0:
        return outcome("merged", "", behind)
    if git(worktree, "rev-parse", "--quiet", "--verify", "MERGE_HEAD").returncode == 0:
        files = git_out(worktree, "diff", "--name-only", "--diff-filter=U", NOT_INSIDE).splitlines()
        git_out(worktree, *NO_HOOKS, "merge", "--abort")
        return outcome("conflict", f"merging {source} conflicts in {len(files)} files", behind, files, heads)
    return outcome("waiting", f"git merge refused: {first_line(done.stderr or done.stdout)}", behind)


@contextlib.contextmanager
def scratch_worktree(repo: Path, branch: str) -> Iterator[Path]:
    root = Path(tempfile.mkdtemp(prefix="kvb-git-flow-"))
    place = root / "worktree"
    try:
        git_out(repo, *NO_HOOKS, "worktree", "add", "--quiet", str(place), branch)
        yield place
    finally:
        git(repo, "worktree", "remove", "--force", str(place))
        shutil.rmtree(root, ignore_errors=True)
        git(repo, "worktree", "prune")


def absent(edge: dict, source: str | None, target: str | None) -> str | None:
    """Returns:
        The first branch of edge that has no commit.
    """
    return next((name for name, sha in ((edge["from"], source), (edge["to"], target)) if sha is None), None)


def apply_edge(edge: dict, checked_out: dict[str, Path], jobs: list[dict] | str) -> dict:
    repo = Path(edge["repo"])
    source, target = tip(repo, edge["from"]), tip(repo, edge["to"])
    missing = absent(edge, source, target)
    if missing:
        return outcome("waiting", f"branch {missing} does not exist in {repo}", None)
    behind = int(git_out(repo, "rev-list", "--count", f"{target}..{source}"))
    if behind == 0:
        return outcome("up-to-date", "", 0)
    heads = f"{source} {target}"
    if edge["result"] == "conflict" and edge["heads"] == heads:
        return {**outcome("conflict", edge["reason"], behind, edge["files"], heads), "again": True}
    worktree = checked_out.get(edge["to"])
    reason = programs(repo) if worktree is None else strange(repo, worktree) or busy(worktree, jobs)
    if reason:
        return outcome("waiting", reason, behind)
    place = scratch_worktree(repo, edge["to"]) if worktree is None else contextlib.nullcontext(worktree)
    with place as found:
        return merge_in(found, edge["from"], behind, heads)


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
        live["busy"] = None if place is None else strange(repo, place) or busy(place, jobs)
    except Failed as error:
        live["busy"] = str(error)
    return live
