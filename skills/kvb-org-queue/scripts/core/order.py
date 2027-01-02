from __future__ import annotations

import contextlib
import shlex
from collections import Counter
from collections.abc import Callable, Iterable, Iterator

from kvbq_common import (
    AFTER,
    BARRIER,
    BOOKED_RAM,
    FAIR,
    FIFO,
    JUMP,
    LIFO,
    MINUTES,
    MOVED,
    OVERRIDE,
    PARKED,
    PARKED_BY,
    SHORTEST,
    SMALLEST_RAM,
    WSJF,
    ladders,
    priorities,
    shortlane,
    sibling,
)
from kvbq_settings import order_rule, profile_knobs, rules_of
from kvbq_signatures import claims

REGISTER: dict[str, object] = {}
HELD, MERGED, STORED = "held", "merged", "stored"


@contextlib.contextmanager
def remembered() -> Iterator[None]:
    """Yields:
        A block in which remember() reads each register view once; a block
        inside another shares the outer one's views.
    """
    if REGISTER:
        yield
        return
    REGISTER[HELD] = True
    try:
        yield
    finally:
        REGISTER.clear()


def remember(name: str, read: Callable[[], dict]) -> dict:
    """Args:
        name: the key of the view.
        read: reads the view.

    Returns:
        read(), called once per remembered() block, and on every call
        outside one.
    """
    if not REGISTER:
        return read()
    if name not in REGISTER:
        REGISTER[name] = read()
    return REGISTER[name]


def register_view() -> dict[str, dict]:
    return remember(MERGED, lambda: sibling("rasci").merged(False))


def mode_of(entry: dict, rules: list[dict], strict: dict[str, tuple[int, int]] | None = None) -> tuple[str, str | None]:
    """Args:
        strict: priorities.strictness() of the profiles, None for the
            preset modes alone.

    Returns:
        priorities.resolve() of entry under rules, its own mode from its
        OVERRIDE record (absolute when the record names none) first.
    """
    own = entry[OVERRIDE].get("mode", priorities.ABSOLUTE) if OVERRIDE in entry else None
    return priorities.resolve(entry, rules, own, strict)


def priority(entry: dict, ranks: dict[str, int], agents: dict[str, int],
             mode: tuple[str, str | None] = priorities.PLAIN) -> tuple[tuple, list[str]]:
    """Args:
        mode: mode_of() the entry: an absolute or flexible one ranks ahead
            of every normal one, behind the hotfixes (requirement 285).

    Returns:
        The sort key of entry in ordered() (hotfix first, then priority,
        then register rank, agent order, arrival) and the trace steps that
        name it; time waited never moves an entry, equal priority runs
        first in, first out (decision 334/11).
    """
    rank = ranks[entry["task"]] if entry["task"] in ranks else len(ranks)
    placed = agent_rank(entry["name"], agents)
    agent = len(agents) if placed is None else placed
    plain = mode[0] == priorities.NORMAL
    steps = [
        *(["hotfix first"] if entry["hotfix"] else []),
        *([] if plain else [f"{mode[0]} priority ({mode[1]}): ahead of normal jobs"]),
        f"rank {rank}" if entry["task"] in ranks else "unranked",
        *([] if placed is None else [f"agent order {agent}"]),
        f"arrival {entry['seq']}",
    ]
    return (not entry["hotfix"], plain, rank, agent, entry["seq"]), steps


def ordered(waiting: list[dict], ranks: dict[str, int], agents: dict[str, int],
            modes: dict[str, tuple[str, str | None]] | None = None, rule: str = FIFO) -> list[dict]:
    """Returns:
        waiting sorted by priority() (hotfix, priority mode, register rank,
        agent order, decision 334/13) and, among equals, by rule
        (order_rule()): FIFO the oldest arrival first, LIFO the newest,
        SHORTEST the fewest learned MINUTES, FAIR round robin, each agent's
        first job before its second, WSJF the highest WSJF score of the
        task first, SMALLEST_RAM the smallest BOOKED_RAM first (decision
        334/12); an unknown value goes last, then arrival; then
        moved_order().
    """
    parts = ladder_parts(waiting, ranks, agents, modes, rule)
    order = (ladders.HOTFIX, ladders.PROFILE, ladders.RANK, ladders.AGENT, ladders.ORDER)
    return moved_order(sorted(waiting, key=lambda e: tuple(value for step in order for value in parts[e["id"]][step])), modes)


def ladder_parts(waiting: list[dict], ranks: dict[str, int], agents: dict[str, int],
                 modes: dict[str, tuple[str, str | None]] | None, rule: str) -> dict[str, dict[str, tuple]]:
    """Returns:
        {entry id: {soft ladder step: its sort part}} (requirement 335):
        jump (pinned first, newest jump first), hotfix, profile (a leading
        mode first), rank, agent and order (the order rule's tail, arrival
        last); ordered() sorts by them in today's order.
    """
    found = modes or {}
    turns: dict[str, int] = {}
    seen: Counter = Counter()
    for entry in sorted(waiting, key=lambda e: e["seq"]):
        turns[entry["id"]] = seen[entry["name"]]
        seen[entry["name"]] += 1
    parts = {}
    for entry in waiting:
        hotfix, plain, rank, agent, seq = priority(entry, ranks, agents, found.get(entry["id"], priorities.PLAIN))[0]
        sizes = {SHORTEST: entry.get(MINUTES), WSJF: None if entry.get(WSJF) is None else -entry[WSJF], SMALLEST_RAM: entry.get(BOOKED_RAM)}
        size = sizes.get(rule)
        tails = {FIFO: (seq,), LIFO: (-seq,), FAIR: (turns[entry["id"]], seq)}
        parts[entry["id"]] = {
            ladders.JUMP: (0, -entry[JUMP]["ts"], entry[JUMP]["at"]) if JUMP in entry else (1, 0, 0),
            ladders.HOTFIX: (hotfix,), ladders.PROFILE: (plain,), ladders.RANK: (rank,), ladders.AGENT: (agent,),
            ladders.ORDER: tails.get(rule, (size is None, size or 0.0, seq)),
        }
    return parts


def laddered(waiting: list[dict], ranks: dict[str, int], agents: dict[str, int],
             modes: dict[str, tuple[str, str | None]] | None, rule: str, ladder: list[dict]) -> list[dict]:
    """Returns:
        waiting sorted by the parts (ladder_parts()) of the ladder's steps
        switched on, in its order, arrival last; a switched-off step sorts
        nothing. With move on, moved_order() pins the moved entries, and a
        jump that stands above move in the ladder still leads them
        (jumped()), as in today's order.
    """
    on = [s["step"] for s in ladder if s["on"]]
    parts = ladder_parts(waiting, ranks, agents, modes, rule)
    order = sorted(waiting, key=lambda e: (*(value for step in on if step != ladders.MOVE for value in parts[e["id"]][step]), e["seq"]))
    if ladders.MOVE in on:
        order = moved_order(order, modes)
        if ladders.JUMP in on and on.index(ladders.JUMP) < on.index(ladders.MOVE):
            order = jumped(order)
    return order


def jumped(order: list[dict]) -> list[dict]:
    """Returns:
        order led by every entry `queue.py jump` pinned (JUMP), the newest
        jump first and one jump's ids in the order given, ahead of the
        hotfixes too; the rest keeps its order.
    """
    ahead = sorted((e for e in order if JUMP in e), key=lambda e: (-e[JUMP]["ts"], e[JUMP]["at"]))
    return [*ahead, *(e for e in order if JUMP not in e)]


def grant_order(polling: list[dict], ranks: dict[str, int], agents: dict[str, int],
                modes: dict[str, tuple[str, str | None]] | None = None, rule: str = FIFO,
                ladder: list[dict] | None = None) -> list[dict]:
    """Returns:
        The waiting entries in the order a pass decides them before its
        drain and barriers: ordered() under modes (mode_of() by entry id),
        jumped(), or laddered() under a priority_ladder other than today's
        (ladders.soft()), then in_lines(), so a jumped entry still waits for
        the older entries of its line.
    """
    if ladder is not None:
        return in_lines(laddered(polling, ranks, agents, modes, rule, ladder))
    return in_lines(jumped(ordered(polling, ranks, agents, modes, rule)))


def barred(order: list[dict]) -> list[dict]:
    """Returns:
        order with every entry `queue.py barrier` pinned (BARRIER) right
        behind the entries that stood before it when the barrier was set
        (its ahead) and the jumped ones (JUMP), and before every other
        entry, whatever rank, hotfix, agent order or order rule says.
    """
    placed = list(order)
    for entry in [e for e in order if BARRIER in e]:
        keep = set(entry[BARRIER]["ahead"]) | {e["id"] for e in placed if JUMP in e}
        rest = [e for e in placed if e is not entry]
        placed = [*(e for e in rest if e["id"] in keep), entry, *(e for e in rest if e["id"] not in keep)]
    return placed


def moved_before(entry: dict, order: Iterable[dict], register: dict[str, dict],
                 modes: dict[str, tuple[str, str | None]] | None = None) -> str | None:
    """Args:
        entry: an entry `queue.py move` pinned (MOVED).
        order: waiting entries, in the order they stand.
        register: register_view().
        modes: the modes ordered() sorts by (profiled()), None while every
            profile leads.

    Returns:
        The id of the first entry of order that entry was moved before: the
        one the command named, or one that stood behind it then, as long as
        neither its task was pinned to a higher band since nor `queue.py
        override` lifted it since; a profile that keeps the rank lifts
        nothing. None once none of them is left.
    """

    def band(of: dict) -> int:
        pin = register.get(of["task"], {}).get("prio")
        return 1 if of["hotfix"] else pin if pin in (1, 2) else 3

    def leads(of: dict) -> bool:
        if OVERRIDE not in of or of[OVERRIDE]["ts"] <= entry[MOVED]["ts"]:
            return False
        return (of[OVERRIDE].get("mode") if modes is None else modes[of["id"]][0]) != priorities.NORMAL

    named, behind = entry[MOVED]["before"], entry[MOVED].get("behind", ())
    near = (e for e in order if (e["id"] == named and e["hotfix"]) or (e["id"] in (named, *behind) and band(e) >= band(entry) and not leads(e)))
    return next((e["id"] for e in near), None)


def moved_ahead(order: list[dict], head: dict, modes: dict[str, tuple[str, str | None]] | None = None) -> list[dict]:
    """Returns:
        The entries of order `queue.py move` placed before head
        (moved_before()); a hotfix and a jump stand ahead of it anyway.
    """
    pinned = [e for e in order if e is not head and not e["hotfix"] and JUMP not in e and MOVED in e]
    register = register_view() if pinned else {}
    return [e for e in pinned if moved_before(e, [head], register, modes) is not None]


def moved_order(order: list[dict], modes: dict[str, tuple[str, str | None]] | None = None) -> list[dict]:
    """Returns:
        order with every entry `queue.py move` pinned (MOVED), oldest move
        first, placed right before the first entry it was moved before
        (moved_before()) while one of them is in order and stands ahead of
        it; an entry without --hotfix never lands above one with it.
    """
    placed = list(order)
    pinned = sorted((e for e in order if MOVED in e), key=lambda e: e[MOVED]["ts"])
    register = register_view() if pinned else {}
    for entry in pinned:
        before = moved_before(entry, placed, register, modes)
        ids = [e["id"] for e in placed]
        if before is None or ids.index(entry["id"]) < ids.index(before):
            continue
        placed.remove(entry)
        at = ids.index(before)
        placed.insert(at if entry["hotfix"] else max(at, sum(bool(e["hotfix"]) for e in placed)), entry)
    return placed


def promoted(order: list[dict], drain: str | None, modes: dict[str, tuple[str, str | None]] | None = None) -> list[dict]:
    """Returns:
        order with drain, the entry the queue drains for, moved right behind
        the hotfixes, the entries `queue.py jump` pinned and those
        `queue.py move` placed before it (moved_ahead()), so the operator's
        own order still wins over the drain. Entries that rank before it
        would otherwise keep starting ahead of it, so the queue never empties
        for a head that fits only alone while the drain holds back every
        entry behind it. It stays in place while an entry enqueued before it
        shares one of its claims, so a line still runs by enqueue time.
    """
    head = next((e for e in order if e["id"] == drain), None)
    if head is None or head["hotfix"]:
        return order
    mine = set(claims(head))
    if any(e is not head and set(claims(e)) & mine and (e["enqueued"], e["seq"]) < (head["enqueued"], head["seq"]) for e in order):
        return order
    moved = moved_ahead(order, head, modes)
    rest = [e for e in order if e is not head and all(e is not m for m in moved)]
    at = next((index for index, e in enumerate(rest) if not e["hotfix"] and JUMP not in e), len(rest))
    return [*rest[:at], *moved, head, *rest[at:]]


def in_lines(order: list[dict]) -> list[dict]:
    """Returns:
        order with every entry moved behind each entry of order enqueued
        before it that shares one of its claims (claims()), so a line runs
        by enqueue time alone, whatever the rank; a hotfix moves behind
        older hotfixes only.
    """
    held = {e["id"]: set(claims(e)) for e in order}
    placed: dict[str, dict] = {}

    def place(entry: dict) -> None:
        if entry["id"] in placed:
            return
        for older in order:
            earlier = (older["enqueued"], older["seq"]) < (entry["enqueued"], entry["seq"])
            if earlier and held[older["id"]] & held[entry["id"]] and (older["hotfix"] or not entry["hotfix"]):
                place(older)
        placed[entry["id"]] = entry

    for entry in order:
        place(entry)
    return list(placed.values())


def profiled(entries: list[dict], rules: list[dict], knobs: dict[str, dict]) -> tuple[dict, dict, dict]:
    """Returns:
        ({id: mode_of()}, {id: the knobs of its profile or None}, {id: the
        mode ordered() sorts by: its own while its profile leads, else
        priorities.PLAIN}) over entries.
    """
    true_modes = {e["id"]: mode_of(e, rules, priorities.strictness(knobs)) for e in entries}
    knob = {entry_id: knobs.get(mode[0]) for entry_id, mode in true_modes.items()}
    modes = {entry_id: mode if knob[entry_id] and knob[entry_id]["order"] == priorities.LEADS else priorities.PLAIN
             for entry_id, mode in true_modes.items()}
    return true_modes, knob, modes


def row_modes(rows: list[tuple], rules: list[dict] | None, named: dict[str, dict]) -> tuple[dict, dict, dict]:
    return profiled([entry for _, entry, *_ in rows], rules or [], named)


def ladder_steps_of(cfg: dict, order: list[dict]) -> dict[str, str]:
    """Returns:
        ladders.deciding() of the waiting entries in grant order: the ladder
        step that put each where it stands (requirement 335).
    """
    _, _, modes = profiled(order, rules_of(cfg), profile_knobs(cfg))
    on = [s["step"] for s in ladders.stored(cfg) if s["on"]]
    parts = ladder_parts(order, register_ranks(), agent_ranks(), modes, order_rule(cfg))
    return ladders.deciding([{**e, "moved": MOVED in e} for e in order], parts, on)


def register_ranks() -> dict[str, int]:
    """Returns:
        Ranking.ranks() of kvb-org-rasci over the register: circle, agent,
        pin, WSJF (requirement 380); equal tasks share a rank, so their jobs
        run by arrival.
    """
    register = register_view()
    return sibling("rasci").order_of(register).ranks(register)


def register_scores() -> dict[str, float]:
    """Returns:
        {task: its WSJF score (rasci.wsjf())} for every register task that
        has one, for the WSJF order rule.
    """
    rasci = sibling("rasci")
    return {task: score[2] for task, row in register_view().items() if (score := rasci.wsjf(row)) is not None}


def agent_ranks() -> dict[str, int]:
    rasci = sibling("rasci")
    return {name: index for index, name in enumerate(name for name in rasci.agent_order() if name != rasci.UNASSIGNED)}


def agent_rank(name: object, agents: dict[str, int]) -> int | None:
    """Returns:
        The place in agents of the agent a holder name stands for: the name
        itself, else rasci.py's canonical_agent() of it, so "Main (session
        af1817ec)" or "Skills session" ranks as Main or Skills; None when
        agents lists neither.
    """
    if isinstance(name, str) and name in agents:
        return agents[name]
    if not agents:
        return None
    return agents.get(sibling("rasci").canonical_agent(name, set(agents)))


def parked_waits(entries: list[dict]) -> dict[str, str]:
    """Returns:
        {id of a waiting entry `queue.py park` set aside: PARKED_BY and its
        reason}, none for an overridden one: a Start now ends the parking.
    """
    return {e["id"]: PARKED_BY + e[PARKED]["reason"] for e in entries if e["status"] == "waiting" and PARKED in e and OVERRIDE not in e}


def unparked(entry: dict, now: float) -> bool:
    """Returns:
        Whether entry was parked; its parking is over and its seconds are
        added to shortlane.PARKED_SECONDS, so no share of late jobs counts them.
    """
    parked = entry.pop(PARKED, None)
    if parked is not None:
        entry[shortlane.PARKED_SECONDS] = shortlane.parked_seconds(entry) + round(max(0.0, now - parked["ts"]))
    return parked is not None


def after_waits(entries: list[dict], rules: list[dict] | None = None, knobs: dict[str, dict] | None = None) -> dict[str, str]:
    """Args:
        knobs: profile_knobs() of the config, the presets when None.

    Returns:
        {waiting entry id: why an unfinished `after` task of its register
        task holds it}, none for an overridden entry or one whose profile
        admits past the band (mode_of() under rules).
    """
    rasci = sibling("rasci")
    register = remember(STORED, rasci.load)
    named = priorities.by_name({}) if knobs is None else knobs
    waits = {}
    for entry in entries:
        task = entry["task"]
        ahead = [
            other for other in register.get(task, {}).get("after", [])
            if other in register and register[other].get("status") not in rasci.ENDED
        ]
        knob = named.get(mode_of(entry, rules or [], priorities.strictness(named))[0])
        free = OVERRIDE in entry or bool(knob) and knob["admit"] == priorities.PAST_BAND
        if entry["status"] == "waiting" and ahead and not free:
            lift = shlex.join(["rasci.py", "set", task, "--drop-after", ahead[0]])
            waits[entry["id"]] = f"{AFTER}{ahead[0]}, an after task of {task} not yet done or stopped; {lift} lifts it"
    return waits
