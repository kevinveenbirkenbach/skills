from __future__ import annotations

from pathlib import Path

import staged_diff
from signing import Refused, review_item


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
