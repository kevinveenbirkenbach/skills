"""
Environment:
    KVB_ROW_MERGE: read when run as a program: row_env() of a row that
        waited in the queue; the exit code is 1, with the reason on stderr,
        once its merge is no longer the one its Match card showed.

Returns:
    named: the git merge or git commit-tree a command is.
    built: what that brings into its repository now.
    preview: what the runner posts for the Match card of such a row.
    refusal: why a signed one must not start, since built() differs.
    git_env: what makes git read the same objects as built() when it runs.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import gitobjects
import shown_files
import signing
import staged_diff
import verifier

MERGE = "merge"
TREE = "commit-tree"
ROW_MERGE = "KVB_ROW_MERGE"
ERROR_LIMIT = 500
FAILURES = (OSError, ValueError, staged_diff.DiffError)
KEYS = {"command", "head", "error", "hash"}
PLAIN_OBJECTS = ("GIT_NO_REPLACE_OBJECTS", "GIT_GRAFT_FILE")
MISSHAPEN = "refused: the job says in no readable shape which merge its card showed"
UNSIGNED = "refused: the signature does not cover the merge the card showed"
OTHER = "refused: the command is not the merge its Match card showed"
MOVED = "refused: HEAD moved from {} to {} since the Match card previewed the merge"
CHANGED = "refused: the merge brings other changes now than its Match card showed"


def named(command: str, directory: str) -> tuple[str, tuple] | None:
    """Returns:
        MERGE with staged_diff.merge_of() or TREE with
        staged_diff.commit_tree_of(); None for any other command.
    """
    merge, tree = staged_diff.merge_of(command, directory), staged_diff.commit_tree_of(command, directory)
    if merge is not None:
        return MERGE, merge
    return None if tree is None else (TREE, tree)


def head_of(found: tuple[str, tuple]) -> str:
    """Returns:
        The HEAD a merge goes into, "" when it cannot be read, or the parent
        a commit-tree names.
    """
    kind, words = found
    if kind == TREE:
        return words[2]
    try:
        return staged_diff.head_of(words[0])
    except FAILURES:
        return ""


def built(found: tuple[str, tuple], rules: Path | None) -> dict:
    """Args:
        found: named() of the command.
        rules: the MEDUSA rules directory.

    Returns:
        staged_diff.merge_preview or staged_diff.commit_tree_preview, or
        {head, error} with the error line that kept it.
    """
    kind, words = found
    head = head_of(found)
    try:
        return (staged_diff.commit_tree_preview if kind == TREE else staged_diff.merge_preview)(*words, rules)
    except FAILURES as error:
        return {"head": head, "error": str(error)[:ERROR_LIMIT]}


def preview(row: dict, rules: Path | None) -> dict | None:
    """Args:
        row: an open operator row with task, command, directory and head,
            the HEAD of the preview the hub holds, None for none.
        rules: the MEDUSA rules directory.

    Returns:
        built() to post for a row that is named(), once its HEAD differs
        from the hub's; None for every other row.
    """
    found = named(row["command"], row["directory"])
    if found is None or head_of(found) == row["head"]:
        return None
    return {"task": row["task"], "command": row["command"], "kind": found[0], **built(found, rules)}


def short(head: str) -> str:
    return head[:12] if head else "an unreadable one"


def differs(shown: dict, command: str, directory: str, rules: Path | None) -> str | None:
    """Args:
        shown: the command its Match card showed, the HEAD it named, the
            error it showed in place of the changes ("" for none) and the
            hash it was signed for.
        command: the command about to run in directory.

    Returns:
        Why command is not the merge shown: another one, another HEAD, or
        other changes, as built() finds them now; None when it is. A card
        that showed an error is compared by its command and HEAD alone.
    """
    found = named(command, directory)
    if found is None or found != named(shown["command"], directory):
        return OTHER
    now = {"head": head_of(found), "error": shown["error"]} if shown["error"] else built(found, rules)
    if shown_files.preview_hash({"command": shown["command"], "directory": directory}, {**now, "kind": found[0]}) == shown["hash"]:
        return None
    return CHANGED if now["head"] == shown["head"] else MOVED.format(short(shown["head"]), short(now["head"]))


def is_merge(job: dict) -> bool:
    return isinstance(job.get("shown"), dict) and "hash" in job["shown"]


def refusal(job: dict, rules: Path | None) -> str | None:
    """Args:
        job: a claimed operator command that is_merge(), whose proof
            verifier.check() took.

    Returns:
        Why it must not start: the signature names another card, or
        differs(); None otherwise.
    """
    shown = job["shown"]
    if set(shown) != KEYS or not all(isinstance(value, str) for value in shown.values()):
        return MISSHAPEN
    if not verifier.listed(job.get("proof"), signing.match_item(f"operator:{job['task']}", shown["hash"])):
        return UNSIGNED
    return differs(shown, job["command"], job["directory"], rules)


def row_env(job: dict, rules: Path | None) -> dict[str, str]:
    """Returns:
        ROW_MERGE with what main() compares once more after the wait in the
        queue; {} for a job that is no merge a card showed.
    """
    if not is_merge(job):
        return {}
    return {ROW_MERGE: json.dumps({"shown": job["shown"], "command": job["command"], "directory": job["directory"], "rules": None if rules is None else str(rules)})}


def git_env(job: dict) -> dict[str, str]:
    """Returns:
        PLAIN_OBJECTS as built() sets them, so no replaced object and no
        graft of the repository changes a merge its card showed; {} for any
        other job.
    """
    return {name: gitobjects.FIXED_ENV[name] for name in PLAIN_OBJECTS} if is_merge(job) else {}


def main() -> int:
    held = json.loads(os.environ[ROW_MERGE])
    reason = differs(held["shown"], held["command"], held["directory"], None if held["rules"] is None else Path(held["rules"]))
    if reason is None:
        return 0
    print(reason, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
