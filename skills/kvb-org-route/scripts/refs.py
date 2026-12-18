from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

GIT = ["git", "--no-pager", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]
GITHUB = re.compile(r"github\.com[:/]([A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}?)(?:\.git)?/?$")
CONFIRMS = ("ruleset", "app")
CORE = "infinito-nexus/core"
CORE_CONFIRMS = (*CONFIRMS, "card146")
REMOTE_URL = re.compile(r"remote\.(.+)\.url")


def git(folder: Path, *args: str) -> str | None:
    """Returns:
        The stdout of git args run in folder, never fetching (a partial
        clone's promisor remote stays unasked); None when git fails or
        cannot start there.
    """
    try:
        done = subprocess.run([*GIT, *args], cwd=folder, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"}, capture_output=True, text=True, check=False)
    except OSError:
        return None
    return done.stdout if done.returncode == 0 else None


def covered(path: str, listed: set[str]) -> bool:
    return path in listed or any(item.startswith(f"{path}/") for item in listed)


def holders(top: Path) -> set[str]:
    """Returns:
        owner/name in lower case of each GitHub remote of top one of whose
        remote-tracking refs contains HEAD.
    """
    refs = (git(top, "for-each-ref", "--contains", "HEAD", "--format=%(refname)", "refs/remotes") or "").split()
    found = set()
    for line in (git(top, "config", "--get-regexp", r"^remote\..*\.url$") or "").splitlines():
        key, _, url = line.partition(" ")
        remote, repo = REMOTE_URL.fullmatch(key), GITHUB.search(url)
        if remote and repo and any(ref.startswith(f"refs/remotes/{remote.group(1)}/") for ref in refs):
            found.add(repo.group(1).lower())
    return found


def refused(files: list[str], cloud: dict, is_public: Callable[[str], bool]) -> dict | None:
    """Args:
        files: the files of a cloud task, absolute or relative to the
            working folder, at least one; a folder counts with every file
            below it.
        cloud: the cloud setting, whose repos (opted in, owner/name) and
            confirmed (the operator's confirmations per repository) count.
        is_public: whether a repository is public, owner/name in lower case.

    Returns:
        None when every file is tracked and clean in the repository of the
        first one, a remote-tracking ref of a public or opted-in GitHub
        repository contains its HEAD and that repository is confirmed; else
        the first check that fails, in this order: {rule: untracked, file}
        for a file that repository does not track or git cannot list (the
        first file then), {rule: dirty, file} for one with uncommitted
        changes, {rule: unpushed} while no GitHub remote-tracking ref
        contains HEAD, {rule: opt-in:OWNER/NAME} naming the first repository
        holding HEAD while none of them is public or opted in, {rule:
        confirm:KEY:OWNER/NAME} for the first confirmation (ruleset, app,
        card146) of the usable repository that is not true.
    """
    paths = [Path(path).expanduser().resolve() for path in files]
    shown = git(paths[0] if paths[0].is_dir() else paths[0].parent, "rev-parse", "--show-toplevel")
    if shown is None:
        return {"rule": "untracked", "file": files[0]}
    top = Path(shown.strip())
    inside = [path.relative_to(top).as_posix() if path.is_relative_to(top) else None for path in paths]
    return file_refusal(top, files, inside) or repo_refusal(top, cloud, is_public)


def file_refusal(top: Path, files: list[str], inside: list[str | None]) -> dict | None:
    """Args:
        top: the repository root of the first file.
        files: the files as given.
        inside: each file relative to top, None for one outside it.

    Returns:
        {rule: untracked, file} for the first file top does not track or git
        cannot list, else {rule: dirty, file} for the first with uncommitted
        changes, else None.
    """
    named = [path for path in inside if path is not None]
    listed = git(top, "ls-files", "-z", "--", *named)
    status = git(top, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", "--", *named)
    if listed is None or status is None:
        return {"rule": "untracked", "file": files[0]}
    tracked, changed = set(listed.split("\0")), {entry[3:] for entry in status.split("\0") if entry}
    return next((found for given, path in zip(files, inside, strict=True) if (found := one_refusal(given, path, tracked, changed))), None)


def one_refusal(given: str, path: str | None, tracked: set[str], changed: set[str]) -> dict | None:
    """Returns:
        {rule: untracked, file} for a file outside the repository or not
        tracked, {rule: dirty, file} for one with uncommitted changes, else
        None.
    """
    if path is None or not covered(path, tracked):
        return {"rule": "untracked", "file": given}
    return {"rule": "dirty", "file": given} if covered(path, changed) else None


def repo_refusal(top: Path, cloud: dict, is_public: Callable[[str], bool]) -> dict | None:
    """Args:
        top: the repository root of the first file.
        cloud: refused()'s cloud setting.
        is_public: refused()'s visibility check.

    Returns:
        refused()'s unpushed, opt-in or confirm refusal, None when none holds.
    """
    found = holders(top)
    if not found:
        return {"rule": "unpushed"}
    opted = {repo.lower() for repo in cloud["repos"]}
    usable = sorted(repo for repo in found if repo in opted or is_public(repo))
    if not usable:
        return {"rule": f"opt-in:{min(found)}"}
    return confirm_refusal(usable[0], cloud["confirmed"])


def confirm_refusal(repo: str, confirmed: dict) -> dict | None:
    """Returns:
        {rule: confirm:KEY:OWNER/NAME} for the first of CONFIRMS (CORE_CONFIRMS
        for infinito-nexus/core, which also waits on card 146) that the
        operator has not confirmed true for repo (names in lower case), None
        when all are.
    """
    given = {name.lower(): one for name, one in confirmed.items()}.get(repo, {})
    keys = CORE_CONFIRMS if repo == CORE else CONFIRMS
    missing = next((key for key in keys if given.get(key) is not True), None)
    return {"rule": f"confirm:{missing}:{repo}"} if missing else None
