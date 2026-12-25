from __future__ import annotations

import itertools
import re
import shlex

from ..harbour_release import DEPLOYS, mine
from ..inventory_walk import HOST

SHELLS = frozenset({"sh", "bash", "dash", "zsh"})
SCRIPT_FLAG = re.compile(r"-[A-Za-z]*c[A-Za-z]*")
LIMIT_FLAGS = ("-l", "--limit")
LIMIT_JOINED = re.compile(r"(?:--limit=|-l)(.+)")


def limit_of(words: list[str]) -> str | None:
    """Returns:
        The value of the first -l or --limit option of a command's words,
        given as its next word or joined to it; None without one.
    """
    for index, word in enumerate(words):
        if word in LIMIT_FLAGS:
            return words[index + 1] if index + 1 < len(words) else None
        joined = LIMIT_JOINED.fullmatch(word)
        if joined:
            return joined.group(1)
    return None


def inline_script(words: list[str]) -> str | None:
    """Returns:
        The script a shell among words runs inline, the word after the
        first of its options that holds c (-c, -lc, -ec), "" when that word
        is missing; None without such an option.
    """
    shell = next((at for at, word in enumerate(words) if word.rsplit("/", 1)[-1] in SHELLS), None)
    options = list(itertools.takewhile(lambda word: word.startswith("-"), words[shell + 1:])) if shell is not None else []
    flag = next((at for at, word in enumerate(options) if SCRIPT_FLAG.fullmatch(word)), None)
    script = None if flag is None else shell + flag + 2
    return None if script is None else words[script] if script < len(words) else ""


def script_of(words: list[str]) -> list[str]:
    """Returns:
        The words of the script a shell runs inline (bash -lc '...'), the
        innermost of nested ones; words themselves for any other command,
        none for a script that does not split, whose shell options would
        else read as a limit.
    """
    script = inline_script(words)
    while script is not None:
        try:
            words = shlex.split(script)
        except ValueError:
            return []
        script = inline_script(words)
    return words


def target_of(cmd: object) -> str | None:
    """Returns:
        The host a deploy command names by its own host argument (406
        decision 9), its limit_of() when that is one host name, read inside
        the script_of() a shell runs; None for a command without one or
        naming a pattern, a list or a group expression. The deploy ship of
        395 sails for a target it reads, the waiting ship of 406 stands for
        one it cannot, so each running deploy is exactly one ship.
    """
    try:
        words = shlex.split(cmd) if isinstance(cmd, str) else []
    except ValueError:
        return None
    found = limit_of(script_of(words))
    return found if found is not None and HOST.fullmatch(found) else None


def deploying(row: dict) -> bool:
    """Returns:
        Whether row, a queue entry or history row, is of a deploy kind.
    """
    kind = row.get("kind")
    return isinstance(kind, str) and kind.startswith(DEPLOYS)


def planet_at(workdir: object, places: dict[str, list[str]]) -> str | None:
    """Returns:
        The planet one of whose homes holds workdir, the deepest home
        winning; None for a workdir outside every planet.
    """
    found = [(len(place), name) for name, kept in places.items() for place in kept if mine(workdir, [place])]
    return max(found)[1] if found else None
