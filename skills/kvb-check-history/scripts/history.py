#!/usr/bin/env python3
"""Args:
    --repo: a worktree of the repository.
    --json: print the leads as a JSON list.

Returns:
    One lead per file and earlier commit the staged change meets on the same
    lines. `undoes`: it changes or deletes lines a fix, a revert, a security
    or a speed commit wrote last, known by the first word of its subject.
    `restores`: it adds lines an earlier commit removed from that file and
    HEAD does not hold. A lead is a commit to read, never a finding.
    Exit 0 without a lead, 3 with leads, 2 on a usage error, a git failure,
    without a staged change or on a shallow clone, whose missing commits
    would read as no lead.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

NONE, USAGE, FOUND = 0, 2, 3
SHORT = 12
TELLING = 20
SETTLED = re.compile(r"^(?:\W*\s)?(?:fix|hotfix|bugfix|revert|security|sec|perf)\b", re.IGNORECASE)
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")
BLAMED = re.compile(r"^([0-9a-f]{40,64}) \d+ (\d+)(?: \d+)?$")
PLAIN = ("--no-color", "--no-ext-diff", "--no-textconv", "-U0")
RECORD = re.compile(r"^\x1e", re.MULTILINE)


class Refused(Exception):
    pass


class Change(NamedTuple):
    """Attributes:
        old: the path at HEAD, "" for an added file.
        new: the staged path, "" for a deleted file.
    """

    old: str
    new: str


class Lead(NamedTuple):
    kind: str
    path: str
    line: int | None
    lines: int
    sha: str
    subject: str


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "--literal-pathspecs", *args], cwd=repo, capture_output=True, check=False)
    if done.returncode != 0:
        raise Refused(f"git {args[0]}: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8", "replace")


def staged(repo: Path) -> list[Change]:
    fields = iter(git(repo, "diff", "--cached", "--name-status", "--ignore-submodules=all", "-M", "-z").split("\0"))
    found = []
    for status in filter(None, fields):
        path = next(fields)
        if status[0] in "RC":
            found.append(Change(path, next(fields)))
        else:
            found.append(Change("" if status == "A" else path, "" if status == "D" else path))
    return found


def patch(repo: Path, change: Change) -> list[str]:
    paths = sorted({change.old, change.new} - {""})
    return git(repo, "diff", "--cached", "-M", *PLAIN, "--", *paths).split("\n")


def removed_ranges(lines: list[str]) -> list[tuple[int, int]]:
    """Returns:
        (first line, count) of every run of HEAD lines the patch takes out.
    """
    hunks = [match.groups() for line in lines if (match := HUNK.match(line))]
    ranges = [(int(first), 1 if count is None else int(count)) for first, count in hunks]
    return [(first, count) for first, count in ranges if count]


def blamed(text: str) -> tuple[Counter, dict[str, int], dict[str, str]]:
    """Returns:
        Per commit of a porcelain blame its number of lines, the first of
        them and its subject.
    """
    counted, places, subjects, current = Counter(), {}, {}, ""
    for line in text.split("\n"):
        if match := BLAMED.match(line):
            current = match.group(1)
            counted[current] += 1
            places.setdefault(current, int(match.group(2)))
        elif line.startswith("summary "):
            subjects[current] = line.removeprefix("summary ")
    return counted, places, subjects


def undone(repo: Path, change: Change, lines: list[str]) -> list[Lead]:
    ranges = removed_ranges(lines)
    if not change.old or not ranges:
        return []
    spans = [word for first, count in ranges for word in ("-L", f"{first},+{count}")]
    counted, places, subjects = blamed(git(repo, "blame", "--porcelain", "-w", *spans, "HEAD", "--", change.old))
    return [Lead("undoes", change.old, places[sha], number, sha, subjects[sha]) for sha, number in counted.items() if SETTLED.match(subjects[sha])]


def words(line: str) -> str:
    return " ".join(line.split())


def telling(lines: list[str], sign: str) -> set[str]:
    """Returns:
        The lines with that sign, blanks evened out, that are long enough to
        be recognised again; `return None` or a brace is not.
    """
    marked = (words(line[1:]) for line in lines if line.startswith(sign) and not line.startswith(sign * 3))
    return {line for line in marked if len(line) >= TELLING}


def restored(repo: Path, change: Change, lines: list[str]) -> list[Lead]:
    added = telling(lines, "+")
    if added and change.old:
        added -= {words(line) for line in git(repo, "show", f"HEAD:{change.old}").split("\n")}
    if not added:
        return []
    path = change.old or change.new
    found = []
    for record in RECORD.split(git(repo, "log", "--no-renames", *PLAIN, "-p", "--format=%x1e%H %s", "HEAD", "--", path))[1:]:
        head, *body = record.split("\n")
        back = added & telling(body, "-")
        if back:
            sha, _, subject = head.partition(" ")
            found.append(Lead("restores", change.new, None, len(back), sha, subject))
            added -= back
    return found


def leads(repo: Path) -> list[Lead]:
    root = Path(git(repo, "rev-parse", "--show-toplevel").rstrip("\n"))
    if git(root, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise Refused("this clone is shallow, older commits are missing: git fetch --unshallow")
    changes = staged(root)
    if not changes:
        raise Refused("nothing staged")
    found = []
    for change in changes:
        lines = patch(root, change)
        found += undone(root, change, lines) + restored(root, change, lines)
    return found


def shown(lead: Lead) -> str:
    place = lead.path if lead.line is None else f"{lead.path}:{lead.line}"
    text = f"{place}: {lead.kind} {lead.lines} line(s) of {lead.sha[:SHORT]} {lead.subject}"
    return "".join(char if char.isprintable() else "?" for char in text)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        found = leads(args.repo)
    except (Refused, OSError) as error:
        print(f"history: {error}", file=sys.stderr)
        return USAGE
    if args.json:
        print(json.dumps([lead._asdict() for lead in found]))
    else:
        print("\n".join([*map(shown, found), f"{len(found)} commit(s) to read; a lead is no finding"]))
    return FOUND if found else NONE


if __name__ == "__main__":
    sys.exit(main())
