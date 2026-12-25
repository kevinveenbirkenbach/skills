#!/usr/bin/env python3
"""Args:
    --repo DIR: a git repository; only commits are read, HEAD against the
        merge base of HEAD and REF.
    --base REF: the branch, tag or commit the work goes to, such as
        origin/main.
    --json: print every row as JSON instead of the short table.

Output:
    What the branch changed that a licence check has to judge:
    manifests and lockfiles, with every package that is new or has another
    version, source or part, and the licence its registry states for exactly
    that version; licence and notice files; vendored folders and submodules;
    foreign copyright lines, licence phrases and source addresses, also the
    ones a change took out; new addresses of other hosts, in documents only
    those a page loads; new or replaced fonts, pictures and binary files.
    What a commit in between brought and HEAD no longer holds is listed with
    that commit: it still goes out with the history of the branch.
    A range without a lockfile beside it is read for the newest version of
    today that fits, and for the lowest one.
    A licence that was not read says so in its row, never nothing.
    It does not see what UNSEEN of table.py names, and it judges nothing.

Exit codes:
    0 the list is complete, also with rows that say "not read".
    2 the branch cannot be read; the reason names what to do.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import sys
import time
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import NamedTuple

import change
import manifests
import marks
import ranges
import registry
import table

LARGE = 8 << 20
WIDE = 400
KEPT = ("copyright", "licence text", "source")
COPIED = {(kind, "added") for kind in (*KEPT, "vendored", "font", "picture", "binary", "text")}
TAG = re.compile(r"[A-Za-z][\w-]*")


class Row(NamedTuple):
    """One thing to judge; unread says why nobody could look into it."""

    kind: str
    path: str
    line: int
    change: str
    detail: str
    unread: str


class Package(NamedTuple):
    """Attributes:
        new: the version to judge, "" as long as only a range is known.
        where: each file with the table of it that names the package.
    """

    registry: str
    name: str
    old: str
    new: str
    asked: str
    where: list[tuple[str, str]]


class Branch:
    """Attributes:
        named, seen: the packages and the marks in the commits of one branch,
            so that each version of a file is read once for both.
        broken: the reason for each file whose packages nobody could read.
    """

    def __init__(self, repo: Path, base: str):
        self.repo = repo
        self.start, self.head = change.span(repo, base)
        self.files = change.changed(repo, self.start, self.head)
        self.before, self.after = change.tree(repo, self.start), change.tree(repo, self.head)
        self.places = change.own_places(repo)
        self.broken: dict[str, str] = {}
        self.named: dict[tuple[str, str], list[manifests.Need]] = {}
        self.seen: dict[tuple[str, str], list[marks.Mark]] = {}
        self.forms = {path: form for path in (self.before | self.after) if (form := manifests.format_of(path))}
        self.beside = self.include()
        self.locks: dict[tuple[str, PurePosixPath], list[tuple[str, str]]] = {}
        for path in sorted(self.forms.keys() & self.after.keys()):
            self.locks.setdefault((self.forms[path].lock, PurePosixPath(path).parent), []).append((path, self.after[path]))
        self.settings = self.served()
        self.own = {name for path, blob in self.before.items() if marks.own_licence(path) for name in marks.own_holders(self.text(blob))}

    def served(self) -> dict[tuple[str, PurePosixPath], dict[str, str]]:
        """Returns:
            What manifests.redirected reads from the settings files of a
            folder, by the public registry they replace and that folder.
        """
        named: dict[tuple[str, PurePosixPath], dict[str, str]] = {}
        for path, name in ((path, name) for path in sorted(self.after) for name in manifests.SETTINGS if f"/{path}".endswith(f"/{name}")):
            folder = PurePosixPath("./" + path.removesuffix(name))
            named.setdefault((manifests.SETTINGS[name], folder), {}).update(manifests.redirected(self.text(self.after[path])))
        return named

    def include(self) -> dict[str, list[str]]:
        """Returns:
            The indexes that count for each requirements file, after taking in
            the files that it or a pyproject.toml names: pip applies an option
            to all files that one install reads.
        """
        waiting = [path for path, form in self.forms.items() if form in manifests.INCLUDING]
        named, links = {}, {}
        for path in waiting:
            named[path], links[path] = self.reading(path)
            for place in links[path]:
                if place not in waiting:
                    self.forms[place] = manifests.REQUIREMENTS
                    waiting.append(place)
        return shared(named, links)

    def reading(self, path: str) -> tuple[list[str], list[str]]:
        """Returns:
            The indexes a requirements file names, and the files that it or
            a pyproject.toml takes in.
        """
        text = self.text(self.after.get(path) or self.before[path])
        places = [posixpath.normpath(posixpath.join(posixpath.dirname(path), name)) for name in manifests.included(self.forms[path], text)]
        return manifests.options(text) if self.forms[path] is manifests.REQUIREMENTS else [], [place for place in places if place in self.after or place in self.before]

    def form(self, path: str) -> manifests.Format | None:
        return self.forms.get(path) or manifests.format_of(path)

    def text(self, blob: str) -> str:
        data = change.content(self.repo, blob)
        try:
            return data.decode()
        except UnicodeDecodeError:
            return data.decode("cp1252", errors="replace")

    def marks(self, path: str, blob: str) -> list[marks.Mark]:
        if (path, blob) not in self.seen:
            self.seen[path, blob] = marks.marks(path, self.text(blob), self.own, self.places)
        return self.seen[path, blob]

    def needs(self, path: str, blob: str, lost: str) -> list[manifests.Need]:
        """Args:
            lost: what is missing from the list when nobody can read the file.
        """
        if (path, blob) not in self.named:
            try:
                self.named[path, blob] = manifests.needs(self.form(path), self.text(blob)) if blob else []
            except ValueError as error:
                self.named[path, blob] = []
                self.broken[path] = f"{lost}: {error}"
        return self.named[path, blob]

    def homed(self, need: manifests.Need, path: str) -> manifests.Need:
        """Returns:
            The package with the registry it is installed from, as the nearest
            settings file beside or above path names it.
        """
        need = next(manifests.behind(self.beside.get(path, []), [need]))
        scope = need.name.split("/")[0] if need.name.startswith("@") else ""
        for folder in PurePosixPath(path).parents:
            named = self.settings.get((need.registry, folder), {})
            if scope in named or "" in named:
                return need._replace(registry=manifests.source(named.get(scope) or named[""]))
        return need

    def locked(self, need: manifests.Need, path: str) -> list[manifests.Need]:
        """Returns:
            What the nearest lockfile beside or above path pins for the
            package within the range, the package itself when it pins none.
        """
        folder = next((folder for folder in PurePosixPath(path).parents if (need.registry, folder) in self.locks), None)
        if folder is None:
            return [need]
        pins = [pin for lock, blob in self.locks[need.registry, folder] for pin in self.needs(lock, blob, "the versions it pins cannot be read")]
        fit = fitting(need, [need.asked], pins) or fitting(need, self.forced(need, path, folder), pins)
        return [pin._replace(part=need.part) for pin in fit] if fit else [need]

    def forced(self, need: manifests.Need, path: str, folder: PurePosixPath) -> list[str]:
        """Returns:
            The ranges that path and the manifest beside the lockfile in
            folder force on the package, whatever asks for another.
        """
        beside = [(one, blob) for one, blob in self.locks.get(("", folder), []) if posixpath.basename(one) == manifests.FORCING.get(need.registry)]
        asking = dict.fromkeys([(path, self.after[path]), *beside])
        each = [other for one, blob in asking for other in self.needs(one, blob, "the versions it forces cannot be read")]
        return [other.asked for other in each if other.part in manifests.FORCED and other.name == need.name]


def shared(named: dict[str, list[str]], links: dict[str, list[str]]) -> dict[str, list[str]]:
    """Args:
        named: the indexes that each requirements file names itself.
        links: the files that each one includes.

    Returns:
        The indexes of every install that reads the file.
    """
    beside: dict[str, dict[str, None]] = {path: {} for path in named}
    for run in (reached(path, links) for path in named):
        indexes = dict.fromkeys(index for one in run for index in named[one])
        for path in run:
            beside[path] |= indexes
    return {path: list(indexes) for path, indexes in beside.items()}


def reached(path: str, links: dict[str, list[str]]) -> dict[str, None]:
    """Returns:
        path and every file that an install of it reads.
    """
    run, waiting = {path: None}, [path]
    for one in waiting:
        more = [place for place in dict.fromkeys(links[one]) if place not in run]
        run |= dict.fromkeys(more)
        waiting += more
    return run


def fitting(need: manifests.Need, asked: list[str], pins: list[manifests.Need]) -> list[manifests.Need]:
    """Returns:
        The pins of the package that one of the ranges lets in, and those
        from another source, whose versions tell nothing here.
    """
    return [pin for pin in pins if pin.name == need.name and (pin.registry != need.registry or any(ranges.lets_in(each, pin.version, need.registry) for each in asked))]


def marked(branch: Branch, file: change.File) -> list[Row]:
    """Returns:
        The marks the change brings into a text, and the foreign copyright
        lines, licence phrases and sources it takes out of one that stays.
    """
    new, old = branch.marks(file.path, file.after), branch.marks(file.path, file.before)
    rows = [Row(mark.kind, file.path, mark.line, "added", mark.detail, "") for mark in surplus(new, old)]
    return rows + [Row(mark.kind, file.path, mark.line, "removed", mark.detail, "") for mark in surplus(old, new) if mark.kind in KEPT]


def surplus(these: list[marks.Mark], others: list[marks.Mark]) -> list[marks.Mark]:
    left = Counter((mark.kind, mark.key) for mark in others)
    more = []
    for mark in these:
        left[mark.kind, mark.key] -= 1
        if left[mark.kind, mark.key] < 0:
            more.append(mark)
    return more


def rows_of(branch: Branch, file: change.File, brought: int) -> list[Row]:
    """Args:
        brought: how many new or raised packages the file names.

    Returns:
        What one changed file brings into scope, its packages left out.
    """
    if file.was and marks.licence_file(file.was) and not marks.licence_file(file.path):
        return [Row("licence file", file.was, 0, "moved", f"to {file.path}", "")]
    if file.before == file.after:
        return []
    if file.submodule:
        return [Row("vendored", file.path, 0, file.change, "a submodule", "")]
    if marks.licence_file(file.path):
        return [Row("licence file", file.path, 0, file.change, "", "")]
    if branch.form(file.path):
        return manifest(branch, file, brought)
    if manifests.unread(file.path):
        return [Row("manifest", file.path, 0, file.change, "", "this script does not read the packages it names")]
    return [] if file.change == "deleted" else inside(branch, file)


def manifest(branch: Branch, file: change.File, brought: int) -> list[Row]:
    """Returns:
        The row of a file of packages, and for one that people write also
        the new addresses in it, which can be those of another registry.
    """
    why, lock = branch.broken.get(file.path) or "", branch.form(file.path).lock
    detail = f"{brought if brought else 'no'} new or raised packages"
    if lock:
        return [Row("manifest", file.path, 0, file.change, detail, why)]
    old, new = (marks.declared(branch.text(blob)) for blob in (file.before, file.after))
    detail += "" if old == new else f"; its licence field goes from {old if old else 'none'} to {new if new else 'none'}"
    return [Row("manifest", file.path, 0, file.change, detail, why), *(row for row in marked(branch, file) if row.kind in ("address", "source"))]


def inside(branch: Branch, file: change.File) -> list[Row]:
    """Returns:
        What the place, the kind and the text of a file bring into scope.
    """
    data = change.content(branch.repo, file.after)
    kind, folder = marks.media(file.path, data), marks.vendored(file.path)
    rows = [Row("vendored", folder, 0, file.change, "", "")] if folder else []
    if kind:
        rows.append(Row(kind, file.path, 0, file.change, "", ""))
    if marks.binary(data):
        return rows
    if len(data) > LARGE:
        return [*rows, Row("text", file.path, 0, file.change, "", f"it holds more than {LARGE >> 20} MiB")]
    return rows + marked(branch, file)


def left_behind(branch: Branch, final: list[Row]) -> list[Row]:
    """Args:
        final: the rows of HEAD, which are not listed again.

    Returns:
        What a commit in between brought and HEAD no longer holds, each with
        the first such commit; what only moved is held. Addresses count only
        at HEAD: nobody loads the page of a commit in between.
    """
    held = {*branch.before.values(), *branch.after.values()}
    told, rows, moved = {(row.kind, row.path, row.detail) for row in final}, [], change.moved(branch.repo, branch.start, branch.head)
    for commit, file in change.passing(branch.repo, branch.start, branch.head):
        for row in [] if file.after in held or branch.form(file.path) else rows_of(branch, file, 0):
            sign = (row.kind, row.path, row.detail or ("" if row.kind == "vendored" else file.after))
            later = (row.kind, moved.get(row.path), sign[2])
            if (row.kind, row.change) in COPIED and not {sign, later} & told:
                told.add(sign)
                rows.append(row._replace(change=f"only in {commit[:10]}"))
    return rows


def packages(branch: Branch) -> list[Package]:
    """Returns:
        Every package the change brings or raises, once with all its places.
    """
    found: dict[tuple[str, str, str, str], Package] = {}
    for file in branch.files:
        if branch.form(file.path) and file.after:
            old = branch.needs(file.path, file.before, "what it named before cannot be read, so each package counts as new")
            for need, was in manifests.raised(old, branch.needs(file.path, file.after, "its packages cannot be read")):
                for exact in [need] if need.version else branch.locked(need, file.path):
                    gathered(found, branch.homed(exact, file.path), was, file.path)
    return list(found.values())


def gathered(found: dict, need: manifests.Need, old: str, path: str) -> None:
    key = (need.registry, need.name, need.version, "" if need.version else need.asked)
    if key not in found:
        found[key] = Package(need.registry, need.name, old, need.version, need.asked, [])
    found[key].where.append((path, need.part))


class Span(NamedTuple):
    """Attributes:
        newest: the newest version that fits a range.
        lowest: the lowest one that fits, "" without a lower end.
        problem: why nobody knows the versions to read.
    """

    newest: str
    lowest: str
    problem: str


def licensed(wanted: list[Package]) -> list[dict]:
    """Returns:
        Each package with the licence its registry states, or with the reason
        why it was not read.
    """
    until, spans, told = time.monotonic() + registry.PATIENCE_S, {}, {}
    for kind in registry.HOMES:
        asker, mine = registry.Registry(kind, until), [package for package in wanted if package.registry == kind]
        spans |= spanned(asker, [package for package in mine if not package.new])
        answers = asker.each(asker.answer, [question for package in mine for question in questions(package, spans)])
        told |= {(kind, *question): answer for question, answer in answers.items()}
    return [stated(package, spans, told) for package in wanted]


def questions(package: Package, spans: dict[tuple[str, str, str], Span]) -> list[tuple[str, str]]:
    if package.new:
        return [(package.name, package.new)]
    span = spans[package.registry, package.name, package.asked]
    return [(package.name, version) for version in (span.newest, span.lowest) if version]


def spanned(asker: registry.Registry, ranged: list[Package]) -> dict[tuple[str, str, str], Span]:
    """Args:
        ranged: packages of which only a range is known; a tag such as
            latest is no range, npm knows its version.
    """
    tagged = {package.asked for package in ranged if asker.name == manifests.NPM and TAG.fullmatch(package.asked)}
    lists = asker.each(asker.versions, [package.name for package in ranged if package.asked not in tagged])
    return {(package.registry, package.name, package.asked): Span(package.asked, "", "") if package.asked in tagged else within(package, lists[package.name]) for package in ranged}


def within(package: Package, held: list[str] | registry.Unanswered) -> Span:
    """Args:
        held: the versions of the package, or why nobody could read them.
    """
    if isinstance(held, registry.Unanswered):
        return Span("", "", str(held))
    try:
        return Span(*ranges.ends(held, package.asked, package.registry), "")
    except ValueError as error:
        return Span("", "", str(error))


def stated(package: Package, spans: dict[tuple[str, str, str], Span], told: dict[tuple[str, str, str], registry.Answer]) -> dict:
    row = package._asdict() | {"exact": bool(package.new), "licence": "", "read_from": "", "not_read": "", "project": ""}
    if package.registry not in registry.HOMES:
        return row | {"not_read": "it comes from a place this script does not ask"}
    span = Span(package.new, "", "") if package.new else spans[package.registry, package.name, package.asked]
    if span.problem:
        return row | {"not_read": span.problem}
    newest = told[package.registry, package.name, span.newest]
    row |= {"new": newest.version, "licence": newest.licence, "read_from": newest.read_from, "not_read": newest.problem, "project": newest.project}
    return row | both_ends(newest, told[package.registry, package.name, span.lowest]) if span.lowest and newest.licence else row


def both_ends(newest: registry.Answer, low: registry.Answer) -> dict:
    """Returns:
        What a range adds to the row of its newest version: the lowest one is
        read too, since a project can change its licence in between.
    """
    if low.problem:
        return {"licence": f"{newest.licence} at {newest.version}", "not_read": f"version {low.version}: {low.problem}"}
    where = {"read_from": ", ".join(dict.fromkeys((newest.read_from, low.read_from)))}
    return where if same(low.licence) == same(newest.licence) else where | {"licence": f"{newest.licence} at {newest.version}, {low.licence} at {low.version}"}


def same(licence: str) -> str:
    return re.sub(r"[^a-z0-9]", "", licence.lower().replace("/", " or "))


def scope(repo: Path, base: str) -> dict:
    branch = Branch(repo, base)
    wanted = packages(branch)
    rows = found(branch, wanted)
    return {
        "base": branch.start, "head": branch.head, "changed_files": len(branch.files), "in_scope": bool(rows), "uncommitted": change.uncommitted(repo),
        "rows": [row._replace(detail=registry.shown(row.detail, WIDE), unread=registry.shown(row.unread, WIDE))._asdict() for row in folded(rows)],
        "packages": [{key: registry.shown(value, WIDE) if isinstance(value, str) else value for key, value in row.items()} for row in licensed(wanted)],
    }


def found(branch: Branch, wanted: list[Package]) -> list[Row]:
    """Args:
        wanted: the new or raised packages, which are counted per file.
    """
    brought = Counter(path for package in wanted for path in {path for path, _ in package.where})
    rows = [row for file in branch.files for row in rows_of(branch, file, brought[file.path])]
    changed = {file.path for file in branch.files}
    rows += [Row("manifest", path, 0, "unchanged", "", why) for path, why in branch.broken.items() if path not in changed]
    return rows + left_behind(branch, rows)


def folded(rows: list[Row]) -> list[Row]:
    """Returns:
        The rows with one per vendored folder, which tells how many files it
        stands for.
    """
    each = Counter(rows)
    return [row._replace(detail=f"{count} files") if row.kind == "vendored" and count > 1 else row for row, count in each.items()]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="List what a branch changed that a licence check has to judge.")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--base", required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="backslashreplace")
    try:
        report = scope(args.repo, args.base)
    except change.Refused as error:
        print(f"cannot read the branch: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=1) if args.json else table.shown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
