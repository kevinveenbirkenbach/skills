"""Which released versions a range of npm, PyPI or crates.io lets in."""

from __future__ import annotations

import re
from typing import NamedTuple

Release = tuple[int, ...]

TERM = re.compile(r"(\^|~=|~|={1,3}|!=|<=|>=|<|>|)\s*v?(\d+(?:\.(?:\d+|[xX*]))*|[xX*])((?:[-+.]?[A-Za-z][\w.+-]*|[-+][\w.+-]+)?)")
REST = re.compile(r"\d+|[a-z]+")
HYPHEN = re.compile(r"(\d\S*)\s+-\s+(\d\S*)")
RELEASED = re.compile(r"v?(?:\d+!)?(\d+(?:\.\d+)*)(.*)")
FINAL = re.compile(r"(?:[.-]?post.*|\+.*)?")
PARTS = 6
LONGEST = 1000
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


def numbers(named: str) -> Release:
    return tuple(int(part) for part in named.split(".") if part.isdigit())


def term(sign: str, named: str, registry: str) -> Term:
    """Args:
        named: the version of the condition, perhaps with a wildcard.
        registry: whose rules count. For crates a version without a sign
            stands for all that are compatible with it; for pypi `<=1` ends
            at 1.0, for the others before 2.0.
    """
    given = numbers(named)
    start = full(given)
    if not given:
        return Term(sign, start, NEVER)
    whole = named[-1] in "xX*" or (len(given) < 3 and sign in (("", "=") if registry == "pypi" else ("", "=", "<=", ">")))
    at = fixed("^" if sign == "" and registry == "crates" else sign, given, whole)
    return Term(sign, start, full((*start[:at], start[at] + 1)))


def fixed(sign: str, numbers: Release, whole: bool) -> int:
    """Args:
        whole: whether the numbers name all releases that start with them.

    Returns:
        The place of the last number that may not grow without leaving what
        the condition names.
    """
    last = len(numbers) - 1
    if sign == "^":
        return next((index for index, number in enumerate(numbers) if number), last)
    if sign in ("~", "~="):
        return min(1, last) if sign == "~" else max(0, last - 1)
    return last if whole else PARTS - 1


def terms(asked: str, registry: str) -> list[list[Term]]:
    """Returns:
        The alternatives of the range, each as conditions that hold together.

    Raises:
        ValueError: a part of the range is in no form known here.
    """
    if len(asked) > LONGEST:
        raise ValueError(f"the range has more than {LONGEST} characters")
    ways = []
    for way in re.split(r"\|\|?", HYPHEN.sub(r">=\1 <=\2", asked)):
        if TERM.sub("", way).strip(" ,"):
            raise ValueError(f"the range {asked} has a form this script does not know")
        ways.append([term(sign, named, registry) for sign, named, _ in TERM.findall(way)])
    return ways


def lets_in(asked: str, version: str, registry: str) -> bool:
    """Returns:
        Whether the version fits; a tag, or a range in no form known here,
        lets in any. So does a bound such as `>1.0-beta.3` any 1.0, since
        fits compares only numbers.
    """
    try:
        ways = terms(asked, registry)
        early = {full(numbers(named)) for _, named, rest in TERM.findall(asked) if rest}
        return any(release in early or fits(release, ways) for _, release, _ in read(version, registry))
    except ValueError:
        return True


def ends(versions: list[str], asked: str, registry: str) -> tuple[str, str]:
    """Args:
        versions: every released version.

    Returns:
        The newest version the range lets in, and the lowest one, "" for a
        range that names no lower end. A version before its release counts
        only when no other fits.

    Raises:
        ValueError: no version fits, or the range cannot be read.
    """
    ways = terms(asked, registry)
    fitting = [(*told, version) for version in versions for told in read(version, registry) if fits(told[1], ways)]
    if not fitting:
        raise ValueError(f"no released version fits {asked}")
    pool = [entry for entry in fitting if entry[0]] or fitting
    return max(pool)[-1], min(pool)[-1] if all(map(from_below, ways)) else ""


def fits(release: Release, ways: list[list[Term]]) -> bool:
    return any(all(one.holds(release) for one in way) for way in ways)


def read(version: str, registry: str) -> list[tuple[bool, Release, tuple]]:
    """Returns:
        Whether the version is a final one, its numbers, and what orders two
        with the same numbers: for pypi a dev release comes before all
        others. Nothing for a version without numbers.
    """
    found = RELEASED.fullmatch(version)
    if not found:
        return []
    parts = REST.findall(found[2].lower())
    rest = [(0, int(part), "") if part.isdigit() else (-1 if registry == "pypi" and part == "dev" else 1, 0, part) for part in parts]
    return [(bool(FINAL.fullmatch(found[2])), full(numbers(found[1])), (*rest, (0, -1, "")))]


def from_below(way: list[Term]) -> bool:
    return any(one.start != full(()) and one.sign not in ("!=", "<", "<=") for one in way)
