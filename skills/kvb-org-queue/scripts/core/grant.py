from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from kvbq_backfill import backfills, banded, lonely_reason, resting
from kvbq_common import (
    BARRIER,
    DRAINED,
    HELD_BY_BARRIER,
    IN_LINE,
    JUMP,
    MOVED,
    OVERRIDE,
    Outside,
    failsafe,
    history,
    priorities,
)
from kvbq_heat import thermal_reason
from kvbq_order import priority
from kvbq_reasons import (
    Pass,
    alone_reason,
    band_reason,
    blocking,
    disk_reason,
    drain_ahead,
    fitted,
    floor_reason,
    holders,
    host_reason,
    hotfix_ahead,
    last_slot,
    loaded_exclusive,
    plus,
    settle_reason,
    silent,
    slot_reason,
    takes,
    unstartable,
)
from kvbq_signatures import claims

Reserve = tuple[dict[str, float], float, bool, str, str, str]
Hold = tuple[dict[str, float], float, str, str, set[str]]
Pool = tuple[dict[str, float], float]


@dataclass
class Ledger:
    """Args:
        view: the evaluate() pass.
        used: {ram, cpu}: the load with every grant of the pass added.
        available: free GB less the need of the active and granted entries.
        beside: used less the footprints of the active entries that are not
            light, plus the light grants of the pass.
        room: free GB less the need of the light active and granted entries.
        counts: the active and granted entries per kind.
        lines: {claim: the entry holding it}.
        running: the ids of the active entries.
        never: {waiting entry id: unstartable() of it}.
        could: the waiting entries that could start with no queue job
            running.
        drain: the entry the pass drains for, else None.
        steps: the trace, {entry id: the steps that decided it}.
        verdicts: {entry id: None when granted, else why not}, in grant
            order.
        blocked: the blocked entries, in grant order.
        able: the blocked entries not unstartable().
        reserve: (footprint, need, apart, reason, id, kind) of the head, else
            None.
        machine: the entries that wait for the machine only.
        holds: (footprint, need, id, kind, claims) per waiting entry of Main
            that reserves like a head (held_for()).
        modes: profiled() of the entries: (their true modes, their
            profile knobs, the modes ordered() sorts by).
        active: the active entries, forced() ones included.
        halted: {waiting entry id: the pause reason view.paused gives it}.
        subs: the active and granted entries per subkind.
        lonely: lonely_reason() of the running or granted job whose
            profile wants others alone, else None.
        in_line: the blocked entries resting() in line.
        bar: the waiting BARRIER entry the pass reached, else None.
        by_id: {entry id: entry} of the order.
    """

    view: Pass
    used: dict[str, float]
    available: float
    beside: dict[str, float]
    room: float
    counts: Counter
    lines: dict[str, str]
    running: set[str]
    never: dict[str, str | None]
    could: set[str]
    drain: str | None
    steps: dict[str, list[str]]
    verdicts: dict[str, str | None]
    blocked: list[dict]
    able: list[dict]
    reserve: Reserve | None
    machine: set[str]
    holds: list[Hold]
    modes: tuple[dict, dict, dict]
    active: list[dict]
    halted: dict[str, str]
    subs: Counter
    lonely: str | None
    in_line: set[str]
    bar: str | None
    by_id: dict[str, dict]


@dataclass(frozen=True)
class Turn:
    """Args:
        entry: the waiting entry the pass reaches.
        mine: its claims.
        share: its footprint.
        taken: the jobs active or granted before it.
        lifted: its claims whose line holder can never start.
        passed: the entries of its lines it passes.
        owners: the entries holding a line it keeps.
        lead: behind() of it.
        alone: alone_reason() of it.
        slot: slot_reason() of its kind, else of its subkind.
        reserving: whether its profile reserves (admit not priorities.QUEUE).
    """

    entry: dict
    mine: list[str]
    share: dict[str, float]
    taken: int
    lifted: list[str]
    passed: list[str]
    owners: set[str]
    lead: tuple[str, str] | None
    alone: str | None
    slot: str | None
    reserving: bool


def opened(entries: list[dict], overrides: dict[str, str | None], order: list[dict], view: Pass,
           steps: dict[str, list[str]], modes: tuple[dict, dict, dict], halted: dict[str, str]) -> Ledger:
    """Args:
        entries: the queue's entries, forced() ones active.
        overrides: forced() of the pass.
        order: the polling waiting entries in grant order.
        view: the pass.
        steps: the trace to fill.
        modes: profiled() of the entries.
        halted: {waiting entry id: its pause reason}.

    Returns:
        The Ledger before the first waiting entry.
    """
    active = [e for e in entries if e["status"] == "active"]
    used, beside = loads(active, overrides, view)
    lit = [e for e in active if e["kind"] in view.light]
    never, could = startable(active, order, view, halted)
    true_modes, knob, _ = modes
    lonely = next((lonely_reason(e["id"], true_modes[e["id"]]) for e in active if alone_wanted(knob, e["id"])), None)
    return Ledger(
        view=view, used=used, available=view.free_gb - sum(e["need_gb"] for e in active), beside=beside,
        room=view.free_gb - sum(e["need_gb"] for e in lit), counts=Counter(e["kind"] for e in active),
        lines=holders(active), running={e["id"] for e in active}, never=never, could=could,
        drain=view.drain if view.drain in could else None, steps=steps, verdicts={}, blocked=[], able=[],
        reserve=None, machine=set(), holds=[], modes=modes, active=active, halted=halted,
        subs=Counter(e.get(history.SUBKIND) for e in active), lonely=lonely, in_line=set(), bar=None, by_id={},
    )


def alone_wanted(knob: dict[str, dict | None], entry_id: str) -> bool:
    return bool(knob.get(entry_id)) and knob[entry_id]["others"] == priorities.ALONE


def loads(active: list[dict], overrides: dict[str, str | None], view: Pass) -> tuple[dict[str, float], dict[str, float]]:
    """Returns:
        (used: view.load plus the footprints of the overridden active
        entries, beside: used less the footprints of the active entries that
        are not light, at least 0).
    """
    started = [e for e in active if e["id"] in overrides]
    heavy = [e for e in active if e["kind"] not in view.light]
    used = {resource: view.load[resource] + sum(view.footprints[e["id"]][resource] for e in started) for resource in view.load}
    beside = {resource: max(0.0, used[resource] - sum(view.footprints[e["id"]][resource] for e in heavy)) for resource in view.load}
    return used, beside


def startable(active: list[dict], order: list[dict], view: Pass,
              halted: dict[str, str]) -> tuple[dict[str, str | None], set[str]]:
    """Returns:
        ({entry id of order: unstartable() of it}, the entries of order that
        could start with no queue job running: startable, not marked
        failsafe.UNGRANTED nor halted, and no load holds them that no queue
        job causes).
    """
    never = {e["id"]: unstartable(e, view.free_gb, view.floor, view.slot_limits) for e in order}
    could = {
        e["id"] for e in order if not never[e["id"]] and failsafe.UNGRANTED not in e and e["id"] not in halted
        and not (e["id"] in view.loaded and (not active or isinstance(view.loaded[e["id"]], Outside)))
    }
    return never, could


def judge(ledger: Ledger, entry: dict) -> None:
    if held_out(ledger, entry):
        return
    turn = turned(ledger, entry)
    reason, step = beside_head(ledger, turn, *kept_out(ledger, turn, *first_reason(ledger, turn)))
    reason, step = beside_holds(ledger, turn, reason, step)
    reason, step = beside_exclusive(ledger, turn, reason, step)
    claim(ledger, turn, reason)
    mark = trail(ledger, turn)
    if reason is None:
        grant(ledger, turn, mark, step)
    else:
        withhold(ledger, turn, (mark, step), reason)
    ledger.verdicts[entry["id"]] = reason
    if BARRIER in entry:
        ledger.bar = entry["id"]


def held_out(ledger: Ledger, entry: dict) -> bool:
    """Returns:
        Whether entry waits before any check: behind the barrier the pass
        reached (`held by barrier <id>`, blocked, light ones too), or paused
        with its halted reason (reserving, draining and blocking nothing).
    """
    entry_id, ranks = entry["id"], ledger.view.ranks
    ranked = priority(entry, ranks, ledger.view.agents, ledger.modes[2][entry_id])[1]
    if ledger.bar is not None:
        ledger.verdicts[entry_id] = f"{HELD_BY_BARRIER}{ledger.bar}"
        ledger.steps[entry_id] = [*ranked, f"barrier {ledger.bar} waits ahead: nothing behind it starts first"]
        ledger.blocked.append(entry)
        return True
    if entry_id in ledger.halted:
        ledger.verdicts[entry_id] = ledger.halted[entry_id]
        ledger.steps[entry_id] = [*ranked, ledger.halted[entry_id]]
        return True
    return False


def turned(ledger: Ledger, entry: dict) -> Turn:
    mine = claims(entry)
    lines = ledger.lines
    lifted, passed = lifts(ledger, entry, mine)
    kept = [c for c in mine if lines.get(c) not in passed]
    view, knob = ledger.view, ledger.modes[1].get(entry["id"])
    return Turn(
        entry=entry, mine=mine, share=view.footprints[entry["id"]], taken=sum(ledger.counts.values()),
        lifted=lifted, passed=passed, owners={lines[c] for c in kept if c in lines}, lead=behind(ledger, entry, kept),
        alone=alone_reason(entry["kind"], ledger.counts, view.exclusive, view.light),
        slot=slot_reason(entry["kind"], view.slot_limits, ledger.counts) or slot_reason(entry.get(history.SUBKIND), view.slot_limits, ledger.subs),
        reserving=bool(knob) and knob["admit"] != priorities.QUEUE,
    )


def lifts(ledger: Ledger, entry: dict, mine: list[str]) -> tuple[list[str], list[str]]:
    """Returns:
        (the claims of mine whose line holder can never start, the line
        holders entry passes: those, and for a light entry the ones that
        wait for the machine only).
    """
    lines = ledger.lines
    lifted = [c for c in mine if ledger.never.get(lines.get(c))]
    light = entry["kind"] in ledger.view.light
    passed = list(dict.fromkeys(lines[c] for c in mine if c in lifted or light and lines.get(c) in ledger.machine))
    return lifted, passed


def behind(ledger: Ledger, entry: dict, kept: list[str]) -> tuple[str, str] | None:
    """Returns:
        (why an entry before it holds entry back, its trace step), else None:
        hotfix_ahead(); an entry enqueued before it shares one of the claims
        kept (lines maps a claim to the first entry holding it); or
        drain_ahead() for the head's reserve, else the pass's drain unless
        it rests in line (resting()).
    """
    lines = ledger.lines
    ahead = [(c, lines[c]) for c in kept if c in lines]
    line = (f"{IN_LINE}{ahead[0][1]}", f"line {ahead[0][0]} behind {ahead[0][1]}") if ahead else None
    drain = ledger.reserve[4] if ledger.reserve else None if ledger.drain in ledger.in_line else ledger.drain
    return hotfix_ahead(entry, ledger.able, ledger.view) or line or drain_ahead(entry, ledger.able, drain, ledger.view)


def first_reason(ledger: Ledger, turn: Turn) -> tuple[str | None, str | None]:
    """Returns:
        (blocking() of the turn's line, disk, host, slot, exclusive room,
        band, heat, settle window, floor and live load or its
        failsafe.UNGRANTED mark, the trace step: the lead's when one leads,
        else that reason).
    """
    view, entry, lead = ledger.view, turn.entry, turn.lead
    need = entry["need_gb"]
    reason = blocking(
        lead and lead[0], disk_reason(view.stage, need),
        host_reason(view.memory, view.silenced) or turn.slot or turn.alone or (crowd_reason(ledger, turn) if turn.taken else None),
        None if ledger.available - need >= view.floor else floor_reason(need, view.floor),
        view.loaded.get(entry["id"]) or entry.get(failsafe.UNGRANTED),
    )
    return reason, lead[1] if lead else reason


def crowd_reason(ledger: Ledger, turn: Turn) -> str | None:
    """Returns:
        band_reason() of the load (banded() for the drain head), else
        thermal_reason() for an entry of no light kind and no OVERRIDE, else
        settle_reason().
    """
    view, entry = ledger.view, turn.entry
    used = banded(ledger.used, entry["id"] == ledger.drain, ledger.counts, view.light)
    heated = None if entry["kind"] in view.light or OVERRIDE in entry else thermal_reason(view.hot)
    return band_reason(used, turn.share, view.band) or heated or settle_reason(view.settle, view.now)


def kept_out(ledger: Ledger, turn: Turn, reason: str | None, step: str | None) -> tuple[str | None, str | None]:
    """Returns:
        (reason, step) unless an entry of no light kind would start: then
        the lonely reason for one without a profile while a job whose
        profile wants others alone runs, else under strict rank
        (view.backfill False) `strict rank: waits behind <id>` past a
        blocked entry that could start.
    """
    entry, view = turn.entry, ledger.view
    if reason is not None or entry["kind"] in view.light:
        return reason, step
    lonely = None if ledger.modes[1].get(entry["id"]) else ledger.lonely
    why = lonely or (None if view.backfill or not ledger.able else f"strict rank: waits behind {ledger.able[0]['id']}")
    return (why, why) if why else (reason, step)


def short_of(ledger: Ledger, turn: Turn, held: Pool, kind: str, apart: bool) -> str | None:
    """Returns:
        takes() of the turn's entry beside held (footprint, need) of a job of
        kind, its last capped slot of kind included; apart counts the light
        jobs' beside and room instead of used and available.
    """
    own = turn.entry["kind"]
    slotted = kind if own == kind and last_slot(own, ledger.view.slot_limits, ledger.counts) else None
    pool = (ledger.beside, ledger.room) if apart else (ledger.used, ledger.available)
    return takes((turn.entry["need_gb"], turn.share), pool, held, slotted, ledger.view)


def beside_head(ledger: Ledger, turn: Turn, reason: str | None, step: str | None) -> tuple[str | None, str | None]:
    """Returns:
        (reason, step) once something holds the entry or no head reserves;
        else the head's reserve reason when the entry takes what the head
        lacks (short_of()), unless it takes only band room of a drained
        head and backfills() lets it pass (`backfills past <head>`).
    """
    reserve = ledger.reserve
    if reason is not None or reserve is None:
        return reason, step
    short = short_of(ledger, turn, reserve[:2], reserve[5], reserve[2])
    band_short = bool(short) and reserve[3].startswith(DRAINED) and set(short.split(" and ")) <= {r.upper() for r in history.RESOURCES}
    view = ledger.view
    passing = backfills(turn.entry, ledger.by_id[reserve[4]], ledger.active, view.now, view.drain_after) if band_short else None
    held = reserve[3] if short and not passing else None
    if held:
        return held, f"{reserve[3]}: takes {short}"
    return None, f"backfills past {reserve[4]}: {passing}" if passing else f"takes nothing {reserve[4]} lacks"


def held_for(ledger: Ledger, turn: Turn, hold: Hold) -> str | None:
    """Returns:
        Why the turn's entry takes what hold (footprint, disk need, id, kind,
        claims), a job whose line only runs or waits for the machine, lacks:
        `<kind> is exclusive` when one of the two is exclusive and the other
        not light, else `takes` what short_of() finds (the light jobs' pools
        when hold's kind is exclusive); None when it takes nothing.
    """
    kind, held, view = turn.entry["kind"], hold[3], ledger.view
    if held in view.exclusive and kind not in view.light or kind in view.exclusive and held not in view.light:
        return f"{held if held in view.exclusive else kind} is exclusive"
    short = short_of(ledger, turn, hold[:2], held, held in view.exclusive)
    return f"takes {short}" if short else None


def beside_holds(ledger: Ledger, turn: Turn, reason: str | None, step: str | None) -> tuple[str | None, str | None]:
    if reason is not None:
        return reason, step
    mine = set(turn.mine)
    why = next(((h[2], s) for h in ledger.holds if not h[4] & mine and (s := held_for(ledger, turn, h))), None)
    return (f"reserved for {why[0]}", f"reserved for {why[0]}: {why[1]}") if why else (reason, step)


def beside_exclusive(ledger: Ledger, turn: Turn, reason: str | None, step: str | None) -> tuple[str | None, str | None]:
    kind, view = turn.entry["kind"], ledger.view
    if reason is not None or kind in view.light:
        return reason, step
    gate = loaded_exclusive(ledger.able, ledger.verdicts, view.loaded, view.exclusive)
    if gate:
        return f"waits behind exclusive {gate}", f"exclusive {gate} blocked ahead: load holds it, {kind} beside it would keep it out"
    return reason, step


def claim(ledger: Ledger, turn: Turn, reason: str | None) -> None:
    entry_id = turn.entry["id"]
    if isinstance(ledger.view.loaded.get(entry_id), Outside):
        return
    for c in turn.mine:
        if reason is None or c in turn.lifted:
            ledger.lines[c] = entry_id
        else:
            ledger.lines.setdefault(c, entry_id)


def trail(ledger: Ledger, turn: Turn) -> list[str]:
    entry, never, view = turn.entry, ledger.never, ledger.view
    return [
        *priority(entry, view.ranks, view.agents, ledger.modes[2][entry["id"]])[1], f"{view.order} order",
        *([f"moved before {entry[MOVED]['before']}"] if MOVED in entry else []),
        *(["jumped to the front"] if JUMP in entry else []), *(["barrier: nothing behind it starts first"] if BARRIER in entry else []),
        *(["drain head"] if entry["id"] == ledger.drain else []),
        *(f"passes {o}: {o} can never start, {never[o]}" if never.get(o) else f"passes {o}: it waits for the machine" for o in turn.passed),
    ]


def grant(ledger: Ledger, turn: Turn, mark: list[str], step: str | None) -> None:
    entry, share = turn.entry, turn.share
    need = entry["need_gb"]
    ledger.steps[entry["id"]] = [*mark, *fitted(step, (ledger.used, ledger.available), share, need, ledger.blocked)]
    ledger.used, ledger.available = plus(ledger.used, share), ledger.available - need
    if entry["kind"] in ledger.view.light:
        ledger.beside, ledger.room = plus(ledger.beside, share), ledger.room - need
    ledger.counts[entry["kind"]] += 1
    ledger.subs[entry.get(history.SUBKIND)] += 1
    if ledger.lonely is None and alone_wanted(ledger.modes[1], entry["id"]):
        ledger.lonely = lonely_reason(entry["id"], ledger.modes[0][entry["id"]])


def withhold(ledger: Ledger, turn: Turn, traced: tuple[list[str], str | None], reason: str) -> None:
    """Args:
        ledger: the pass so far.
        turn: the blocked entry's turn.
        traced: (its priority and passing steps, the step that blocked it).
        reason: why it waits.
    """
    entry = turn.entry
    ledger.steps[entry["id"]] = [*traced[0], str(traced[1])]
    ledger.blocked.append(entry)
    rest = resting(entry, turn.lead and turn.lead[0], ledger.active, ledger.view.light)
    ledger.in_line |= {entry["id"]} if rest else set()
    ledger.able += [] if ledger.never[entry["id"]] or rest or failsafe.UNGRANTED in entry else [entry]
    if ledger.reserve is None and not rest and heads(ledger, turn, reason):
        ledger.reserve = reserve_of(ledger, turn, reason)
    if not entry["hotfix"] and not turn.owners and (turn.lead or reason in (turn.alone, turn.slot)):
        ledger.machine.add(entry["id"])
    if main_holds(ledger, turn):
        ledger.holds.append((turn.share, entry["need_gb"], entry["id"], entry["kind"], set(turn.mine)))


def heads(ledger: Ledger, turn: Turn, reason: str) -> bool:
    """Returns:
        Whether the blocked entry reserves as the head: the drain, or one
        that could start and is the first blocked hotfix, an exclusive one
        only running jobs keep out, one whose profile reserves, or the
        relay that stands in for a resting drain (view.relayed).
    """
    entry = turn.entry
    first = entry["hotfix"] and ledger.able == [entry] or entry["kind"] in ledger.view.exclusive and reason == turn.alone
    relay = entry["id"] in ledger.could and (bool(first) or turn.reserving or entry["id"] == ledger.view.relayed)
    return entry["id"] == ledger.drain or relay


def reserve_of(ledger: Ledger, turn: Turn, reason: str) -> Reserve:
    entry, view = turn.entry, ledger.view
    apart = entry["kind"] in view.exclusive or reason == turn.alone
    pool = ledger.beside if apart else ledger.used
    crowded = entry["id"] in view.loaded or bool(turn.taken) and band_reason(pool, turn.share, view.band) is not None
    drains = crowded and (not turn.reserving or entry["id"] == ledger.drain)
    held = f"waits behind hotfix {entry['id']}" if entry["hotfix"] else f"{DRAINED if drains else 'reserved for '}{entry['id']}"
    return turn.share, entry["need_gb"], apart, held, entry["id"], entry["kind"]


def main_holds(ledger: Ledger, turn: Turn) -> bool:
    entry, reserve = turn.entry, ledger.reserve
    settled = ledger.running | ledger.machine | {i for i, v in ledger.verdicts.items() if v is None} | {reserve[4] if reserve else None}
    return (bool(turn.owners) and entry["name"] == "Main" and entry["id"] in ledger.could
            and entry["id"] != (reserve and reserve[4]) and turn.owners <= settled)


def unpolled(ledger: Ledger, entries: list[dict]) -> None:
    now = ledger.view.now
    for entry in entries:
        if entry["status"] == "waiting" and silent(entry, now):
            ledger.verdicts[entry["id"]] = f"no poll for {now - entry['polled']:.0f} s; reserves nothing until it polls again"
            ledger.steps[entry["id"]] = [ledger.verdicts[entry["id"]]]
