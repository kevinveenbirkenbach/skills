"""A change as the skeptic sees it: its pages, their pictures before and after, and the verdict."""

from __future__ import annotations

import contextlib
import json
import os
import posixpath
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

import review_rules
import review_scope
from look import camera, marks, pictures
from look.pages import Site, touched
from look.pictures import Missing
from look.reading import CODED, MARKUP, MEDIA, SCRIPT, STYLE, kind

BLOCKS, TELLS = "high", "low"
LIMITS = "kvb-check-design/limits.json"
MOVED, COPIED, ADDED, DELETED = "R", "C", "A", "D"
SEEN = {*MARKUP, *STYLE, *MEDIA} - {*CODED}
TAKEN_IN = {suffix.removeprefix(".") for name in (review_rules.PROGRAMS, review_rules.SETTINGS, review_rules.DATA) for suffix in review_rules.SUFFIXES[name]}.union(SCRIPT) - SEEN
MANIFEST, DEPENDENCIES = "package.json", ("node_modules", ".venv")
TOO_LARGE = "is too large to read, so nobody knows which files it uses: when one of them changed, look at this one too"
UNKNOWN = "no page is known to show this file; look for one yourself"
NO_CAMERA = f"this repository names no camera; kvb-check-design says how to name one in {camera.FILE}"
FOREIGN = "foreign work, nobody looked"


class Look(NamedTuple):
    """Args:
        page: the page.
        sums: the sum of its pictures after and before, None for a new page.
        faults: what is wrong with it, None while a reader has to look.
    """

    page: str
    sums: tuple[str, str | None]
    faults: list[marks.Fault] | None


def compared(listing: str) -> tuple[list[str], dict[str, str]]:
    """Args:
        listing: what git diff --name-status -z prints.

    Returns:
        Every path of the change, and per file that moved the place it had.
    """
    words, paths, came = iter(listing.split("\0")), [], {}
    for status in filter(None, words):
        path = next(words)
        if status[0] in (MOVED, COPIED):
            old, path = path, next(words)
            came[path] = old
            paths += [old] if status[0] == MOVED else []
        paths.append(path)
    return paths, came


def ends_of(repo: Path, base: str, head: str | None) -> dict[str, str]:
    """Returns:
        Per state of pictures.STATES its tree; for no head that of the index.
    """
    after = review_scope.git(repo, "write-tree").strip() if head is None else review_scope.tree_of(repo, head)
    return dict(zip(pictures.STATES, (review_scope.tree_of(repo, base), after), strict=True))


def camera_of(repo: Path, ends: dict[str, str]) -> list[str] | None:
    """Returns:
        The command the repository names as its camera now, else the one it
        named before, None when it names none.
    """
    return next(filter(None, (camera.named(repo, ends[state]) for state in reversed(pictures.STATES))), None)


def taken_in(path: str, status: str) -> bool:
    """Returns:
        Whether a camera may take the changed file in without naming it in
        its command: a program or its data, added or of a test.
    """
    return kind(path) in TAKEN_IN and (status == ADDED or review_rules.TEST.search(path) is not None)


class Change:
    """Args:
        repo: the repository.
        base: the commit or tree the change starts from.
        head: the one it ends at, None for the staged change.

    Attributes:
        came: per file that moved the place it had, as git finds it.
        touched: per page to look at the changed files it shows.
        unknown: the changed files no page is known to show.
    """

    def __init__(self, repo: Path, base: str, head: str | None):
        self.repo, self.base = repo, base
        self.ends = ends_of(repo, base, head)
        self.sites = {state: Site(repo, end) for state, end in self.ends.items()}
        paths, self.came = compared(review_scope.git(repo, "diff", "--name-status", "--find-renames", "-z", *self.ends.values()))
        self.touched = touched(self.sites["before"], self.sites["after"], paths)
        self.unknown = [path for path in self.touched.pop("", []) if path not in self.came.values()]
        self.pages = list(self.touched)

    def place(self, page: str, state: str) -> str:
        """Returns:
            Where the page stood then: a moved one is compared with its old
            place.
        """
        return self.came[page] if state == "before" and page in self.came else page

    def states(self, state: str) -> dict[str, str]:
        """Args:
            state: one of pictures.STATES.

        Returns:
            Per place() of a page to look at that stood there then, its state.
        """
        site = self.sites[state]
        return {there: site.state(there) for page in self.pages if (there := self.place(page, state)) in site.blobs}

    def folder(self, page: str, state: str) -> Path | None:
        """Returns:
            The pictures of the page then, None when it did not exist or the
            camera could not show it any more.
        """
        there, site, root = self.place(page, state), self.sites[state], self.repo / pictures.FOLDER / state
        if there not in site.blobs or pictures.given_up(root, there, site.state(there)):
            return None
        return pictures.of(root, there, site.state(there))

    def look(self, page: str) -> Look:
        """Raises:
            Missing: a picture is not there or shows another state.
        """
        after, before = self.folder(page, "after"), self.folder(page, "before")
        sums = pictures.total(after), None if before is None else pictures.total(before)
        read = [None if one is None else marks.readings(one) for one in sums]
        if any(one is not None and marks.wanting(one) for one in read):
            return Look(page, sums, None)
        now, was = (None if one is None else marks.weighed(one) for one in read)
        return Look(page, sums, marks.faults(now, was))

    def unread(self) -> dict[str, Path]:
        """Returns:
            Per sum of pictures a reader still has to look at their folder.

        Raises:
            Missing: a picture is not there or shows another state.
        """
        looks = [one for one in map(self.look, self.pages) if one.faults is None]
        found = {digest: self.folder(one.page, state) for one in looks for digest, state in zip(one.sums, reversed(pictures.STATES), strict=True) if digest}
        return {digest: folder for digest, folder in found.items() if marks.wanting(marks.readings(digest))}

    def large(self) -> list[str]:
        """Returns:
            The files too large to read, so nobody knows which others they
            use; none for a change without a page.
        """
        return self.sites["after"].unread if self.pages else []

    def judged(self, page: str) -> list[dict]:
        """Returns:
            The findings of a page a reader marked, each under a rule of its
            own per page, so one answer never clears two of them.

        Raises:
            Missing: a picture is not there, shows another state or needs a
                reader.
        """
        seen, path = self.look(page), self.touched[page][0]
        if seen.faults is None:
            raise Missing("its pictures need a reader")
        found = [entry(path, TELLS if fault.old else BLOCKS, f"{fault.rule}@{page}", f"{page}: {fault.message}{'; an old fault, for an issue' if fault.old else ''}") for fault in seen.faults]
        if self.place(page, "before") in self.sites["before"].blobs and seen.sums[1] is None:
            found.append(entry(path, TELLS, f"design.before@{page}", f"{page}: the camera took no picture of it before the change, so it counts as new and nobody compared"))
        return found

    def looked(self) -> tuple[list[dict], list[str]]:
        """Returns:
            The findings, and why nobody looked at a page yet.
        """
        findings = [entry(path, TELLS, "design.unread", f"{path} {TOO_LARGE}") for path in self.large()]
        findings += [entry(path, TELLS, "design.unknown", f"{path}: {UNKNOWN}") for path in self.unknown]
        problems = []
        for page in self.pages:
            try:
                findings += self.judged(page)
            except Missing as missing:
                problems.append(f"not looked at {page}: {missing}")
        return findings, problems

    def issue(self) -> str:
        """Returns:
            The text of an issue on the old faults of the touched pages, empty
            without one.

        Raises:
            Missing: a picture is not there or shows another state.
        """
        found = {one.page: [fault for fault in one.faults if fault.old] for one in map(self.look, self.pages) if one.faults}
        return "\n\n".join("\n".join([f"## {one_line(page)}", "", *(f"- {one_line(fault.message)}" for fault in old)]) for page, old in found.items() if old)

    def needed(self, command: list[str]) -> list[str]:
        """Returns:
            What the camera of now needs of the change: each changed
            MANIFEST, the changed files the command names, and of its tests
            and the files it adds the ones a program takes in; never one a
            reader sees, and of those nobody named none a page shows.
        """
        listing = review_scope.git(self.repo, "diff", "--name-status", "--no-renames", "-z", *self.ends.values()).split("\0")
        states = dict(zip(listing[1::2], listing[::2], strict=False))
        beside = {path for path, status in states.items() if taken_in(path, status)}
        words = set(map(posixpath.normpath, command))
        named = {path for path in states if (path in words and kind(path) not in SEEN) or posixpath.basename(path) == MANIFEST}
        return sorted(path for path in beside.difference(*self.touched.values()) | named if states[path] != DELETED)

    def equip(self, tree: Path, command: list[str]) -> None:
        """Args:
            tree: a clone with the files from before; it gets the needed()
                ones of now and a link to each ignored folder of
                DEPENDENCIES.
        """
        given = "\0".join(f":(top,literal){path}" for path in self.needed(command)).encode()
        if given:
            review_scope.git_bytes(tree, ["checkout", "--quiet", self.ends["after"], "--pathspec-from-file=-", "--pathspec-file-nul"], given)
        for name in review_scope.git(self.repo, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z").split("\0"):
            link = tree / name.rstrip("/")
            if link.name in DEPENDENCIES and link.parent.is_dir() and link.parent.resolve() == link.parent and not os.path.lexists(link):
                link.symlink_to(self.repo / name.rstrip("/"))

    @contextlib.contextmanager
    def stands(self, state: str, command: list[str]) -> Iterator[Path]:
        """Returns:
            A working tree that holds the files of that state; the one from
            before is a clone that equip() made ready for the command and
            that writes nothing into the repository, as a sandbox may keep
            its .git/worktrees read-only.

        Raises:
            Missing: the working tree holds something else than the change.
        """
        if state == "before":
            with tempfile.TemporaryDirectory() as folder:
                tree = Path(folder).resolve() / "before"
                review_scope.git(self.repo, "clone", "--quiet", "--shared", "--no-checkout", "--no-tags", str(self.repo), str(tree))
                review_scope.git(tree, "checkout", "--quiet", "--detach", review_scope.commit(self.repo, self.base))
                self.equip(tree, command)
                yield tree
            return
        beside = review_scope.pages(review_scope.git(self.repo, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
        if beside or not all(review_scope.succeeds(self.repo, "diff", "--quiet", *extra) for extra in ([], ["--cached", self.ends[state]])):
            raise Missing(f"the working tree holds other files than the change{f', such as {beside[0]}' if beside else ''}: commit, stage or stash them first")
        yield self.repo


def one_line(text: str) -> str:
    """Returns:
        The text without a sign that ends a line or moves the terminal.
    """
    return "".join(char if char.isprintable() else " " for char in text)


def relimited(repo: Path, ends: dict[str, str]) -> list[dict]:
    """Returns:
        A finding per limit of this skill the change touches, one for a deleted file of them.
    """
    found, paths = [], review_scope.git(repo, "diff", "--name-only", "--no-renames", "-z", *ends.values()).split("\0")
    for path in (path for path in paths if f"/{path}".endswith(f"/{LIMITS}")):
        texts = [review_scope.started(repo, ["show", f"{end}:{path}"], text=True) for end in ends.values()]
        if texts[0].returncode == 0:
            names = ["file"] if texts[1].returncode else marks.moved(*(json.loads(text.stdout) for text in texts))
            found += [entry(path, BLOCKS, f"design.limits@{name}", f"{name} is not what it was; only the operator changes a limit") for name in names]
    return found


def excused(repo: Path, ends: dict[str, str], head: str | None) -> str | None:
    """Returns:
        Why pages nobody looked at stop nothing, None when they do: the
        repository names a camera and the work is its own.

    Raises:
        ValueError: nobody can tell which camera it names.
    """
    if camera.foreign(repo, head if head else "HEAD"):
        return FOREIGN
    return None if camera_of(repo, ends) else NO_CAMERA


def report(repo: Path, base: str, head: str | None) -> dict:
    """Args:
        repo, base, head: as for Change.

    Returns:
        What the lens of the review says: its findings, as problem what nobody
        looked at yet or what broke the check off, and as skipped the line
        that says why this problem stops nothing.
    """
    ends, broken, skipped = ends_of(repo, base, head), "", None
    findings, problems = relimited(repo, ends), []
    try:
        found, problems = Change(repo, base, head).looked()
        findings += found
    except (review_scope.ScopeError, OSError, ValueError) as error:
        broken = f"{error}; "
        problems = [f"nobody looked: {error}"]
    try:
        skipped = excused(repo, ends, head) if problems else None
    except ValueError as error:
        problems.append(str(error))
    return {"findings": findings, "problem": "; ".join(problems) if problems else None, "skipped": f"{broken}{skipped}" if skipped else None}


def entry(path: str, severity: str, rule: str, message: str) -> dict:
    return {"path": path, "severity": severity, "rule": rule, "message": message}
