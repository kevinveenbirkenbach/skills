"""Which released versions a range of npm, PyPI or crates.io lets in."""

from __future__ import annotations

import re
from typing import NamedTuple

Release = tuple[int, ...]

TERM = re.compile(r"(\^|~=|~|={1,3}|!=|<=|>=|<|>|)\s*v?(\d+(?:\.(?:\d+|[xX*]))*|[xX*])((?:[-+.]?[A-Za-z][\w.+-]*|[-+][\w.+-]+)?)")
HYPHEN = re.compile(r"(\d\S*)\s+-\s+(\d\S*)")
RELEASED = re.compile(r"v?(?:\d+!)?(\d+(?:\.\d+)*)(.*)")
FINAL = re.compile(r"(?:[.-]?post.*|\+.*)?")
PARTS = 6
INSIDE = ("", "=", "==", "===", "^", "~", "~=")
NEVER = (1 << 62,)


class Term(NamedTuple):
    """Attributes:
        start: the release that this one condition of a range names.
        end: the first one that no longer counts as start, so 2.0 for the
            start 1.x.
    """

    sign: str
    start: Release
    end: Release

    def holds(self, release: Release) -> bool:
        inside = self.start <= release < self.end
        others = {"!=": not inside, "<": release < self.start, "<=": release < self.end, ">": release >= self.end, ">=": release >= self.start}
        return (dict.fromkeys(INSIDE, inside) | others)[self.sign]


def full(numbers: Release) -> Release:
    return (*numbers, *(0,) * PARTS)[:PARTS]


def term(sign: str, named: str, bare_is_caret: bool) -> Term:
    """Args:
        named: the version of the condition, perhaps with a wildcard.
        bare_is_caret: whether a version without a sign stands for all that
            are compatible with it, as Cargo reads it.
    """
    numbers = tuple(int(part) for part in named.split(".") if part.isdigit())
    start = full(numbers)
    if not numbers:
        return Term(sign, start, NEVER)
    at = fixed("^" if sign == "" and bare_is_caret else sign, numbers, named[-1] in "xX*")
    return Term(sign, start, full((*start[:at], start[at] + 1)))


def fixed(sign: str, numbers: Release, wildcard: bool) -> int:
    """Returns:
        The place of the last number that may not grow without leaving what
        the condition names.
    """
    last = len(numbers) - 1
    if sign == "^":
        return next((index for index, number in enumerate(numbers) if number), last)
    if sign in ("~", "~="):
        return min(1, last) if sign == "~" else max(0, last - 1)
    return last if wildcard or (last < 2 and sign in ("", "=")) else PARTS - 1


def terms(asked: str, bare_is_caret: bool) -> list[list[Term]]:
    """Returns:
        The alternatives of the range, each as conditions that hold together.

    Raises:
        ValueError: a part of the range is in no form known here.
    """
    ways = []
    for way in re.split(r"\|\|?", HYPHEN.sub(r">=\1 <=\2", asked)):
        if TERM.sub("", way).strip(" ,"):
            raise ValueError(f"the range {asked} has a form this script does not know")
        ways.append([term(sign, named, bare_is_caret) for sign, named, _ in TERM.findall(way)])
    return ways


def ends(versions: list[str], asked: str, bare_is_caret: bool) -> tuple[str, str]:
    """Args:
        versions: every released version.

    Returns:
        The newest version the range lets in, and the lowest one, "" for a
        range that names no lower end. A version before its release counts
        only when no other fits.

    Raises:
        ValueError: no version fits, or the range cannot be read.
    """
    ways = terms(asked, bare_is_caret)
    fitting = [(final, release, version) for version in versions for final, release in read(version) if fits(release, ways)]
    if not fitting:
        raise ValueError(f"no released version fits {asked}")
    pool = [entry for entry in fitting if entry[0]] or fitting
    return max(pool)[2], min(pool)[2] if all(map(from_below, ways)) else ""


def fits(release: Release, ways: list[list[Term]]) -> bool:
    return any(all(one.holds(release) for one in way) for way in ways)


def read(version: str) -> list[tuple[bool, Release]]:
    """Returns:
        Whether the version is a final one, and its numbers; nothing for a
        version without numbers.
    """
    found = RELEASED.fullmatch(version)
    return [(bool(FINAL.fullmatch(found[2])), full(tuple(map(int, found[1].split(".")))))] if found else []


def from_below(way: list[Term]) -> bool:
    return any(one.start != full(()) and one.sign not in ("!=", "<", "<=") for one in way)
