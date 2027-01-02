"""Returns:
    answered(): whether a command carries the answer waiting.py misses: a
    git message glued to its option, the second -q of apt-get, which stands
    for its -y (apt and aptitude ask on), or a pacman that only refreshes its
    lists. Each reader knows every word it lets pass; any other word leaves
    the command to waiting.py.
"""

from __future__ import annotations

import os
import re
from typing import NamedTuple

QUIET = re.compile(r"(?:-q|--quiet)=(\d)")
APT = re.compile(r"-[dfmquV]+")
APT_LONG = frozenset({"--quiet", "--no-install-recommends", "--install-recommends", "--no-install-suggests", "--download-only", "--fix-broken", "--fix-missing", "--reinstall", "--only-upgrade", "--no-upgrade"})
REFRESH = re.compile(r"-[Syqv]+")
REFRESH_LONG = {"--sync": "S", "--refresh": "y", "--quiet": "", "--verbose": "", "--noprogressbar": ""}
MESSAGE = frozenset({"-m", "-F", "--message", "--file"})


class Options(NamedTuple):
    """Args:
        plain: what takes no value, a letter as -a.
        glued: the letters whose value, if any, is the rest of their word.
        valued: what takes the rest of its word or else the next one.
    """

    plain: frozenset[str]
    glued: frozenset[str]
    valued: frozenset[str]


GIT = {
    "commit": Options(
        frozenset({"-a", "-q", "-s", "-v", "-n", "-i", "-o", "--all", "--quiet", "--signoff", "--verbose", "--no-verify", "--include", "--only", "--amend", "--allow-empty", "--no-edit", "--no-gpg-sign", "--reset-author"}),
        frozenset({"-S", "-u"}), MESSAGE | {"--author", "--date", "--trailer", "--cleanup"}),
    "tag": Options(frozenset({"-a", "-s", "-f", "--annotate", "--sign", "--force"}), frozenset(), MESSAGE | {"-u", "--local-user", "--trailer", "--cleanup"}),
}


def letters(word: str, options: Options) -> list[str] | None:
    """Returns:
        The options of a word of letters such as -am"x y", up to the one that
        takes the rest; None for a letter options lacks and for the value -,
        which reads what nobody types.
    """
    found = []
    for at, letter in enumerate(word[1:], 2):
        name = f"-{letter}"
        found.append(name)
        if name in options.valued | options.glued:
            return None if word[at:] == "-" else found
        if name not in options.plain:
            return None
    return found


def named(word: str, options: Options) -> list[str] | None:
    if not word.startswith("--"):
        return letters(word, options)
    name = word.partition("=")[0]
    return [name] if name in options.valued or word in options.plain else None


def given(args: list[str], options: Options) -> frozenset[str]:
    """Returns:
        The options args name, none once options lacks one of them: it might
        open an editor or take the word behind it.
    """
    found: set[str] = set()
    words = iter(args)
    for word in words:
        if word == "--":
            break
        if not word.startswith("-"):
            continue
        names = named(word, options)
        if names is None:
            return frozenset()
        found.update(names)
        if word in options.valued or names[-1] in options.valued and len(word) == len(names) + 1:
            next(words, None)
    return frozenset(found)


def quiet_twice(args: list[str]) -> bool:
    """Returns:
        Whether apt-get ends at quiet level 2, which asks nothing: each q
        adds one, -q=<n> sets it.
    """
    level = 0
    for word in (word for word in args if word.startswith("-")):
        fixed = QUIET.fullmatch(word)
        if fixed is None and not APT.fullmatch(word) and word not in APT_LONG:
            return False
        level = int(fixed[1]) if fixed else level + (1 if word == "--quiet" else 0 if word.startswith("--") else word.count("q"))
    return level > 1


def only_refreshes(args: list[str]) -> bool:
    if not all(REFRESH.fullmatch(word) or word in REFRESH_LONG for word in args):
        return False
    named = [REFRESH_LONG[word] for word in args if word in REFRESH_LONG]
    return {"S", "y"} <= set("".join([*named, *(word for word in args if word not in REFRESH_LONG)]))


def answered(run: list[str]) -> bool:
    """Args:
        run: a simple command from its program on, a git call without the
            options in front of its git command.
    """
    match [*map(os.path.basename, run[:1]), *run[1:]]:
        case ["git", ("commit" | "tag") as step, *args]:
            return not given(args, GIT[step]).isdisjoint(MESSAGE)
        case ["apt-get", *args]:
            return quiet_twice(args)
        case ["pacman", *args]:
            return only_refreshes(args)
        case _:
            return False
