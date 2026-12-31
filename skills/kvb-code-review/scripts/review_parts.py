"""The changed parts of a file, each known by its content and the lines around it, wherever they stand."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import NamedTuple

import review_scope

AROUND = 3
SHOWN = ("--literal-pathspecs", "-c", "diff.suppressBlankEmpty=false", "diff", "--patch-with-raw", "-z", f"-U{AROUND}", "--inter-hunk-context=0", "--no-abbrev",
         "--no-renames", "--no-ext-diff", "--no-textconv", "--no-color", "--submodule=short", "--diff-filter=AMT")
RETYPED = "T"
SECTION = re.compile(rb"^(?=diff --git )", re.MULTILINE)
HUNK = re.compile(rb"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
PLACE = (b"diff --git ", b"index ", b"--- ", b"+++ ")
ADDED, REMOVED, KEPT = b"+", b"-", b" "
CLOSING = (b"}", b"]", b")")


class Line(NamedTuple):
    """Args:
        text: the line with the mark git puts before it.
        old: its number before the change, for an added line the next one.
        new: its number after the change, for a removed line the next one.
    """

    text: bytes
    old: int
    new: int


@dataclass(frozen=True)
class Change:
    """Args:
        old: the blob of path before the change, zeros for a new file.
        new: its blob after the change.
        head: what git says of the file before its first hunk; for a file
            of another type, such as a link, first what it says of that.
    """

    path: str
    old: str
    new: str
    head: tuple[bytes, ...]
    hunks: tuple[tuple[Line, ...], ...]


@dataclass(frozen=True)
class Part:
    """Args:
        digest: of its lines, the AROUND lines on both sides and the mode of
            the file, never of a line number.
        hunk: the number of its hunk in the Change, None without one.
        span: the first line of the hunk it reads and the one behind the last.
        own: the lines after the change it judges.
        wide: the lines after the change it reads, own and around.
    """

    path: str
    digest: str
    hunk: int | None = None
    span: tuple[int, int] = (0, 0)
    own: range = range(0)
    wide: range = range(0)


def lines_of(rows: list[bytes]) -> Iterator[tuple[Line, ...]]:
    """Args:
        rows: the lines of one file in a patch, from its first hunk on.

    Returns:
        The lines of each hunk.
    """
    hunk: list[Line] = []
    old = new = 0
    for row in rows:
        start = HUNK.match(row)
        if start:
            if hunk:
                yield tuple(hunk)
            hunk, old, new = [], int(start[1]), int(start[2])
            continue
        hunk.append(Line(row, old, new))
        old += row[:1] in (REMOVED, KEPT)
        new += row[:1] in (ADDED, KEPT)
    if hunk:
        yield tuple(hunk)


def headed(section: bytes) -> tuple[list[bytes], list[tuple[Line, ...]]]:
    """Returns:
        What git says before the first hunk of one patch, and its hunks.
    """
    text = section.removesuffix(b"\n").split(b"\n")
    start = next((at for at, row in enumerate(text) if HUNK.match(row)), len(text))
    return text[:start], list(lines_of(text[start:]))


def shown_by_git(repo: Path, scope: review_scope.Scope, paths: list[str]) -> tuple[list[tuple[list[str], str]], list[bytes]]:
    """Returns:
        The raw fields and the name of each changed file, and every patch
        behind that list.
    """
    listed, _, patch = review_scope.git_bytes(repo, [*SHOWN, *review_scope.diff_args(scope), "--", *paths], None).partition(b"\0\0")
    rows = listed.split(b"\0")
    entries = [(about.decode().split(), name.decode()) for about, name in zip(rows[::2], rows[1::2], strict=False)]
    return entries, [section for section in SECTION.split(patch) if section]


def joined(path: str, fields: list[str], sections: list[bytes]) -> Change:
    """Args:
        fields: the raw fields git lists for the file.
        sections: its patches, two for one that changed its type.
    """
    read = [headed(section) for section in sections]
    return Change(path, fields[2], fields[3], tuple(row for head, _ in read for row in head), tuple(hunk for _, hunks in read for hunk in hunks))


def changes(repo: Path, scope: review_scope.Scope, paths: list[str]) -> dict[str, Change]:
    """Returns:
        What the change does to each of paths; ScopeError when git does not
        show every one of them.
    """
    if not paths:
        return {}
    entries, sections = shown_by_git(repo, scope, paths)
    shown = [2 if fields[-1] == RETYPED else 1 for fields, _ in entries]
    if sum(shown) != len(sections):
        raise review_scope.ScopeError(f"git lists {len(entries)} changed files, {sum(shown)} patches, and shows {len(sections)}")
    left = iter(sections)
    found = {path: joined(path, fields, list(islice(left, count))) for (fields, path), count in zip(entries, shown, strict=True)}
    if set(paths) - found.keys():
        raise review_scope.ScopeError(f"git shows no change of {', '.join(sorted(set(paths) - found.keys()))}")
    return found


def depth(text: bytes) -> int:
    return len(text) - len(text.lstrip())


def cuts(hunk: tuple[Line, ...]) -> list[int]:
    """Returns:
        Where a hunk falls into parts: at its start and at every line behind
        an empty one that opens a new block, as it stands at the margin,
        further out than the line before the gap, or behind a closed bracket.
        So a new file of many functions is no single part.
    """
    found, before, gap = [0], b"", False
    for at, line in enumerate(hunk):
        text = line.text[1:]
        if not text.strip():
            gap = bool(before)
            continue
        if gap and (depth(text) == 0 or depth(text) < depth(before) or before.lstrip().startswith(CLOSING)):
            found.append(at)
        before, gap = text, False
    return found


def numbers(lines: tuple[Line, ...]) -> range:
    held = [line.new for line in lines if line.text[:1] in (ADDED, KEPT)]
    start = lines[0].new
    return range(held[0], held[-1] + 1) if held else range(start, start)


def split(change: Change) -> list[Part]:
    """Returns:
        The parts of a file in order, each changed line in exactly one of
        them; the whole file by its blob when git shows no line of it. The
        second of two equal parts carries its number, so both have a verdict.
    """
    about = [row for row in change.head if not row.startswith(PLACE)]
    if not change.hunks:
        return [Part(change.path, hashlib.sha256(b"\n".join([*about, change.new.encode()])).hexdigest())]
    parts, seen = [], Counter()
    for number, hunk in enumerate(change.hunks):
        starts = cuts(hunk)
        for start, end in zip(starts, [*starts[1:], len(hunk)], strict=True):
            if not any(line.text[:1] in (ADDED, REMOVED) for line in hunk[start:end]):
                continue
            low, high = max(0, start - AROUND), min(len(hunk), end + AROUND)
            content = b"\n".join([*about, b"%d %d" % (start - low, end - low), *(line.text for line in hunk[low:high])])
            seen[content] += 1
            nth = b"" if seen[content] == 1 else b"\n%d" % seen[content]
            parts.append(Part(change.path, hashlib.sha256(content + nth).hexdigest(), number, (low, high), numbers(hunk[start:end]), numbers(hunk[low:high])))
    return parts


def holding(parts: list[Part], line: int | None) -> Part | None:
    """Returns:
        The part that judges the line of the file, else the first that reads
        it, None for no line or one outside of them.
    """
    if line is None:
        return None
    return next((part for reach in ("own", "wide") for part in parts if line in getattr(part, reach)), None)


def spans(parts: list[Part]) -> list[tuple[int, int]]:
    """Args:
        parts: parts of one hunk.

    Returns:
        The lines of the hunk they read, spans that touch as one.
    """
    merged: list[tuple[int, int]] = []
    for low, high in sorted(part.span for part in parts):
        if merged and low <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(high, merged[-1][1]))
        else:
            merged.append((low, high))
    return merged


def heading(lines: tuple[Line, ...]) -> bytes:
    old, new = (sum(line.text[:1] in marks for line in lines) for marks in ((REMOVED, KEPT), (ADDED, KEPT)))
    return b"@@ -%d,%d +%d,%d @@" % (lines[0].old, old, lines[0].new, new)


def quoted(change: Change, parts: list[Part]) -> str:
    """Args:
        parts: the parts of the change to show.

    Returns:
        The patch of the file with the lines these parts read and no others.
    """
    shown = list(change.head)
    for number, hunk in enumerate(change.hunks):
        for low, high in spans([part for part in parts if part.hunk == number]):
            shown += [heading(hunk[low:high]), *(line.text for line in hunk[low:high])]
    return b"\n".join(shown).decode("utf-8", "replace")


def split_all(found: dict[str, Change]) -> dict[str, list[Part]]:
    return {path: split(change) for path, change in found.items()}
