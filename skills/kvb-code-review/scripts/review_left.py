"""What earlier reviews left to GitHub, read from the stamps of the commits a change starts at."""

from __future__ import annotations

from pathlib import Path

import review_answer
import review_github
import review_scope
import review_store

CLEAN = "clean"


def stamps_of(repo: Path, trees: list[str]) -> dict[str, dict]:
    """Returns:
        The stamp of each tree the review store of repo holds one for;
        ValueError for a stamp that holds no JSON object.
    """
    with review_store.opened() as connection:
        review_store.adopt(connection, review_scope.common_dir(repo))
        found = {tree: record["value"] for tree, record in review_store.fetched(connection, "stamps", trees).items()}
    broken = [tree for tree, entry in found.items() if not isinstance(entry, dict)]
    if broken:
        raise ValueError(f"the stamp of tree {broken[0]} holds no JSON object")
    return found


def stamp_of(repo: Path, tree: str) -> dict | None:
    return stamps_of(repo, [tree]).get(tree)


def parents(repo: Path, merge: str) -> list[str]:
    return review_scope.git(repo, "rev-list", "--parents", "-n", "1", merge).split()[1:]


def on_default(repo: Path, commit: str) -> bool:
    """Returns:
        Whether main or master of the remote holds the commit already.
    """
    where = f"refs/remotes/{review_scope.remote(repo)}"
    return any(review_scope.succeeds(repo, "merge-base", "--is-ancestor", commit, f"{where}/{name}") for name in review_scope.DEFAULTS)


def told_left(repo: Path, commit: str) -> bool | None:
    """Returns:
        What the stamp of the commit says of its quality check, None without
        a clean one; one from before 2026-12-23 always ran it here.
    """
    entry = stamp_of(repo, review_scope.git(repo, "rev-parse", f"{commit}^{{tree}}").strip())
    if entry is None or entry.get("verdict") != CLEAN:
        return None
    return "left" in entry and entry["left"]


def left(repo: Path, scope: review_scope.Scope, versions: dict[str, str | None]) -> bool | None:
    """Args:
        versions: per lens of the review its version, None for one that did
            not run.

    Returns:
        Whether the quality check of anything on_default() lacks was left to
        GitHub without a run here since, by this review and what is
        told_left() of the commit it starts at or of the merge's parents. None
        when nobody knows: no run this time, no stamp, or a waiver; in a
        pinned() repository that counts as left.
    """
    merge = scope.kind == review_scope.MERGE
    told = [told_left(repo, commit) for commit in (parents(repo, scope.head) if merge else [scope.base]) if not on_default(repo, commit)]
    if not merge and versions.get("quality") is None:
        told.append(None)
    if None in told and True not in told:
        return bool(review_github.pinned(repo)) or None
    return True in told


def told_owed(repo: Path, commit: str, home: bool) -> bool:
    """Args:
        home: whether the branch goes to the repository GitHub scans.

    Returns:
        Whether the scan of the commit is open: its stamp says so, or at
        home nothing says that it ran. One from before 2026-12-24 ran it.
    """
    entry = stamp_of(repo, review_scope.git(repo, "rev-parse", f"{commit}^{{tree}}").strip())
    if entry is None or entry.get("verdict") != CLEAN:
        return home or entry is not None and entry.get("scan") is True
    return entry.get("scan") is True


def owed(repo: Path, scope: review_scope.Scope, versions: dict[str, str | None]) -> bool:
    """Args:
        versions: as left() takes them.

    Returns:
        Whether the scan of anything no locked branch holds is still open, by
        this review and what is told_owed() of the commit it starts at or of
        the merge's parents. A clone whose remote is another clone on this
        host leaves nothing to GitHub itself but knows what was left before;
        the workflow in it says that it is one of the same repository.
    """
    home = review_answer.home(repo) or any(path == review_answer.WORKFLOW for _, _, path in review_answer.held(repo, scope.head))
    starts = parents(repo, scope.head) if scope.kind == review_scope.MERGE else [scope.base]
    return (home and versions.get(review_answer.LENS) is None) or any(told_owed(repo, commit, home) for commit in starts if not review_answer.landed(repo, commit))


def starts(repo: Path) -> list[str]:
    """Returns:
        The commit a push starts at and the one its branch holds on the remote
        now, which an amended or rebased commit replaces.
    """
    own = f"refs/remotes/{review_scope.remote(repo)}/{review_scope.branch(repo)}"
    sent = own if review_scope.succeeds(repo, "rev-parse", "--verify", "--quiet", own) else review_scope.upstream(repo)
    return [commit for commit in (review_scope.push_base(repo), sent) if commit]


def waived_owed(repo: Path, tree: str) -> bool:
    """Args:
        tree: the one a waiver is for.

    Returns:
        Whether a scan is open that nobody has seen when the operator waives
        the review of tree: its own stamp, the one of a commit nobody pushed
        yet or the one of starts() says so.
    """
    base = review_scope.push_base(repo)
    unsent = review_scope.git(repo, "log", "--format=%T", f"{base}..HEAD").split() if base else []
    if any(entry.get("scan") is True for entry in stamps_of(repo, [tree, *unsent]).values()):
        return True
    return any(told_owed(repo, commit, False) for commit in starts(repo) if not review_answer.landed(repo, commit))
