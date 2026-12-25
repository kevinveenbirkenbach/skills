"""What the variables a shell command sets hold where an operator row is added."""

from __future__ import annotations

import collections
import itertools
import os
import re
from string import Template

import review_push

ASSIGNED = re.compile(r"([A-Za-z_]\w*)(\+?)=(.*)", re.DOTALL)
SETTERS = ("export", "declare", "local", "readonly", "typeset")
BRANCHES = ("then", "else", "elif", "do", "{", "!")
ALONE = re.compile(r"\$\{?(\w+)\}?")
LISTED = re.compile(r"\$\{(\w+)\[")
JOINTS = (re.compile(r"[;\n]+"), re.compile(r"\n*&&\n*"))
Setting = collections.namedtuple("Setting", "place name adds value")


def straight(tokens: list[str]) -> bool:
    """Returns:
        Whether every simple command runs, one after the other: joined by ;
        and line ends alone or by && alone, none in a branch or a loop.
    """
    marks = [token for token in tokens if review_push.ended(token)]
    return set(BRANCHES).isdisjoint(tokens) and any(all(map(joint.fullmatch, marks)) for joint in JOINTS)


def setting_of(part: re.Match, place: int) -> Setting:
    """Returns:
        What an ASSIGNED word at place sets; with += the value starts with the
        variable itself.
    """
    name, adds, value = part.groups()
    return Setting(place, name, bool(adds), (f"${{{name}}}" if adds else "") + os.path.expanduser(value))


def settings_of(words: list[str], at: int, lists: bool) -> list[Setting]:
    """Args:
        words: one simple command.
        at: the place of its first word.
        lists: whether an array opens behind its last word.

    Returns:
        What a command of nothing but assignments sets, the value None for an
        array; what one program gets, `D=/a make`, is not kept.
    """
    parts = [ASSIGNED.fullmatch(word) for word in words]
    if not all(part or word in (*SETTERS, *BRANCHES) or word.startswith("-") for word, part in zip(words, parts, strict=True)):
        return []
    found = [setting_of(part, at + place) for place, part in enumerate(parts) if part]
    return [*found[:-1], found[-1]._replace(value=None)] if lists and parts[-1] else found


def assigned(tokens: list[str]) -> list[Setting]:
    """Returns:
        Every variable the simple commands of tokens set, as settings_of().
    """
    found, at = [], 0
    for _, run in itertools.groupby(tokens, review_push.ended):
        words = list(run)
        behind = at + len(words)
        lists = "".join(tokens[behind : behind + 1]).startswith("(") and not words[-1].endswith("$")
        found += settings_of(words, at, lists)
        at = behind
    return found


def told(text: str, values: dict[str, str | None]) -> str | None:
    """Returns:
        text with each variable of values as its value, one values does not
        hold as it stands; None when it names one nobody can tell.
    """
    named = [values[name] for name in (*Template(text).get_identifiers(), *LISTED.findall(text)) if name in values]
    return None if None in named else Template(text).safe_substitute(values)


def held(tokens: list[str], start: int, around: dict[str, str | None]) -> dict[str, str | None]:
    """Args:
        start: where the words of the add begin.
        around: what the variables hold in the command the tokens stand in.

    Returns:
        around, HOME and what each variable the tokens set holds there; None
        for one nobody can tell: an array, or one set twice, behind the add
        or with += in a command that is not straight().
    """
    values = {"HOME": os.path.expanduser("~"), **around}
    settings, ordered = assigned(tokens), straight(tokens)
    often = collections.Counter(setting.name for setting in settings)
    for setting in settings:
        ahead = setting.place <= start
        if ordered and not ahead:
            break
        once = ahead and often[setting.name] == 1 and not setting.adds
        sure = setting.value is not None and (ordered or once)
        values[setting.name] = told(setting.value, values) if sure else None
    return values


def filled(text: str, values: dict[str, str | None]) -> str:
    """Returns:
        told() of the text, ValueError for a variable nobody can tell.
    """
    found = told(text, values)
    if found is None:
        raise ValueError(f"nobody can tell what a variable of {text!r} holds at the add")
    return found


def whole(word: str, values: dict[str, str | None]) -> str:
    """Returns:
        What the variable holds when the word is nothing else and values
        tells it, else the word.
    """
    name = ALONE.fullmatch(word)
    value = values.get(name[1]) if name else None
    return value if value else word


def unpacked(tokens: list[str], around: dict[str, str | None]) -> list[str]:
    """Returns:
        The tokens, a word that is only a variable as the words it holds,
        but not one behind an option, which takes it whole.
    """
    found = []
    for at, token in enumerate(tokens):
        taken = at > 0 and tokens[at - 1].startswith("-")
        value = token if taken or not ALONE.fullmatch(token) else whole(token, held(tokens, at, around))
        found += [token] if value == token else value.split()
    return found
