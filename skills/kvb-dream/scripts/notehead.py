from __future__ import annotations

import re
from collections.abc import Collection

FENCE = "---"
FIELD = re.compile(r"""["']?([A-Za-z]+)["']?[ \t]*:[ \t]*(.*)""")
SPOKEN = re.compile(r"""^(?:[ \t"'{?-]*|[ \t]*["']?\w+["']?[ \t]*:[ \t]*\{(?:[^}\n]*,)?[ \t"']*)(level|circle)["']?[ \t]*:""", re.IGNORECASE | re.MULTILINE)
UNREADABLE = "unreadable"
BETWEEN = ("- ", "#")
MARK = "\ufeff"
LEVEL, CIRCLE, APPLIES, SCRIPT, BY, AT, EVIDENCE = "level", "circle", "applies", "script", "by", "at", "evidence"
WRITABLE = (LEVEL, CIRCLE, APPLIES, SCRIPT, BY, AT, EVIDENCE)
NAME, DESCRIPTION = "name", "description"
KNOWN = (NAME, DESCRIPTION, *WRITABLE)


def unclosed(lines: list[str]) -> int:
    """Args:
        lines: a note below the first fence of a head nobody closed.

    Returns:
        How many of them are its head: those up to the last field of KNOWN
        before the text begins, 0 without one.
    """
    end = 0
    for at, line in enumerate(lines, start=1):
        said = line.strip()
        hit = FIELD.fullmatch(said)
        if hit and hit.group(1).lower() in KNOWN:
            end = at
        elif said == line.rstrip() and said and not hit and not said.startswith(BETWEEN):
            break
    return end


def parted(text: str) -> tuple[list[str], list[str]]:
    """Returns:
        The lines of a note's head without its fences, none for a note
        without one, and the lines of its body.
    """
    lines = text.removeprefix(MARK).splitlines()
    first = next((at for at, line in enumerate(lines) if line.strip()), len(lines))
    if first == len(lines) or lines[first].strip() != FENCE:
        return [], lines
    below = lines[first + 1:]
    fence = next((at for at, line in enumerate(below) if line.strip() == FENCE), None)
    if fence is not None:
        return below[:fence], below[fence + 1:]
    end = unclosed(below)
    return (below[:end], below[end:]) if end else ([], lines)


def said(text: str) -> dict[str, str]:
    """Returns:
        Per name of the head in small letters the line that gives it, the
        first one of a name; an indented name counts like any other, as
        brief.py reads applies:. A level or a circle the head names in a way
        this cannot read is UNREADABLE.
    """
    head, found = [line.strip() for line in parted(text)[0]], {}
    for line in head:
        hit = FIELD.fullmatch(line)
        if hit:
            found.setdefault(hit.group(1).lower(), line)
    for name in map(str.lower, SPOKEN.findall("\n".join(head))):
        if name not in found or not value(found[name]):
            found[name] = f"{name}: {UNREADABLE}"
    return found


def value(line: str) -> str:
    """Args:
        line: one of said().

    Returns:
        What it gives, without quotes around it.
    """
    return FIELD.fullmatch(line).group(2).strip().strip("'\"")


def fields(text: str) -> dict[str, str]:
    """Returns:
        Per name of said() its value on one line.
    """
    return {name: value(line) for name, line in said(text).items()}


def belongs(line: str, depth: int) -> bool:
    """Returns:
        Whether a line is a part of the field that starts at that depth.
    """
    own = len(line) - len(line.lstrip())
    return own > depth or (own == depth and line.lstrip().startswith("- "))


def others(head: list[str], names: Collection[str]) -> list[str]:
    """Args:
        head: the lines of a head.
        names: names of fields.

    Returns:
        The lines of every other field, with each blank line and comment:
        neither one of these fields nor what belongs to it.
    """
    kept, dropped = [], None
    for line in head:
        said = line.strip()
        if said and not said.startswith("#"):
            if dropped is not None and belongs(line, dropped):
                continue
            hit = FIELD.fullmatch(said)
            dropped = len(line) - len(line.lstrip()) if hit and hit.group(1).lower() in names else None
            if dropped is not None:
                continue
        kept.append(line)
    return kept


def written(text: str, given: dict[str, str]) -> str:
    """Args:
        text: a note.
        given: values for names of WRITABLE, "" to drop the line.

    Returns:
        The note with exactly these values in its head, every other line as
        it was; a note without a head gets one.
    """
    head, body = parted(text)
    lines = [f"{name}: {' '.join(value.split())}" for name, value in given.items() if value.strip()]
    return "\n".join([FENCE, *others(head, given), *lines, FENCE, *body]) + "\n"
