"""What each task of the approved waiting list does now (requirement 480)."""

from __future__ import annotations

from typing import NamedTuple

import cloud_door as door
import cloud_use as use

PATIENCE = 1500
PAUSE = 600
LONGEST = 6 * 3600
TRIES = 6
PINS = (1, 2, 3)
PRIORITY, REGULAR = "priority", "regular"
WAITS, CHANGED, STARTS, WORKS, SILENT, HANDED, OVER, BEFORE = "waiting", "changed", "starting", "working", "no sign of life", "handed in", "over", "started before"
AT_WORK = (STARTS, WORKS, SILENT)
ENDED = frozenset({"merged", "closed"})
FINISHED = frozenset({"done", "handed over"})
BROKEN = frozenset({"failed", "wrong user"})


class Facts(NamedTuple):
    """Args:
        now: epoch seconds.
        seen: up to when every source of signs of life was read.
        agents: the list of the host's timer, by topic.
        over: when each agent that left the list ended, by topic.
        packages: the newest package of each topic.
        unread: the time of the newest package the store lists and does not
            give out, by topic: nobody knows what its agent handed in.
        pins: the pin of each task the operator or the chairman gave one.
        use: cloud_use.forecast() of each account.
    """

    now: float
    seen: float
    agents: dict[str, dict]
    over: dict[str, float]
    packages: dict[str, dict]
    unread: dict[str, float]
    pins: dict[str, int]
    use: dict[str, dict]


def start_of(task: dict, starts: dict[str, dict]) -> dict:
    """Args:
        starts: what the ledger holds of each topic.

    Returns:
        The start of the task, door.FRESH where the ledger holds none or that of
        an earlier approval. One a round began since the approval is its own.
    """
    held = starts.get(task["topic"])
    if held is not None and (held["approved"] == task["approved"] or reached(held["at"], task["approved"])):
        return {**held, "approved": task["approved"]}
    return {**door.FRESH, "approved": task["approved"]}


def failed(start: dict, trouble: str, now: float) -> dict:
    """Returns:
        start after one that brought no session: it is tried again after a
        pause that doubles each time, so it never keeps the others waiting,
        and after TRIES failures only once it is approved anew.
    """
    count = start["failed"] + 1
    pause = min(LONGEST, PAUSE * 2 ** (count - 1))
    coming = f"the next one comes after {pause // 60} minutes" if count < TRIES else "no other one comes before the task is approved anew"
    return {**start, "at": None, "url": "", "failed": count, "again": now + pause, "reason": f"start number {count} failed, {coming}: {trouble}"}


def pin_of(task: dict, pins: dict[str, int]) -> int | None:
    """Returns:
        The pin of the task: of the row of the register it names, else of the
        one whose last part is its topic.
    """
    if task["task"]:
        return pins.get(task["task"])
    return next((pin for name, pin in sorted(pins.items()) if name.rpartition("/")[2] == task["topic"]), None)


def lane_of(pin: int | None) -> str:
    return PRIORITY if pin in PINS else REGULAR


def reached(moment: float | None, since: float) -> bool:
    return moment is not None and moment >= since


def life_of(topic: str, facts: Facts) -> float | None:
    """Returns:
        The last sign of life of the agent of topic: a push, a status or a
        package; its start alone is none.
    """
    agent, package = facts.agents.get(topic), facts.packages.get(topic)
    signs = [agent[name] for name in ("pushed", "told", "spoke")] if agent else []
    return max((at for at in (*signs, package["at"] if package else None) if at is not None), default=None)


def known_before(task: dict, facts: Facts) -> bool:
    """Returns:
        Whether an agent of this topic worked before the waiting list
        started one: a finished session never becomes a new start.
    """
    agent = facts.agents.get(task["topic"])
    return task["topic"] in facts.over or task["topic"] in facts.packages or (agent is not None and agent["state"] not in door.UNSTARTED)


def judged(topic: str, since: float, facts: Facts) -> str:
    """Returns:
        HANDED or OVER by what the list says of the agent of topic, "" while
        it works. A state it told counts from when it told it, one GitHub
        shows from its last sign of life.
    """
    agent = facts.agents.get(topic)
    if agent is None:
        return ""
    if agent["state"] in ENDED:
        return OVER if reached(agent["ended"], since) else ""
    states, said = door.states_of(agent), life_of(topic, facts) if agent["told"] is None else agent["told"]
    if not reached(said, since):
        return ""
    return OVER if states & BROKEN else HANDED if states & FINISHED else ""


def ended_since(topic: str, since: float, facts: Facts) -> str:
    """Returns:
        HANDED or OVER once the work that began at since ended, else "".
    """
    if reached(facts.over.get(topic), since):
        return OVER
    return HANDED if door.handed_in(facts.packages, topic, since) else judged(topic, since, facts)


def quiet(topic: str, start: dict, facts: Facts) -> bool:
    """Returns:
        Whether the start of topic gave neither a sign of life nor one of its
        end for PATIENCE, as far as the sources reach.
    """
    at = start["at"]
    return at is not None and facts.seen - at >= PATIENCE and not reached(life_of(topic, facts), at) and not ended_since(topic, at, facts)


def unread(topic: str, since: float, facts: Facts) -> bool:
    """Returns:
        Whether GitHub or the store gave no answer for the agent of topic, so
        that nobody can call it silent.
    """
    agent = facts.agents.get(topic)
    return reached(facts.unread.get(topic), since) or (agent is not None and agent["unread"])


def settled(topic: str, start: dict, facts: Facts) -> dict:
    """Args:
        start: start_of() the task of topic.

    Returns:
        start with silent as it stands now: its session may run although
        nobody hears of it, so it never becomes a start that waits again.
    """
    silent = quiet(topic, start, facts)
    return start if silent and unread(topic, start["at"], facts) else {**start, "silent": silent}


def unended(topic: str, start: dict, facts: Facts) -> bool:
    """Returns:
        Whether topic started and nobody saw a sign of its end.
    """
    return start["at"] is not None and not ended_since(topic, start["at"], facts)


def stands(topic: str, start: dict, facts: Facts) -> bool:
    """Returns:
        Whether the start of topic still takes a place: until a sign of its
        end, and without a sign of life until its age is a day, which no
        jump of the wall clock moves.
    """
    return unended(topic, start, facts) and (not settled(topic, start, facts)["silent"] or start["aged"] < door.DAY)


def silence_of(start: dict) -> str:
    """Returns:
        What to do about a silent start, in words.
    """
    seen = "its session may still run" if start["url"] else f"nobody saw the address of a session, and there may be one{': ' if start['reason'] else ''}{start['reason']}"
    return f"it gave no sign of life within {PATIENCE // 60} minutes after its start; {seen}. It does not start again by itself: look for the session, then withdraw the task, which frees its place and lets it be approved anew"


def state_of(task: dict, start: dict, facts: Facts) -> tuple[str, str]:
    """Args:
        start: settled() of the task.

    Returns:
        (state, reason in words) of a task whose text is the approved one.
    """
    topic = task["topic"]
    if start["at"] is not None:
        if ended := ended_since(topic, start["at"], facts):
            return ended, ""
        if start["silent"]:
            return SILENT, silence_of(start)
        hidden = "the store does not give out its package, so nobody knows whether it works" if reached(facts.unread.get(topic), start["at"]) else ""
        return (WORKS, "") if reached(life_of(topic, facts), start["at"]) else (STARTS, start["reason"] or hidden)
    if not task["session"] and known_before(task, facts):
        return BEFORE, "an agent of this topic started before; name its session or take another topic"
    return WAITS, start["reason"]


def order_of(task: dict, pins: dict[str, int]) -> tuple[int, int]:
    """Returns:
        The rank of a waiting task: the Priority lane by its pin, then the
        Regular lane, each in the order of the approval.
    """
    pin = pin_of(task, pins)
    return (pin if lane_of(pin) == PRIORITY else len(PINS) + 1), task["place"]


def braked(task: dict, facts: Facts) -> str:
    """Returns:
        Why the use of its account keeps the task from starting, "" when it
        does not: a warning holds the Regular lane alone.
    """
    account = facts.use[task["account"]]
    free = account["level"] == use.OPEN or (account["level"] == use.WARNED and lane_of(pin_of(task, facts.pins)) == PRIORITY)
    return "" if free else account["reason"]


def held_back(task: dict, start: dict, busy: set[str], facts: Facts) -> str:
    """Args:
        busy: the sessions other starts work in.

    Returns:
        Why a waiting task cannot take the next free place, "" when it can.
    """
    if reason := braked(task, facts):
        return reason
    if task["session"] in busy:
        return "its session still works on another task"
    return start["reason"] if start["again"] > facts.now or start["failed"] >= TRIES else ""
