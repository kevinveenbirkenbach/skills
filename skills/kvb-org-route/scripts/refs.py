from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

GIT = ["git", "--no-pager", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]
GITHUB = re.compile(r"github\.com[:/]([A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}?)(?:\.git)?/?$")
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


def refused(files: list[str], repos: list[str]) -> dict | None:
    """Args:
        files: the files of a cloud task, absolute or relative to the
            working folder, at least one; a folder counts with every file
            below it.
        repos: the repositories opted in to the cloud, owner/name.

    Returns:
        None when every file is tracked and clean in the repository of the
        first one and a remote-tracking ref of an opted-in GitHub repository
        contains its HEAD; else the first check that fails, in this order:
        {rule: untracked, file} for a file that repository does not track or
        git cannot list (the first file then), {rule: dirty, file} for one
        with uncommitted changes, {rule:
        unpushed} while no GitHub remote-tracking ref contains HEAD, {rule:
        opt-in:OWNER/NAME} naming the first repository holding HEAD while
        none of them is opted in.
    """
    paths = [Path(path).expanduser().resolve() for path in files]
    shown = git(paths[0] if paths[0].is_dir() else paths[0].parent, "rev-parse", "--show-toplevel")
    if shown is None:
        return {"rule": "untracked", "file": files[0]}
    top = Path(shown.strip())
    inside = [path.relative_to(top).as_posix() if path.is_relative_to(top) else None for path in paths]
    return file_refusal(top, files, inside) or repo_refusal(top, repos)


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


def repo_refusal(top: Path, repos: list[str]) -> dict | None:
    """Returns:
        {rule: unpushed} while no GitHub remote-tracking ref contains HEAD,
        {rule: opt-in:OWNER/NAME} while none of the repositories holding it
        is in repos, else None.
    """
    found = holders(top)
    if not found:
        return {"rule": "unpushed"}
    if not found & {repo.lower() for repo in repos}:
        return {"rule": f"opt-in:{min(found)}"}
    return None
