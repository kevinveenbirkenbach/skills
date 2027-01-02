"""The pages a change touches: each page, and who uses a changed style or script."""

from __future__ import annotations

import hashlib
import posixpath
import re
from collections.abc import Iterable, Iterator
from pathlib import Path, PurePosixPath

import review_rules
import review_scope
from look import reading
from look.reading import kind, plain

BUNDLED = (*reading.STYLE, *reading.SCRIPT)
ENDINGS = ("", *(f".{end}" for end in (*BUNDLED, *reading.MARKUP)), ".html.erb", "/index.js", "/index.ts", "/index.tsx", "/index.jsx", "/index.scss")


def spellings(name: str) -> list[str]:
    """Returns:
        Every path a name may mean: with each ending left out, and as the
        part of a style or a view, whose file starts with a low line.
    """
    folder, last = posixpath.split(name)
    return [posixpath.join(folder, f"{mark}{last}{end}") for end in ENDINGS for mark in ("", "_")]


def listed(repo: Path, tree: str) -> dict[str, str]:
    """Returns:
        Per page file, picture and font of the tree its blob.
    """
    rows = [row.split("\t", 1) for row in review_scope.git(repo, "ls-tree", "-r", "-z", "--full-tree", tree).split("\0") if row]
    wanted = {*review_rules.pages([path for _, path in rows]), *(path for _, path in rows if kind(path) in reading.MEDIA)}
    return {path: meta.split()[2] for meta, path in rows if path in wanted and meta.split()[1] == "blob"}


def ended(paths: Iterable[str]) -> dict[str, list[str]]:
    """Returns:
        Per name of a file, with and without the ending of a template, the
        paths that end with it.
    """
    found: dict[str, list[str]] = {}
    for path in paths:
        for name in {path.rsplit("/", 1)[-1], plain(path).rsplit("/", 1)[-1]}:
            found.setdefault(name, []).append(path)
    return found


def grown(shown: set[str], taken: dict[str, set[str]]) -> set[str]:
    """Args:
        shown: the files a browser shows something of by themselves.
        taken: per file the ones it takes in.

    Returns:
        shown with each program that takes one of them in, directly or
        through others.
    """
    found = set(shown)
    while fresh := {path for path, parts in taken.items() if path not in found and kind(path) in reading.CODED and parts & found}:
        found |= fresh
    return found


class Site:
    """Args:
        repo: the repository.
        tree: the tree or commit whose files count.

    Attributes:
        blobs: per page file, picture and font its blob.
        users: per such file the page files that load or take it in.
        screens: the files a browser shows something of.
        pages: the files a browser opens, but none of inner().
        unread: the files too large to read, so nobody knows what they use.
    """

    def __init__(self, repo: Path, tree: str):
        self.blobs = listed(repo, tree)
        self.ends = ended(self.blobs)
        self.above: dict[str, set[str]] = {}
        self.users: dict[str, set[str]] = {path: set() for path in self.blobs}
        self.unread: list[str] = []
        taken: dict[str, set[str]] = {}
        shown, opened = set(), set()
        for path, text in contents(repo, {path: blob for path, blob in self.blobs.items() if kind(path) not in reading.MEDIA}):
            if reading.shows(path, text):
                shown.add(path)
            if text is None:
                self.unread.append(path)
                continue
            included = reading.included(text)
            rooted = self.rooted(path, included)
            for used in self.used(path, text) | rooted:
                self.users[used].add(path)
            taken[path] = self.meant(path, included) | (set() if kind(path) == "php" else rooted)
            if reading.opens(path, text, taken[path]):
                opened.add(path)
        self.screens = grown(shown, taken)
        self.pages = opened & self.screens - self.inner(taken)

    def inner(self, taken: dict[str, set[str]]) -> set[str]:
        """Args:
            taken: per file the ones it takes in.

        Returns:
            The files other markup takes in, but not one that takes the same
            markup in again, or neither of the two would be a page.
        """
        return {part for path, parts in taken.items() if kind(path) in reading.MARKUP for part in parts if part not in self.climbed(path)}

    def ending(self, name: str) -> set[str]:
        """Returns:
            The files an address may mean that is no path from its own file:
            each one whose path ends with it.
        """
        tail = re.sub(r"^(?:\.{1,2}/|[@~]/|/)+", "", name)
        return {path for spelled in spellings(tail) if (last := spelled.rsplit("/", 1)[-1]) in self.ends for path in self.ends[last] if f"/{plain(path)}".endswith(f"/{plain(spelled)}")}

    def beside(self, folder: str, name: str) -> set[str]:
        return {path for spelled in spellings(name) if (path := posixpath.normpath(posixpath.join(folder, spelled))) in self.blobs}

    def outer(self, path: str, name: str) -> set[str]:
        """Returns:
            The files of that name in the nearest folder above the path, as a
            template may take in one of its own name.
        """
        above = (self.beside(str(folder), name) for folder in PurePosixPath(path).parents[1:])
        return next(filter(None, above), set())

    def rooted(self, path: str, names: Iterable[str]) -> set[str]:
        """Returns:
            The files of those names in any folder above the one of path, as
            a template may count from a root no file names.
        """
        return {file for name in names if not name.startswith((".", "/")) for folder in PurePosixPath(path).parents[1:] for file in self.beside(str(folder), name)}

    def meant(self, path: str, names: Iterable[str]) -> set[str]:
        """Args:
            path: the file that holds the names.
            names: addresses, paths or the bare names of parts.

        Returns:
            The files they mean, never the path itself: by the path from
            there, else by the end of the path, which a bare name is too
            short for.
        """
        found, folder = set(), posixpath.dirname(path)
        for name in set(names):
            direct = self.beside(folder, name)
            if path in direct:
                direct = direct - {path} or self.outer(path, name)
            found |= direct if direct or not ("/" in name or "." in name) else self.ending(name)
        return found - {path}

    def used(self, path: str, text: str) -> set[str]:
        """Returns:
            The files it loads or takes in; a link to a page is no use of it,
            one to a style or a picture is.
        """
        loaded, linked = reading.names(text)
        return self.meant(path, loaded) | {one for one in self.meant(path, linked) if kind(one) in (*BUNDLED, *reading.MEDIA)}

    def climbed(self, path: str) -> set[str]:
        """Returns:
            The file and everything that uses it, directly or through others.
        """
        if path not in self.above:
            found, waiting = {path}, [path]
            while waiting:
                fresh = self.users[waiting.pop()] - found
                found |= fresh
                waiting += sorted(fresh)
            self.above[path] = found
        return self.above[path]

    def showing(self, path: str) -> set[str]:
        """Returns:
            The pages that show the file; when none names a style or a
            script, as a program puts it together with others, the pages in
            the folder of the file or of one that names it.
        """
        above = self.climbed(path)
        if above & self.pages or kind(path) not in BUNDLED:
            return above & self.pages
        folders = {posixpath.dirname(one) for one in above}
        return {page for page in self.pages if posixpath.dirname(page) in folders}

    def seen_on(self, path: str) -> set[str]:
        """Returns:
            What to look at for the file: showing(), else for one of screens
            the file itself, as some screen shows it; empty for a script or a
            program no page is known to run.
        """
        shown = self.showing(path)
        return {path} if not shown and path in self.screens else shown

    def state(self, page: str) -> str:
        """Returns:
            A sum over every file the page shows, so a picture tells of which
            state it is.
        """
        shown = sorted(f"{path} {blob}" for path, blob in self.blobs.items() if page in self.climbed(path) | self.showing(path))
        return hashlib.sha256("\n".join(shown).encode()).hexdigest()


def contents(repo: Path, blobs: dict[str, str]) -> Iterator[tuple[str, str | None]]:
    """Args:
        blobs: per path its blob.

    Returns:
        Each path with its text, without the pictures and fonts embedded in
        it; None for one that is still longer than review_scope.MAX_BYTES.

    Raises:
        ScopeError: a clone without all files lacks some of them.
    """
    data, at, gone = review_scope.git_bytes(repo, ["cat-file", "--batch"], "".join(f"{blob}\n" for blob in blobs.values()).encode()), 0, []
    for path in blobs:
        start = data.index(b"\n", at) + 1
        head = data[at:start].split()
        if head[-1] == b"missing":
            gone.append(path)
            at = start
            continue
        at = start + int(head[2]) + 1
        text = reading.EMBEDDED.sub("", data[start:at - 1].decode("utf-8", "replace"))
        yield path, text if len(text) <= review_scope.MAX_BYTES else None
    if gone:
        raise review_scope.ScopeError(f"this clone lacks {len(gone)} page files, such as {gone[0]}: look at the change in a clone made without --filter")


def missed(before: Site, after: Site, path: str) -> set[str]:
    """Returns:
        What to look at for a file that is gone: the pages that showed it and
        still stand there, else what named it and may show its loss.
    """
    left = before.climbed(path) & before.screens & after.blobs.keys()
    return before.showing(path) & after.blobs.keys() or left


def touched(before: Site, after: Site, paths: list[str]) -> dict[str, list[str]]:
    """Args:
        before: the site the change starts from, which alone knows who showed
            a file that is gone.
        after: the site it leaves.
        paths: the changed files.

    Returns:
        Per page to look at the changed files it shows, and behind "" the
        ones no page is known to show.
    """
    found: dict[str, list[str]] = {}
    for path in (path for path in review_rules.pages(paths) if kind(path) != "json"):
        shown = after.seen_on(path) if path in after.blobs else missed(before, after, path)
        for page in sorted(shown) if shown else [""]:
            found.setdefault(page, []).append(path)
    return found
