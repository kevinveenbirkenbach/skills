from __future__ import annotations

from collections import Counter

from kvbq_common import HOUR, Outside
from kvbq_reasons import (
    alone_reason,
    behind,
    blocking,
    disk_reason,
    drained,
    fitted,
    floor_reason,
    forced,
    held_for,
    host_reason,
    last_slot,
    loaded_exclusive,
    overridden,
    plus,
    silent,
    slot_reason,
    takes,
    unstartable,
)
from kvbq_signatures import claims


def priority(entry: dict, ranks: dict[str, int], agents: dict[str, int], now: float) -> tuple[tuple, list[str]]:
    """Returns:
        The sort key of entry in ordered() (hotfix first, register rank less
        the whole hours waited, agent order, arrival) and the trace steps
        that name it.
    """
    hours = int((now - entry["enqueued"]) // HOUR)
    rank = ranks[entry["task"]] if entry["task"] in ranks else len(ranks)
    agent = agents[entry["name"]] if entry["name"] in agents else len(agents)
    steps = [
        *(["hotfix first"] if entry["hotfix"] else []),
        (f"rank {rank}" if entry["task"] in ranks else "unranked") + (f", {hours} h waited: {rank - hours}" if hours else ""),
        *([f"agent order {agent}"] if entry["name"] in agents else []),
        f"arrival {entry['seq']}",
    ]
    return (not entry["hotfix"], rank - hours, agent, entry["seq"]), steps


def ordered(waiting: list[dict], ranks: dict[str, int], agents: dict[str, int], now: float) -> list[dict]:
    return sorted(waiting, key=lambda entry: priority(entry, ranks, agents, now)[0])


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


def band_reason(used: dict[str, float], share: dict[str, float], band: dict[str, dict[str, float]]) -> str | None:
    """Args:
        used: the load per resource in percent: measured, still to come and
            granted earlier in the pass.
        share: the job's footprint in percentage points.
        band: {low, high} per resource (band()), with target per resource
            when the AIMD target binds (aimed()).

    Returns:
        None when every resource lies below low and stays at or below
        ceiling() with share added, else why not: `load <n> % <RESOURCE> >=
        <low> % band`, else `would reach <n> % <RESOURCE> > <high> %`, or
        `> target <t> %` while the target binds.
    """
    hot = [resource for resource in used if used[resource] >= band["low"][resource]]
    if hot:
        return ", ".join(f"load {used[r]:.0f} % {r.upper()} >= {band['low'][r]:g} % band" for r in hot)
    limit = ceiling(band)
    over = [resource for resource in used if used[resource] + share[resource] > limit[resource]]
    if not over:
        return None
    named = {r: f"target {limit[r]:.1f}" if "target" in band else f"{limit[r]:g}" for r in over}
    return ", ".join(f"would reach {used[r] + share[r]:.0f} % {r.upper()} > {named[r]} %" for r in over)


def ceiling(band: dict[str, dict[str, float]]) -> dict[str, float]:
    return band.get("target", band["high"])


def settle_reason(settle: tuple[float, float | None] | None, now: float) -> str | None:
    """Args:
        settle: (the settle window in seconds, load_limits.sample_seconds;
            epoch seconds of the last grant or None), None for no window.
        now: epoch seconds.

    Returns:
        `settles: the last grant was <n> s ago, one grant per <w> s` while
        the window since the last grant is open, else None.
    """
    if settle is None or settle[1] is None:
        return None
    window, last = settle
    waited = now - last
    return f"settles: the last grant was {waited:.0f} s ago, one grant per {window:g} s" if 0 <= waited < window else None


def evaluate(entries: list[dict], free_gb: float, floor: float, stage: str, memory: str, silenced: bool,
             slot_limits: dict[str, int], footprints: dict[str, dict[str, float]], band: dict[str, dict[str, float]],
             load: dict[str, float], ranks: dict[str, int], agents: dict[str, int], loaded: dict[str, str],
             exclusive: set[str], light: set[str], drain: str | None,
             now: float, *, trace: dict[str, list[str]] | None = None,
             settle: tuple[float, float | None] | None = None) -> tuple[dict[str, str | None], str | None, list[dict]]:
    """Decide every waiting entry in grant order, without disk or processes.

    Args:
      entries: the queue's entries, active and waiting.
      free_gb: free disk in GB.
      floor: GB every grant must leave free (thresholds_gb.stop).
      stage: the watch disk stage: ok, warn, stop or critical.
      memory: the watch memory stage: ok, warn or stop.
      silenced: whether a radio-silence mayday holds.
      slot_limits: {kind: max concurrent jobs}, the operator's hard caps of
        the config (slot_limits); a kind missing there has no count cap.
      footprints: {entry id: {ram, cpu}}, the learned share of every entry
        (footprint(), an active one's as granted), in percentage points.
      band: {low, high} per resource (band()), with the AIMD target per
        resource when one binds (aimed()): while a queue job runs or was
        granted in the pass, a job starts only while the load lies below
        low on every resource and with its footprint added stays at or
        below the target, else high (ceiling(), band_reason()); a job alone
        always fits.
      load: {ram, cpu}: the host load in percent the band starts from:
        measured plus what young jobs and admits still add (live_load());
        each grant of the pass, overridden ones first, adds its footprint.
      ranks: {task: index in the register's ranking}; a task missing there
        ranks after all of them.
      agents: {agent name: index in the operator's agent order}; it breaks
        ties of equal rank only, an entry whose holder is missing there after
        all of them.
      loaded: {entry id: why live CPU or RAM holds it back (load_reason())}
        for the waiting entries the host load keeps out.
      exclusive: kinds that run only beside light kinds (exclusive_kinds,
        alone_reason()); they wait in grant order, in no line of their own.
      light: kinds allowed beside an exclusive one (light_kinds).
      drain: the entry the previous pass drained for (DRAIN), else None.
      now: epoch seconds; each whole hour waited moves an entry one rank up.
      trace: when given, filled with {waiting entry id: the steps that
        decided it, in order}: its priority() steps, `drain head`,
        `passes <id>: it waits for the machine` (or `<id> can never start,
        <why>`) per entry it passes, then the
        rule that blocked it, or `takes nothing <head> lacks`, the fit and
        `backfilled past <id>` for a granted one.
      settle: (window seconds, the last grant's epoch seconds or None):
        while a queue job runs or was granted in the pass and the window
        since the last grant is open, every entry that would start waits
        with settle_reason(), so at most one grant lands per window; None
        checks no window.

    Returns:
      ({entry id: None when granted, else the blocking reason, a Disk when
      the disk stage or the floor alone blocks it} in grant order, the entry
      the next pass drains for (drained()), the polling waiting entries in
      grant order). A granted entry counts against the disk, band and
      slots of the entries after it, whoever holds it. A blocked entry
      reserves nothing, so a later entry that fits starts past it
      (backfill), except the head: drain, or before it a blocked hotfix
      that is the first blocked entry not unstartable() or an exclusive entry that only
      running jobs of other kinds keep out (alone_reason()). Behind the
      head every later entry, light ones too, starts only when it takes
      nothing the head still lacks: the load plus the head's footprint
      plus its own stays at or below the band's high, the disk after both
      needs above floor, the last capped slot of its kind included
      (takes(); beside a head that is
      exclusive or waits for an exclusive job only light jobs count, the
      load less the footprints of the other running jobs); one that takes
      what the head lacks waits `reserved for <head>`, or `drained for
      <head>` when the head cannot fit even with nothing backfilled (live
      load holds it or its own footprint breaks the band); every
      later one but light ones waits behind a
      hotfix head, and behind any head whose kind is exclusive or that live
      load holds while queue jobs run; light ones wait too while load the
      queue causes holds a hotfix head. Behind an exclusive entry that only
      load the queue causes holds, head or not, no later entry but a light
      one starts (loaded_exclusive()): it would keep that entry out once the
      load drops. An entry never passes an active,
      granted or waiting entry enqueued before it that shares one of its
      claims (claims(): worktree, compose stack, slot): those form its
      line, which runs by enqueue time alone (in_lines()), never by rank,
      except that a hotfix waits behind no older entry but a hotfix or an
      active one, and a light entry passes a waiting one that is no hotfix
      and waits only for the machine (its slot, alone_reason() or a hold
      behind an entry of other claims), which then waits for that light run;
      a head keeps its slot, so that delays it by one light run at most. A
      granted entry holds its claims for the rest of the pass. A waiting
      entry of the session Main that could start, whose line only runs,
      waits for the machine or is the head, reserves like a head against the
      later entries of other claims: its slot, its exclusive room and its
      band room (held_for()).
      An entry that could not start with no queue job running (its disk
      need cuts into floor, its kind is capped at 0 slots, or load holds it that no
      queue job causes: an Outside reason, or no queue job active) is no
      head; one with an Outside reason holds no line either. A waiting
      entry whose holder has not polled for CLAIM_SECONDS reserves nothing
      and comes last. An entry passes a waiting entry of its line that never
      could start (unstartable()) and takes its place in that line.
      Before all of it every overridden entry the live guard, the host and
      the disk let start is granted (forced()) and counts as active; an
      overridden entry held back keeps its place, its reason the override's.
    """
    entries, overrides = forced(entries, free_gb, floor, stage, memory, silenced, loaded, now)
    active = [e for e in entries if e["status"] == "active"]
    started = [e for e in active if e["id"] in overrides]
    used = {resource: load[resource] + sum(footprints[e["id"]][resource] for e in started) for resource in load}
    available = free_gb - sum(e["need_gb"] for e in active)
    lit = [e for e in active if e["kind"] in light]
    beside = {
        resource: max(0.0, used[resource] - sum(footprints[e["id"]][resource] for e in active if e["kind"] not in light))
        for resource in load
    }
    room = free_gb - sum(e["need_gb"] for e in lit)
    counts = Counter(e["kind"] for e in active)
    lines = {claim: e["id"] for e in active for claim in claims(e)}
    polling = [e for e in entries if e["status"] == "waiting" and not silent(e, now)]
    order = in_lines(ordered(polling, ranks, agents, now))
    never = {e["id"]: unstartable(e, free_gb, floor, slot_limits) for e in order}
    could = {
        e["id"] for e in order if not never[e["id"]]
        and not (e["id"] in loaded and (not active or isinstance(loaded[e["id"]], Outside)))
    }
    drain = drain if drain in could else None
    steps = {} if trace is None else trace
    verdicts: dict[str, str | None] = {}
    blocked: list[dict] = []
    able: list[dict] = []
    reserve: tuple[dict[str, float], float, bool, str, str, str] | None = None
    machine: set[str] = set()
    holds: list[tuple[dict[str, float], float, str, str, set[str]]] = []
    running = {e["id"] for e in active}
    for entry in order:
        kind, need, share, mine = entry["kind"], entry["need_gb"], footprints[entry["id"]], claims(entry)
        taken = sum(counts.values())
        lifted = [c for c in mine if never.get(lines.get(c))]
        passed = list(dict.fromkeys(lines[c] for c in mine if c in lifted or kind in light and lines.get(c) in machine))
        kept = [c for c in mine if lines.get(c) not in passed]
        owners = {lines[c] for c in kept if c in lines}
        lined = bool(owners)
        lead = behind(entry, kept, lines, able, reserve[4] if reserve else drain, exclusive, light, loaded)
        alone, slot = alone_reason(kind, counts, exclusive, light), slot_reason(kind, slot_limits, counts)
        reason = blocking(
            lead and lead[0], disk_reason(stage, need),
            host_reason(memory, silenced) or slot or alone or (band_reason(used, share, band) or settle_reason(settle, now) if taken else None),
            None if available - need >= floor else floor_reason(need, floor), loaded.get(entry["id"]),
        )
        step = lead[1] if lead else reason
        if reason is None and reserve is not None:
            slotted = reserve[5] if kind == reserve[5] and last_slot(kind, slot_limits, counts) else None
            short = takes(need, share, *((beside, room) if reserve[2] else (used, available)), floor, ceiling(band), reserve[:2], slotted)
            reason = reserve[3] if short else None
            step = f"{reserve[3]}: takes {short}" if short else f"takes nothing {reserve[4]} lacks"
        pools = used, available, beside, room
        why = None if reason is not None else next(((h[2], s) for h in holds if not h[4] & set(mine) and (
            s := held_for(kind, need, share, h, counts, slot_limits, exclusive, light, pools, floor, ceiling(band)))), None)
        if why:
            reason, step = f"reserved for {why[0]}", f"reserved for {why[0]}: {why[1]}"
        gate = None if reason is not None or kind in light else loaded_exclusive(able, verdicts, loaded, exclusive)
        if gate:
            reason, step = f"waits behind exclusive {gate}", f"exclusive {gate} blocked ahead: load holds it, {kind} beside it would keep it out"
        for claim in () if isinstance(loaded.get(entry["id"]), Outside) else mine:
            if reason is None or claim in lifted:
                lines[claim] = entry["id"]
            else:
                lines.setdefault(claim, entry["id"])
        mark = [
            *priority(entry, ranks, agents, now)[1], *(["drain head"] if entry["id"] == drain else []),
            *(f"passes {o}: {o} can never start, {never[o]}" if never.get(o) else f"passes {o}: it waits for the machine" for o in passed),
        ]
        if reason is None:
            steps[entry["id"]] = [*mark, *fitted(step, used, share, need, available, blocked)]
            used, available = plus(used, share), available - need
            if kind in light:
                beside, room = plus(beside, share), room - need
            counts[kind] += 1
        else:
            steps[entry["id"]] = [*mark, str(step)]
            blocked.append(entry)
            able += [] if never[entry["id"]] else [entry]
            first = entry["hotfix"] and able == [entry] or kind in exclusive and reason == alone
            if reserve is None and (entry["id"] == drain or entry["id"] in could and first):
                apart = kind in exclusive or reason == alone
                crowded = entry["id"] in loaded or bool(taken) and band_reason(beside if apart else used, share, band) is not None
                held = f"waits behind hotfix {entry['id']}" if entry["hotfix"] else f"{'drained' if crowded else 'reserved'} for {entry['id']}"
                reserve = share, need, apart, held, entry["id"], kind
            if not entry["hotfix"] and not lined and (lead or reason in (alone, slot)):
                machine.add(entry["id"])
            settled = running | machine | {i for i, v in verdicts.items() if v is None} | {reserve[4] if reserve else None}
            if lined and entry["name"] == "Main" and entry["id"] in could and entry["id"] != (reserve and reserve[4]) and owners <= settled:
                holds.append((share, need, entry["id"], kind, set(mine)))
        verdicts[entry["id"]] = reason
    for entry in entries:
        if entry["status"] == "waiting" and silent(entry, now):
            verdicts[entry["id"]] = f"no poll for {now - entry['polled']:.0f} s; reserves nothing until it polls again"
            steps[entry["id"]] = [verdicts[entry["id"]]]
    return overridden(verdicts, overrides, steps), drained(order, verdicts, drain, could, now), order
