"""Returns:
    marks(): per changed path where its new side comes from, PARENT or MOVED.
    marked(): a review diff with each entry's mark as its provenance field.
    reviewed_marks(): marks() of a review's tree against its parents.
"""

from __future__ import annotations

from pathlib import Path

import staged_diff

PARENT = "parent"
MOVED = "moved"
KEY = "provenance"

Side = tuple[str, str]


def tree_paths(top: Path, tree: str) -> dict[str, Side]:
    return staged_diff.listed(staged_diff.git(top, ["ls-tree", "-r", "-z", "--full-tree", tree], None), 2)


def moves(old: dict[str, Side], new: dict[str, Side]) -> dict[str, str]:
    """Returns:
        Per path of a pure move, git's R100, MOVED: each added path whose
        mode and object equal those of a path the diff deletes, and that
        deleted path, each deleted path paired once in path order.
    """
    gone: dict[Side, list[str]] = {}
    for path in sorted(set(old) - set(new)):
        gone.setdefault(old[path], []).append(path)
    found = {}
    for path in sorted(set(new) - set(old)):
        sources = gone.get(new[path])
        if sources:
            found[path] = found[sources.pop(0)] = MOVED
    return found


def marks(old: dict[str, Side], new: dict[str, Side], parents: list[dict[str, Side]]) -> dict[str, str]:
    """Args:
        old: the paths of the side the diff is drawn against.
        new: the paths of the reviewed tree.
        parents: the paths of each parent of a merge, none for a commit
            with a single parent.

    Returns:
        PARENT for every path old does not hold as is whose new side equals
        that path's side in a parent of a merge, else MOVED for a path of
        moves(); no mark for any other path.
    """
    found = moves(old, new)
    if len(parents) > 1:
        found.update({path: PARENT for path, side in new.items() if old.get(path) != side and any(tree.get(path) == side for tree in parents)})
    return found


def marked(diff: list[dict], found: dict[str, str]) -> list[dict]:
    """Args:
        diff: a review diff, each entry's path as staged_diff.shown_path()
            writes it.
        found: marks() by raw path.

    Returns:
        diff with KEY set on each entry whose path carries a mark.
    """
    shown = {staged_diff.shown_path(path): mark for path, mark in found.items()}
    return [{**entry, KEY: shown[entry["path"]]} if entry["path"] in shown else entry for entry in diff]


def reviewed_marks(cwd: Path, tree: str, parents: list[str], against: list[str]) -> dict[str, str]:
    """Args:
        tree: the reviewed tree.
        parents: every parent the commit gets, first one first.
        against: the commits the diff is drawn against, none for the
            resolution view, whose re-merged side no move is read from.

    Returns:
        marks() of tree against the first commit of against, against no
        path without one.
    """
    top = staged_diff.toplevel(cwd)
    new = tree_paths(top, tree)
    old = tree_paths(top, against[0]) if against else {}
    trees = [tree_paths(top, parent) for parent in parents] if len(parents) > 1 else []
    return marks(old, new, trees)
