"""The signed changes of the agents' notes, their copies (requirement 452), their
circles and their releases (requirement 451). The hub and the runner check an
argv the same way here.
"""

from __future__ import annotations

import re

import signing

KIND = "notes"
BACK = "back"
SET = "set"
CIRCLE, DROP, RELEASE, RECALL, HANDING, ORDER = "circle", "drop", "release", "recall", "handing", "order"
SCRIPTS = {BACK: "history.py", SET: "backup.py", **dict.fromkeys((CIRCLE, DROP, RELEASE, RECALL, HANDING, ORDER), "circles.py")}
COMMIT = re.compile(r"[0-9a-f]{40}")
NOTE = re.compile(r"\.claude/projects/[^/]+/memory/.+")
FOLDER = re.compile(r"(?:/[^/\x00-\x1f\x7f]+)+")
SERVER = re.compile(r"sftp:(?:[A-Za-z0-9_][A-Za-z0-9._-]{0,63}@)?[A-Za-z0-9][A-Za-z0-9.-]{0,252}:(/.+)")
NUMBERS = ("--hours", "--daily", "--weekly", "--monthly")
NUMBER = re.compile(r"[1-9][0-9]{0,2}")
PAUSED = "--paused"
TARGET = "--target"
TARGETS = 8
LONGEST = 1024
CIRCLE_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
PERSON_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9_][A-Za-z0-9._-]{0,99}")
NAMED = "--name"
AGENT, PERSON, INNER = "--agent", "--person", "--circle"
NAME_LENGTH = 80
MEMBERS = 200
TO_ALL, TO_REPOSITORY = "all", "repository"
SWITCH = ("on", "off")


def plain(path: str) -> bool:
    return len(path) <= LONGEST and path.isprintable() and not {".", "..", ""} & set(path.lstrip("/").split("/"))


def target(text: str) -> bool:
    """Returns:
        Whether text is a folder as /a/b or as sftp:user@host:/a/b.
    """
    remote = SERVER.fullmatch(text)
    path = remote.group(1) if remote else text
    return bool(FOLDER.fullmatch(path)) and plain(path)


def settings(rest: list[str]) -> bool:
    numbers, more = rest[:8], rest[8:]
    if tuple(numbers[::2]) != NUMBERS or not all(NUMBER.fullmatch(number) for number in numbers[1::2]):
        return False
    more = more[1:] if more[:1] == [PAUSED] else more
    named = more[1::2]
    return len(more) == 2 * len(named) <= 2 * TARGETS and more[::2] == [TARGET] * len(named) and len(set(named)) == len(named) and all(map(target, named))


def way_back(rest: list[str]) -> bool:
    return len(rest) in (1, 2) and bool(COMMIT.fullmatch(rest[0])) and all(NOTE.fullmatch(note) and plain(note) for note in rest[1:])


def a_name(text: str) -> bool:
    """Returns:
        Whether text names a circle or an agent: one line of printable signs
        without a blank at its ends, which no program reads as an option.
    """
    return bool(text) and len(text) <= NAME_LENGTH and text.isprintable() and text == text.strip() and not text.startswith("-")


MEMBER = {AGENT: a_name, PERSON: PERSON_ID.fullmatch, INNER: CIRCLE_ID.fullmatch}


def can_join(pairs: list[tuple[str, str]]) -> bool:
    """Args:
        pairs: a kind and a member each.

    Returns:
        Whether they are at most MEMBERS, each named once and in the shape of
        its kind, the kinds in the order of MEMBER.
    """
    if len(pairs) > MEMBERS or len(set(pairs)) != len(pairs) or not all(kind in MEMBER for kind, _ in pairs):
        return False
    order = [list(MEMBER).index(kind) for kind, _ in pairs]
    return order == sorted(order) and all(MEMBER[kind](member) for kind, member in pairs)


def circle(rest: list[str]) -> bool:
    if len(rest) < 3 or len(rest) % 2 == 0:
        return False
    key, named, name = rest[:3]
    return bool(CIRCLE_ID.fullmatch(key)) and named == NAMED and a_name(name) and can_join(list(zip(rest[3::2], rest[4::2], strict=True)))


def members(argv: list[str]) -> dict[str, list[str]]:
    """Args:
        argv: a circle change notes_argv() accepted.

    Returns:
        Per AGENT, PERSON and INNER the members it names, in its order.
    """
    pairs = list(zip(argv[4::2], argv[5::2], strict=True))
    return {kind: [member for named, member in pairs if named == kind] for kind in MEMBER}


def one_circle(rest: list[str]) -> bool:
    return len(rest) == 1 and bool(CIRCLE_ID.fullmatch(rest[0]))


def one_note(rest: list[str]) -> bool:
    return len(rest) == 1 and bool(NOTE.fullmatch(rest[0])) and plain(rest[0])


def release(rest: list[str]) -> bool:
    if len(rest) < 3 or not COMMIT.fullmatch(rest[0]) or not one_note(rest[1:2]):
        return False
    return rest[2:] == [TO_ALL] or (len(rest) == 4 and rest[2] == TO_REPOSITORY and bool(REPOSITORY.fullmatch(rest[3])))


def switch(rest: list[str]) -> bool:
    return len(rest) == 1 and rest[0] in SWITCH


def circles_ranked(rest: list[str]) -> bool:
    return 0 < len(rest) <= MEMBERS and len(set(rest)) == len(rest) and all(CIRCLE_ID.fullmatch(circle) for circle in rest)


SHAPES = {BACK: way_back, SET: settings, CIRCLE: circle, DROP: one_circle, RELEASE: release, RECALL: one_note, HANDING: switch, ORDER: circles_ranked}


def notes_argv(argv: object) -> list[str]:
    """Args:
        argv: `back <commit>` for every note or `back <commit> <note>` for
            one (NOTE, a path below the home), as history.py takes them, or
            `set --hours N --daily N --weekly N --monthly N [--paused]
            [--target <target>]...` as backup.py takes them: each N from 1
            to 999, at most TARGETS distinct targets (target()). Of
            circles.py `circle <id> --name <name> [--agent <name>]...
            [--person <id>]... [--circle <id>]...` in that order, `drop <id>`,
            `release <commit> <note> all`, `release <commit> <note>
            repository <owner/name>`, `recall <note>`, `handing on|off` and
            `order <id>...`, the circles in their rank (requirement 380).

    Returns:
        argv, whose first word names its script in SCRIPTS.

    Raises:
        signing.Refused for every other argv.
    """
    if not isinstance(argv, list) or not argv or not all(isinstance(part, str) for part in argv):
        raise signing.Refused("the argv is no list of texts")
    if argv[0] not in SHAPES or not SHAPES[argv[0]](argv[1:]):
        raise signing.Refused("the argv is no back <commit> [<note>], no set of the copies with folders as /a/b or sftp:user@host:/a/b, and no change of a circle or a release")
    return argv


def notes_item(argv: list[str]) -> dict:
    return {"kind": KIND, "argv": argv}
