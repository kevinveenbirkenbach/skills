from __future__ import annotations

from typing import NamedTuple

AGENT, CIRCLE, REPOSITORY, EVERYONE = "agent", "circle", "repository", "all"
LAPTOP = "laptop"
RELEASED = (REPOSITORY, EVERYONE)


class Reader(NamedTuple):
    """Args:
        agent: the name of the agent that reads, folded.
        circles: the circles it is in (circles_of()).
        repository: owner/name of the repository it works in, "" outside of
            one.
    """

    agent: str
    circles: frozenset[str]
    repository: str


def reach(circles: dict[str, dict], circle: str) -> frozenset[str]:
    """Args:
        circles: per circle {"name", "agents", "people", "circles"}.
        circle: the circle whose agents are asked for.

    Returns:
        Its agents and those of its subcircles, each once.
    """
    found: set[str] = set()
    seen: set[str] = set()
    waiting = [circle]
    while waiting:
        at = waiting.pop()
        if at in seen or at not in circles:
            continue
        seen.add(at)
        found |= set(circles[at]["agents"])
        waiting += circles[at]["circles"]
    return frozenset(found)


def circles_of(circles: dict[str, dict], agent: str, folded: object) -> frozenset[str]:
    """Args:
        agent: the name of an agent.
        folded: acl.py's folded(), the one rule when two names are the same.

    Returns:
        Every circle the agent is in, directly or by a subcircle.
    """
    name = folded(agent)
    return frozenset(circle for circle in circles if name and name in map(folded, reach(circles, circle)))


def claimed(head: dict[str, str]) -> str:
    """Args:
        head: notehead.fields() of a note.

    Returns:
        The level the head gives the note without a release: LAPTOP for an
        old note, CIRCLE with a circle, else AGENT, also for a level that is
        none.
    """
    level, circle = head.get("level", ""), head.get("circle", "")
    if not level and not circle:
        return LAPTOP
    return CIRCLE if circle and level in ("", CIRCLE, *RELEASED) else AGENT


def narrowed(before: dict[str, str], after: dict[str, str]) -> bool:
    """Args:
        before: notehead.fields() of a note as it is.
        after: those it gets.

    Returns:
        Whether an agent that sees the note by its head sees it no longer.
    """
    old, new = claimed(before), claimed(after)
    if old == AGENT or new == LAPTOP:
        return False
    return new != old or (new == CIRCLE and before["circle"] != after["circle"])


def released_to(release: dict | None, repository: str) -> str:
    """Args:
        release: a note's row in the ledger, None without one.
        repository: owner/name of a repository, "" for none.

    Returns:
        The level it is released to for that repository, "" when it is not.
    """
    if release is None or (release["level"] == REPOSITORY and release["repository"] != repository):
        return ""
    return release["level"]


def seen_as(head: dict[str, str], author: str, reader: Reader) -> str:
    """Args:
        head: notehead.fields() of the text that lies in the note now.
        author: who wrote that text, folded.
        reader: who asks.

    Returns:
        The level by which the reader sees that text, "" when it does not. A
        release says nothing here: it names one text of the history, which
        released_to() judges.
    """
    level = claimed(head)
    if level == LAPTOP:
        return LAPTOP
    if author == reader.agent and author:
        return level
    return CIRCLE if level == CIRCLE and head["circle"] in reader.circles else ""
