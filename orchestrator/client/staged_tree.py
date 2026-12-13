from __future__ import annotations

import os
import subprocess
from pathlib import Path

import staged_diff
from signing import Refused, review_item

FILTER_KEYS = r"^filter\..*\.(clean|smudge|process)$"
OPERATOR_SCOPES = ("global", "system")
CONFIG_SECONDS = 5
GITLINK = b"160000 "
SUBMODULE_LIMIT = 16
SUBMODULE_DEPTH = 3


def configured(directory: str, env: dict) -> bool:
    """Returns:
        Whether git config, run as staged_diff.SAFE in directory with env,
        lists a FILTER_KEYS entry of a scope other than OPERATOR_SCOPES, or
        the call fails or outlasts CONFIG_SECONDS.
    """
    try:
        done = subprocess.run([*staged_diff.SAFE, "config", "--show-scope", "--includes", "--get-regexp", FILTER_KEYS], cwd=directory, capture_output=True,
                              text=True, timeout=CONFIG_SECONDS, check=False, env=env)
    except (OSError, subprocess.SubprocessError):
        return True
    if done.returncode not in (0, 1) or (done.returncode == 1 and done.stdout):
        return True
    return any(line.partition("\t")[0] not in OPERATOR_SCOPES for line in done.stdout.splitlines())


def gitlinks(directory: str, env: dict) -> list[str] | None:
    """Returns:
        The absolute folders of the gitlinks in the index of the whole
        repository that hold a .git entry, the submodules git status and
        git diff enter, as git ls-files lists them without refreshing the
        index; None when the call fails, also outside a work tree, or
        outlasts CONFIG_SECONDS.
    """
    try:
        done = subprocess.run([*staged_diff.SAFE, "ls-files", "--stage", "-z", "--", ":/"], cwd=directory, capture_output=True, timeout=CONFIG_SECONDS,
                              check=False, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode:
        return None
    paths = [record.partition(b"\t")[2].decode("utf-8", "surrogateescape") for record in done.stdout.split(b"\0") if record.startswith(GITLINK)]
    folders = [os.path.normpath(os.path.join(directory, path)) for path in paths]
    return [folder for folder in folders if os.path.lexists(os.path.join(folder, ".git"))]


def reaches_filter(directory: str, env: dict, depth: int) -> bool:
    """Args:
        depth: how many levels of submodules below directory are checked.

    Returns:
        Whether configured() holds in directory or, through gitlinks(), in
        a submodule down to depth levels; also when gitlinks() fails, finds
        more than SUBMODULE_LIMIT, or finds one below depth.
    """
    if configured(directory, env):
        return True
    folders = gitlinks(directory, env)
    if folders is None or len(folders) > SUBMODULE_LIMIT or (folders and depth == 0):
        return True
    return any(reaches_filter(folder, env, depth - 1) for folder in folders)


def filtered(directory: str) -> bool:
    """Args:
        directory: the absolute directory the line runs in.

    Returns:
        Whether git may run a filter driver of the repository's own there,
        or of a submodule it enters: reaches_filter() down SUBMODULE_DEPTH
        levels, run in staged_diff.git_env() with the account's own home and
        global config.
    """
    if not directory.startswith("/"):
        return True
    env = {**{key: value for key, value in staged_diff.git_env().items() if key != "GIT_CONFIG_GLOBAL"}, "HOME": str(staged_diff.ACCOUNT_HOME)}
    return reaches_filter(directory, env, SUBMODULE_DEPTH)


def git(cwd: Path, args: list[str]) -> str:
    try:
        return staged_diff.git(cwd, args, None).decode("utf-8", "surrogateescape").strip()
    except staged_diff.DiffError as error:
        raise Refused(str(error)) from error


def staged(cwd: Path, review_id: str, diff: str) -> dict:
    repo = git(cwd, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    worktree = git(cwd, ["rev-parse", "--show-toplevel"])
    branch = git(cwd, ["symbolic-ref", "--short", "HEAD"])
    return review_item(review_id, repo, worktree, branch, git(cwd, ["write-tree"]), diff)


def born_head(cwd: Path) -> str:
    """Returns:
        The commit HEAD's branch names, "" while it has no commit yet;
        Refused for a detached HEAD.
    """
    return git(cwd, ["for-each-ref", "--format=%(objectname)", git(cwd, ["symbolic-ref", "HEAD"])])


def bound_parents(cwd: Path, head: str) -> str:
    """Returns:
        The parents the reviewed commit gets, as the review binds them: head,
        then each commit MERGE_HEAD names while a merge is in progress,
        space-joined; head alone otherwise. Refused for a MERGE_HEAD line that
        is no full object id or a merge on a branch with no commit yet.
    """
    path = Path(git(cwd, ["rev-parse", "--path-format=absolute", "--git-path", "MERGE_HEAD"]))
    try:
        merged = path.read_text(encoding="utf-8").split()
    except FileNotFoundError:
        return head
    except OSError as error:
        raise Refused(f"MERGE_HEAD cannot be read: {error}") from error
    if not head or not merged or not all(staged_diff.OBJECT_ID.fullmatch(sha) for sha in merged):
        raise Refused("MERGE_HEAD names no full commit ids on top of a born branch; finish or abort the merge first")
    return " ".join([head, *merged])


def reviewed_diff(cwd: Path, tree: str, head: str, rules: Path | None) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
    try:
        return staged_diff.commit_tree_review(cwd, tree, [head] if head else [], rules)
    except (OSError, ValueError, staged_diff.DiffError) as error:
        raise Refused(f"the staged diff cannot be read: {error}") from error
