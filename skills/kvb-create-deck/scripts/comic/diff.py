"""The new lines of a change, cut out of its real diff."""

from __future__ import annotations

import re
from typing import NamedTuple

from comic.content import Stop

HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
LONGEST = 19
FILE, SIDES = "diff --git ", ("+", " ", "-")
ESCAPED = re.compile(rb"\\([0-7]{3}|.)")
LETTERS = {b"a": b"\a", b"b": b"\b", b"t": b"\t", b"n": b"\n", b"v": b"\v", b"f": b"\f", b"r": b"\r", b'"': b'"', b"\\": b"\\"}


def marked(snippet: dict) -> list[str]:
    """Returns:
        The texts whose lines stand out; a snippet may have none.
    """
    if "mark" not in snippet:
        return []
    return snippet["mark"]


def unquoted(name: str) -> str:
    """Returns:
        The path behind a name as git prints it: a strange one stands in
        quotes, its bytes escaped.
    """
    if not name.startswith('"'):
        return name
    raw = ESCAPED.sub(lambda match: bytes([int(match[1], 8)]) if match[1].isdigit() else LETTERS[match[1]], name[1:-1].encode())
    return raw.decode("utf-8", "backslashreplace")


def named(header: str) -> str:
    """Args:
        header: what stands behind FILE, the same path once behind a/ and
            once behind b/, so that its middle parts the two.

    Returns:
        The path.
    """
    middle = len(header) // 2
    old, new = unquoted(header[:middle]), unquoted(header[middle + 1:])
    if header[middle:middle + 1] != " " or not old.startswith("a/") or new != f"b/{old[2:]}":
        raise Stop("the diff names two paths for one file, so it is no diff this program made")
    return new[2:]


class Line(NamedTuple):
    number: int
    text: str


def size(told: str | None) -> int:
    """Args:
        told: the lines of a side of a hunk; git leaves a single one out.
    """
    return 1 if told is None else int(told)


class Diff:
    """Args:
        text: a unified diff as git prints it with --no-renames; a file that
            became a link stands in it twice, once gone and once new.

    Attributes:
        files: per path the lines a reader of the new file sees in the diff.
        added: per path how many of them are new.
        removed: per path how many lines went.
    """

    def __init__(self, text: str):
        self.files: dict[str, list[Line]] = {}
        self.added: dict[str, int] = {}
        self.removed: dict[str, int] = {}
        name, left = "", (0, 0, 0)
        for line in text.split("\n"):
            if any(left[1:]):
                left = self.taken(name, line, left)
            elif line.startswith(FILE):
                name = named(line.removeprefix(FILE))
                self.files.setdefault(name, [])
                self.added.setdefault(name, 0)
                self.removed.setdefault(name, 0)
            elif hunk := HUNK.match(line):
                left = int(hunk[2]), size(hunk[3]), size(hunk[1])

    def taken(self, name: str, line: str, left: tuple[int, int, int]) -> tuple[int, int, int]:
        """Args:
            line: one of the hunk; git may print an empty one without its
                first sign, a blank.
            left: the number of the next new line, and how many new and old
                lines the hunk still has.
        """
        number, new, old = left
        line = line if line else SIDES[1]
        if line[:1] not in SIDES:
            return left
        if line.startswith("-"):
            self.removed[name] += 1
            return number, new, old - 1
        self.files[name].append(Line(number, line[1:]))
        self.added[name] += line.startswith("+")
        return number + 1, new - 1, old - line.startswith(" ")

    def lines(self, path: str) -> list[Line]:
        if path not in self.files:
            raise Stop(f"{path}: the change has no such file")
        return self.files[path]

    def place(self, path: str, text: str) -> int:
        """Returns:
            The number of the first line of path that holds text.
        """
        return self.cut(path, text, text)[0].number

    def cut(self, path: str, start: str, end: str) -> list[Line]:
        """Returns:
            The lines from the first one holding start to the next one holding
            end; Stop names the text no line of the diff holds.
        """
        lines = self.lines(path)
        first = next((at for at, line in enumerate(lines) if start in line.text), None)
        if first is None:
            raise Stop(f"{path}: no line of the diff holds {start!r}")
        last = next((at for at in range(first, len(lines)) if end in lines[at].text), None)
        if last is None:
            raise Stop(f"{path}: no line of the diff after {start!r} holds {end!r}")
        part = lines[first:last + 1]
        if part[-1].number - part[0].number != len(part) - 1:
            raise Stop(f"{path}: the excerpt from {start!r} to {end!r} has a gap in the diff")
        return part

    def excerpt(self, snippet: dict) -> list[list[Line]]:
        """Args:
            snippet: path, parts as pairs of first and last text, and mark,
                the texts whose lines stand out.
        """
        path = snippet["path"]
        parts = [self.cut(path, *part) for part in snippet["parts"]]
        size = sum(map(len, parts))
        if size > LONGEST:
            raise Stop(f"{path}: {size} lines are too many for one slide, {LONGEST} fit")
        wrong = next((text for text in marked(snippet) if not any(text in line.text for part in parts for line in part)), None)
        if wrong is not None:
            raise Stop(f"{path}: no line of the excerpt holds the marked text {wrong!r}")
        return parts
