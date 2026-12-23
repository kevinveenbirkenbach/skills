#!/usr/bin/env python3
"""List what a branch changed that a licence check has to judge.

Args:
    --repo DIR: a git repository; only commits are read, HEAD against the
        merge base of HEAD and REF.
    --base REF: the branch, tag or commit the work goes to, such as
        origin/main.
    --json: print every row as JSON instead of the short table.

Lists:
    manifests and lockfiles, with every package that is new or has another
    version, source or part, and the licence its registry states for exactly
    that version; licence and notice files; vendored folders and submodules;
    foreign copyright lines, licence phrases and source addresses, also the
    ones a change took out; new addresses of other hosts, in documents only
    those a page loads; new or replaced fonts, pictures and binary files.
    A range without a lockfile beside it is read for the newest version of
    today and for the lowest one the range names.
    A licence that was not read says so in its row, never nothing.

It does not see code copied without a mark, personal data, or a brand named
in a text, and it judges nothing.

Exit codes:
    0 the list is complete, also with rows that say "not read".
    2 the branch cannot be read; the reason names what to do.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import NamedTuple

import legal_change as change
import legal_manifests as manifests
import legal_marks as marks
import legal_registry as registry

LARGE = 8 << 20
ROWS = 30
NAMED = 6
KEPT = ("copyright", "licence text")


class Row(NamedTuple):
    """One thing to judge; unread says why nobody could look into it."""

    kind: str
    path: str
    line: int
    change: str
    detail: str
    unread: str


class Package(NamedTuple):
    """One package to judge; new is "" as long as only a range is known."""

    registry: str
    name: str
    old: str
    new: str
    asked: str
    where: list[str]


class Branch:
    """The commits of one branch, read once per file."""

    def __init__(self, repo: Path, base: str):
        self.repo = repo
        self.start, self.head = change.span(repo, base)
        self.files = change.changed(repo, self.start, self.head)
        self.tree = change.tree(repo, self.head)
        self.slug = change.own_slug(repo)
        at_start = change.tree(repo, self.start)
        licences = [blob for path, blob in at_start.items() if "/" not in path and marks.licence_file(path)]
        self.own = {name for blob in licences for name in marks.own_holders(self.text(blob))}

    def text(self, blob: str) -> str:
        return change.content(self.repo, blob).decode("utf-8", errors="replace")

    def locked(self, need: manifests.Need, path: str) -> list[str]:
        """Returns:
            The versions the nearest lockfile beside or above path pins for
            the package.
        """
        for folder in PurePosixPath(path).parents:
            for name, kind in manifests.LOCKS.items():
                blob = self.tree.get((folder / name).as_posix())
                if blob and kind == need.registry:
                    return self.pinned(folder / name, blob, need.name)
        return []

    def pinned(self, lock: PurePosixPath, blob: str, name: str) -> list[str]:
        try:
            return list(dict.fromkeys(entry.version for entry in manifests.needs(lock.as_posix(), self.text(blob)) if entry.name == name and entry.version))
        except ValueError:
            return []


def marked(branch: Branch, file: change.File, data: bytes) -> list[Row]:
    """Returns:
        The marks the change brings into a text, and the foreign copyright
        lines and licence phrases it takes out of one that stays.
    """
    new = marks.marks(file.path, data.decode("utf-8", errors="replace"), branch.own, branch.slug)
    old = marks.marks(file.path, branch.text(file.before), branch.own, branch.slug)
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


def rows_of(branch: Branch, file: change.File) -> list[Row]:
    """Returns:
        What one changed file brings into scope, its packages left out.
    """
    if file.submodule:
        return [Row("vendored", file.path, 0, file.change, "a submodule", "")]
    if marks.licence_file(file.path):
        return [Row("licence file", file.path, 0, file.change, "", "")]
    if manifests.unread(file.path):
        return [Row("manifest", file.path, 0, file.change, "", "this script does not read the packages it names")]
    if manifests.reader(file.path):
        return [Row("manifest", file.path, 0, file.change, declared(branch, file), "")]
    if file.change == "deleted":
        return []
    data = change.content(branch.repo, file.after)
    kind, folder = marks.media(file.path, data), marks.vendored(file.path)
    rows = [Row("vendored", folder, 0, file.change, "", "")] if folder else []
    if kind:
        rows.append(Row(kind, file.path, 0, file.change, "", ""))
    if kind == "binary" or b"\0" in data[:marks.SNIFFED]:
        return rows
    if len(data) > LARGE:
        return [*rows, Row("text", file.path, 0, file.change, "", f"it holds more than {LARGE >> 20} MiB")]
    return rows + marked(branch, file, data)


def declared(branch: Branch, file: change.File) -> str:
    """Returns:
        How the change sets the licence the project declares for itself, ""
        when it leaves that alone. A lockfile only repeats those of others.
    """
    if PurePosixPath(file.path).name in manifests.LOCKS:
        return ""
    old, new = (" ".join(marks.DECLARED.findall(branch.text(blob))) for blob in (file.before, file.after))
    return "" if old == new else f"its licence field goes from {old or 'none'} to {new or 'none'}"


def packages(branch: Branch) -> tuple[list[Package], list[Row]]:
    """Returns:
        Every package the change brings or raises, once with all its places,
        and a row for each file that could not be read.
    """
    found: dict[tuple[str, str, str], Package] = {}
    broken = []
    for file in branch.files:
        if manifests.reader(file.path) is None or not file.after:
            continue
        try:
            new = manifests.needs(file.path, branch.text(file.after))
        except ValueError as error:
            broken.append(Row("manifest", file.path, 0, file.change, "", f"its packages cannot be read: {error}"))
            continue
        for need, old in manifests.raised(earlier(branch, file), new):
            for version in branch.locked(need, file.path) if not need.version else [need.version]:
                gathered(found, need._replace(version=version), old, file.path)
            if not need.version and not branch.locked(need, file.path):
                gathered(found, need, old, file.path)
    return list(found.values()), broken


def earlier(branch: Branch, file: change.File) -> list[manifests.Need]:
    try:
        return manifests.needs(file.path, branch.text(file.before))
    except ValueError:
        return []


def gathered(found: dict, need: manifests.Need, old: str, path: str) -> None:
    key = (need.registry, need.name, need.version or need.asked)
    if key not in found:
        found[key] = Package(need.registry, need.name, old, need.version, need.asked, [])
    found[key].where.append(f"{path} ({need.part})")


def lowest(kind: str, asked: str) -> str:
    """Returns:
        The first version a range names, written out as its registry lists
        it, "" for a range without one.
    """
    found = re.search(r"\d+(?:\.\d+)*(?:[-+]?[A-Za-z][\w.]*)?", asked)
    if not found or kind == manifests.PYPI or not found[0].replace(".", "").isdigit():
        return found[0] if found else ""
    return ".".join((*found[0].split("."), "0", "0")[:3])


def licensed(wanted: list[Package]) -> list[dict]:
    """Returns:
        Each package with the licence its registry states, or with the reason
        why it was not read.
    """
    told = {}
    for kind in registry.HOMES:
        mine = [package for package in wanted if package.registry == kind]
        questions = [(package.name, package.new) for package in mine]
        questions += [(package.name, low) for package in mine if not package.new and (low := lowest(kind, package.asked))]
        told[kind] = registry.answers(kind, questions)
    return [stated(package, told.get(package.registry)) for package in wanted]


def stated(package: Package, told: dict[tuple[str, str], registry.Answer] | None) -> dict:
    row = package._asdict() | {"exact": bool(package.new), "licence": "", "read_from": "", "not_read": "", "project": ""}
    if told is None:
        return row | {"not_read": f"it comes from {registry.shown(package.registry)}, which this script does not ask"}
    answer = told[package.name, package.new]
    row |= {"new": answer.version, "licence": answer.licence, "read_from": answer.read_from, "not_read": answer.problem, "project": answer.project}
    low = None if package.new else told.get((package.name, lowest(package.registry, package.asked)))
    if low and low.licence and answer.licence and same(low.licence) != same(answer.licence):
        row["licence"] = f"{answer.licence} at {answer.version}, {low.licence} at {low.version}"
    return row


def same(licence: str) -> str:
    return re.sub(r"[^a-z0-9]", "", licence.lower())


def scope(repo: Path, base: str) -> dict:
    branch = Branch(repo, base)
    wanted, broken = packages(branch)
    lost = {row.path for row in broken}
    rows = [row for file in branch.files if file.path not in lost for row in rows_of(branch, file)]
    each = Counter(row for row in rows)
    rows = [row._replace(detail=f"{count} files") if row.kind == "vendored" and count > 1 else row for row, count in each.items()]
    return {
        "base": branch.start, "head": branch.head, "changed_files": len(branch.files), "in_scope": bool(rows or broken or wanted),
        "rows": [row._asdict() for row in [*broken, *rows]], "packages": licensed(wanted), "uncommitted": change.uncommitted(repo),
    }


def cell(text: str) -> str:
    return registry.shown(text).replace("|", "\\|")


def file_table(rows: list[dict]) -> list[str]:
    lines = ["| What | Change | Where | Detail |", "| --- | --- | --- | --- |"]
    for kind in dict.fromkeys(row["kind"] for row in rows):
        mine = sorted((row for row in rows if row["kind"] == kind), key=lambda row: not row["unread"])
        for row in mine[:ROWS]:
            place = f"{row['path']}:{row['line']}" if row["line"] else row["path"]
            detail = f"not read: {row['unread']}" if row["unread"] else row["detail"]
            lines.append(f"| {kind} | {row['change']} | {cell(place)} | {cell(detail)} |")
        if len(mine) > ROWS:
            lines.append(f"| {kind} | | {len(mine) - ROWS} more rows | shown with --json |")
    return lines


def package_table(rows: list[dict]) -> list[str]:
    """Returns:
        One line per package, or one per licence when they are many, so every
        licence stays in sight.
    """
    if len(rows) <= ROWS:
        lines = ["| Package | Old | New | Named in | Licence | Read from |", "| --- | --- | --- | --- | --- | --- |"]
        for row in rows:
            new = row["new"] if row["exact"] or not row["new"] else f"{row['new']}, the newest today (asks {row['asked'] or 'for any'})"
            facts = (f"{row['registry']} {row['name']}", row["old"] or "-", new or row["asked"], ", ".join(row["where"]), licence_of(row), row["read_from"] or "-")
            lines.append(f"| {' | '.join(map(cell, facts))} |")
        return lines
    lines = ["| Licence | Packages | Names |", "| --- | --- | --- |"]
    for licence, count in sorted(Counter(map(licence_of, rows)).items(), key=lambda entry: entry[1]):
        names = [f"{row['registry']} {row['name']} {row['new'] or row['asked']}" for row in rows if licence_of(row) == licence]
        more = f" and {count - NAMED} more, shown with --json" if count > NAMED else ""
        lines.append(f"| {cell(licence)} | {count} | {', '.join(map(cell, names[:NAMED]))}{more} |")
    return lines


def licence_of(row: dict) -> str:
    return f"not read: {row['not_read']}" if row["not_read"] else row["licence"]


def shown(report: dict) -> str:
    span = f"{report['changed_files']} changed files, {report['base'][:10]}..{report['head'][:10]}"
    left = f"; {len(report['uncommitted'])} uncommitted files were not looked at" if report["uncommitted"] else ""
    if not report["in_scope"]:
        return f"advocate: nothing licence-relevant in {span}{left}"
    unread = sum(bool(row["unread"]) for row in report["rows"]) + sum(bool(row["not_read"]) for row in report["packages"])
    parts = [f"to judge in {span}: {len(report['rows'])} rows, {len(report['packages'])} new or raised packages, {unread} not read{left}"]
    parts += ["\n".join(file_table(report["rows"]))] if report["rows"] else []
    parts += ["\n".join(package_table(report["packages"]))] if report["packages"] else []
    return "\n\n".join(parts)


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
    print(json.dumps(report, indent=1) if args.json else shown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
