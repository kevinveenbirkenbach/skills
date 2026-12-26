"""Args:
    top: the worktree whose repository's objects are read.

Returns:
    neutral_repo: a fresh bare repository that reads them through an
        alternates file, so no repository config, attribute, merge driver or
        commit-graph applies and nothing is written to the repository.
    remerged: the tree of a merge's automatic re-merge there.
"""

from __future__ import annotations

import contextlib
import tempfile
from collections.abc import Iterator
from pathlib import Path

from plumbing import OBJECT_ID, DiffError, completed, git


def neutral(bare: Path, top: Path) -> None:
    """Args:
        bare: an empty directory that becomes the bare repository.
        top: the worktree whose repository's objects it reads.

    Raises:
        DiffError unless bare becomes a bare repository of top's object
        format, without template, with core.commitGraph off as its only
        config of its own, whose alternates file names the objects folder
        of top's repository.
    """
    form = git(top, ["rev-parse", "--show-object-format"], None).decode("ascii").strip()
    common = git(top, ["rev-parse", "--path-format=absolute", "--git-common-dir"], None).decode("utf-8", "surrogateescape").strip()
    git(bare, ["init", "--bare", "-q", "--template=", f"--object-format={form}", "."], None)
    git(bare, ["config", "core.commitGraph", "false"], None)
    (bare / "objects" / "info").mkdir(parents=True, exist_ok=True)
    (bare / "objects" / "info" / "alternates").write_text(f"{Path(common).resolve() / 'objects'}\n", encoding="utf-8")


@contextlib.contextmanager
def neutral_repo(top: Path) -> Iterator[Path]:
    """Yields:
        A neutral() repository of top's in a temporary directory, removed
        when the block ends.
    """
    with tempfile.TemporaryDirectory(prefix="kvb-remerge-") as scratch:
        bare = Path(scratch)
        neutral(bare, top)
        yield bare


def remerged(bare: Path, parents: list[str]) -> str:
    """Args:
        bare: a neutral() repository.
        parents: a merge's two parents, full object ids.

    Returns:
        The tree git merge-tree --write-tree writes there of their automatic
        merge, every conflicted file holding its conflict markers labelled
        with the parent ids; the same tree for the same parents on the same
        git version, which approval.py request and verify both run on this
        host. DiffError when merge-tree fails, not when it conflicts.
    """
    done = completed(bare, ["merge-tree", "--write-tree", "--no-messages", *parents], None, {})
    tree = done.stdout.decode("ascii", "replace").split("\n", 1)[0]
    if done.returncode not in (0, 1) or not OBJECT_ID.fullmatch(tree):
        raise DiffError(f"git merge-tree of {' '.join(parents)} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return tree
