"""What a folder an agent worked in still holds, read from git and from the disk.

Returns:
    marks() reads a clone with settings of its own making, never with those of
    the clone: nothing that is written there starts a program, hides a file
    or asks a remote.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from typing import NamedTuple

GIT = ("git", "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null")
GIT_SECONDS = 120
OWN_CONFIG = "[core]\n\trepositoryformatversion = 0\n\tbare = false\n"
STATUS = ("status", "--porcelain=v1", "-z", "--ignored=traditional", "--untracked-files=normal", "--ignore-submodules=dirty")
DECIDING = ("filter.", "include.", "includeif.", "extensions.", "core.worktree", "url.")
HARMLESS = ("extensions.worktreeconfig", "extensions.partialclone")
STORES = ("modules", "lfs", "annex")
HALFWAY = ("rebase-merge", "rebase-apply", "MERGE_AUTOSTASH")
NETWORK = re.compile(r"(?:https|ssh|git)://[^/\s]+/\S+|[^\s/:@]+@[^\s/:]+:\S+")
ADDRESSES = ("url", "pushurl")
REMOTES = "refs/remotes/"
ELSEWHERE = "maybe a commit only a tag or a remote on this disk holds, look where else it lies"
SUBMODULE = "160000"
BORROWED = Path("info") / "alternates"
OBJECTS = (Path(".git") / "objects", Path("objects"))
NAMES_SHOWN = 3
SAID = 200


class Unread(Exception):
    """What a folder holds cannot be said; the message says why."""


class Clone(NamedTuple):
    """Args:
        folder: the work tree.
        own: the git folder with its HEAD and its index.
        shared: the one with the branches and the objects, another one for a
            linked work copy.
    """

    folder: Path
    own: Path
    shared: Path


Read = Callable[..., str]


def opened(folder: Path) -> Clone:
    place = folder / ".git"
    if real(place):
        return Clone(folder, place, place)
    own = (folder / line_of(place).removeprefix("gitdir:").strip()).resolve()
    return Clone(folder, own, (own / line_of(own / "commondir")).resolve())


def line_of(place: Path) -> str:
    if not place.is_file():
        raise Unread(f"{place} is no file")
    return place.read_text(encoding="utf-8").strip()


def real(folder: Path) -> bool:
    return folder.is_dir() and not folder.is_symlink()


@contextlib.contextmanager
def reading(clone: Clone) -> Iterator[Read]:
    """Returns:
        git over the files, the branches and the objects of the clone, in a
        git folder made for this look alone.
    """
    with tempfile.TemporaryDirectory(prefix="kvb-signoff-") as made:
        view = Path(made)
        (view / "config").write_text(OWN_CONFIG, encoding="utf-8")
        shutil.copytree(clone.shared / "refs", view / "refs", symlinks=True)
        for place in (clone.own / "HEAD", clone.shared / "packed-refs", clone.shared / "shallow"):
            if place.is_file():
                shutil.copyfile(place, view / place.name)
        named = {"GIT_DIR": view, "GIT_WORK_TREE": clone.folder, "GIT_INDEX_FILE": clone.own / "index", "GIT_OBJECT_DIRECTORY": clone.shared / "objects"}
        env = {**{name: value for name, value in os.environ.items() if not name.startswith("GIT_")}, **{name: str(path) for name, path in named.items()}}

        def read(*args: str) -> str:
            try:
                done = subprocess.run([*GIT, *args], cwd=clone.folder, env=env, capture_output=True, text=True, errors="replace", check=False, timeout=GIT_SECONDS, stdin=subprocess.DEVNULL)
            except subprocess.TimeoutExpired as error:
                raise Unread(f"git gave no answer within {GIT_SECONDS} s") from error
            if done.returncode:
                raise Unread(f"git {args[0]} ended with {done.returncode}: {done.stderr.strip()[-SAID:]}")
            return done.stdout

        yield read


def settings(clone: Clone, read: Read) -> list[tuple[str, str]]:
    """Returns:
        Name and value of each setting of the clone itself; those of the
        account are its owner's and stay out.
    """
    files = [place for place in (clone.shared / "config", clone.own / "config.worktree") if place.is_file()]
    entries = [entry.partition("\n") for place in files for entry in read("config", "--file", str(place), "--list", "-z").split("\0")]
    return [(name, value) for name, _, value in entries]


def deciding(named: list[tuple[str, str]]) -> list[str]:
    """Returns:
        The settings that change what git sees or where a remote lies, or
        start a program.
    """
    return [name for name, _ in named if name.startswith(DECIDING) and name not in HARMLESS]


def remotes(named: list[tuple[str, str]]) -> dict[str, bool]:
    """Returns:
        Per remote whether each of its addresses leads over the network.
    """
    found = {}
    for name, value in named:
        remote, _, kind = name.removeprefix("remote.").rpartition(".")
        if name.startswith("remote.") and kind in ADDRESSES:
            found[remote] = NETWORK.fullmatch(value) is not None and found.get(remote) is not False
    return found


def held(named: list[tuple[str, str]], read: Read) -> list[str]:
    """Returns:
        Each remote branch that proves a commit pushed, as what rev-list
        leaves out: one of a remote on this disk, or of none the clone
        names, proves nothing.
    """
    known, found = remotes(named), []
    for ref in read("for-each-ref", "--format=%(refname)", REMOTES).split():
        owners = [name for name in known if ref.startswith(f"{REMOTES}{name}/")]
        if owners and known[max(owners, key=len)]:
            found.append(f"^{ref}")
    return found


def filled(folder: Path) -> bool:
    return folder.is_dir() and any(folder.iterdir())


def tracked(folder: Path, read: Read) -> tuple[list[str], list[str]]:
    """Returns:
        The files git was told not to look at, and the folders git says
        nothing of: those of submodules that hold anything, and those of
        tracked files that hold a repository of their own.
    """
    hidden, inner, above = [], [], set()
    for entry in filter(None, read("ls-files", "--stage", "-v", "-z").split("\0")):
        mark, path = entry.split("\t", 1)
        above.update(PurePosixPath(path).parents)
        if mark[0] == "S" or mark[0].islower():
            hidden.append(path)
        if mark.split()[1] == SUBMODULE and filled(folder / path):
            inner.append(path)
    return hidden, [*inner, *sorted(str(place) for place in above if place.name and os.path.lexists(folder / place / ".git"))]


def unsaved(read: Read) -> dict[str, list[str]]:
    """Returns:
        The paths of a work tree no commit holds, by what git calls them:
        staged, unstaged, untracked and ignored.
    """
    found = {"staged": [], "unstaged": [], "untracked": [], "ignored": []}
    entries = iter(read(*STATUS).split("\0"))
    for entry in entries:
        if not entry:
            continue
        mark, path = entry[:2], entry[3:]
        if mark[0] in "RC":
            next(entries)
        if mark in ("??", "!!"):
            found["untracked" if mark == "??" else "ignored"].append(path)
            continue
        for at, kind in enumerate(("staged", "unstaged")):
            if mark[at] != " ":
                found[kind].append(path)
    return found


def unpushed(pushed: list[str], read: Read) -> list[str]:
    """Args:
        pushed: held() of the clone.

    Returns:
        Each local branch, the checked out commit and the stash, where it
        holds a commit none of them held at the last fetch; without one the
        same of every other name. A commit only the reflog holds is not
        looked for.
    """
    places = read("for-each-ref", "--format=%(refname)", "refs/heads", "refs/stash").split()
    found = [place.removeprefix("refs/heads/") for place in (*places, "HEAD") if read("rev-list", "--max-count=1", place, *pushed).strip()]
    return found if found or not read("rev-list", "--max-count=1", "--all", *pushed).strip() else [ELSEWHERE]


def reads_from(place: Path) -> list[Path]:
    """Args:
        place: where a clone keeps its objects.

    Returns:
        The other places it reads objects from, none where this account may
        not look.
    """
    try:
        lent = (place / BORROWED).read_text(encoding="utf-8", errors="replace").splitlines() if (place / BORROWED).is_file() else []
    except OSError:
        return []
    return [Path(place, line).resolve() for line in filter(None, lent)]


def stores(folder: Path) -> list[Path]:
    """Returns:
        Where a folder may keep its objects, for a linked work copy where its
        main clone does; none where nobody can say.
    """
    try:
        return [opened(folder).shared / "objects"] if (folder / ".git").is_file() else [folder / part for part in OBJECTS]
    except (OSError, ValueError, Unread):
        return []


def borrowers(folder: Path, near: list[Path]) -> list[str]:
    """Args:
        near: the other folders that may read objects from this clone.

    Returns:
        Those of them that do, and the linked work copies of the clone.
    """
    objects = (folder / ".git" / "objects").resolve()
    places = sorted({place for other in near for place in stores(other)})
    found = [str(place).removesuffix("/objects").removesuffix("/.git") for place in places if objects in reads_from(place)]
    linked = folder / ".git" / "worktrees"
    return found + ([f"{folder} (linked work copies)"] if linked.is_dir() and any(linked.iterdir()) else [])


def holds_objects(folder: Path) -> bool:
    """Returns:
        Whether the folder is a clone or a linked work copy; one this account
        may not enter cannot be told from any other, and it is none of its
        own.
    """
    try:
        return not folder.is_symlink() and (any((folder / part).is_dir() for part in OBJECTS) or (folder / ".git").is_file())
    except OSError:
        return False


def neighbours(folders: list[Path]) -> list[Path]:
    """Returns:
        The clones beside the folders, themselves included, each once.
    """
    found = set(folders)
    for parent in {folder.parent for folder in folders}:
        try:
            found.update(filter(holds_objects, parent.iterdir()))
        except OSError:
            continue
    return sorted(found)


def shown(names: list[str]) -> str:
    return ", ".join(names[:NAMES_SHOWN]) + (f" and {len(names) - NAMES_SHOWN} more" if len(names) > NAMES_SHOWN else "")


def marks(folder: Path, near: list[Path]) -> list[str]:
    """Args:
        near: the clones that may read objects from this one.

    Returns:
        What no other place is known to hold of a clone or work copy, and who
        of near reads objects from it. [] is no proof that it can go: nobody
        looked into its reflog, its hooks and the rest of its git folder.

    Raises:
        Unread: git cannot say so without a setting of the clone, or does
            not look into a part of it.
    """
    clone = opened(folder)
    with reading(clone) as read:
        named = settings(clone, read)
        own = deciding(named)
        if own:
            raise Unread(f"its own settings start a program or change what git sees ({shown(own)}): look at it by hand")
        hidden, inner = tracked(folder, read)
        apart = [*inner, *(name for name in STORES if (clone.shared / name).is_dir())]
        if apart:
            raise Unread(f"git does not look into a part of it ({shown(apart)}): look at it by hand")
        kinds = {**unsaved(read), "hidden from git": hidden, "not pushed": unpushed(held(named, read), read), "stopped halfway": [name for name in HALFWAY if (clone.own / name).exists()]}
    lent = borrowers(folder, near)
    return [*(f"{kind}: {shown(names)}" for kind, names in kinds.items() if names), *([f"lends objects to {shown(lent)}"] if lent else [])]
