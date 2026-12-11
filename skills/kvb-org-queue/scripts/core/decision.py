from __future__ import annotations

import contextlib
import json
import shlex
from collections.abc import Callable
from dataclasses import dataclass

from kvbq_common import (
    ADMITS,
    BLOCKED,
    DEBOUNCE_SECONDS,
    DRAIN,
    FROZEN,
    GRANTED_CPU,
    GRANTED_MEM,
    OVERRIDE,
    POLL_SECONDS,
    RAMP_SECONDS,
    SILENCE,
    TARGET,
    Outside,
    aimd,
    band,
    caps,
    history,
    limit_file,
    nofollow,
    sibling,
    watch,
)
from kvbq_grant import judge, opened, priority, unpolled
from kvbq_reasons import Pass, drained, forced, overridden, silent
from kvbq_signatures import aliases_of, claims


def register_ranks() -> dict[str, int]:
    rasci = sibling("rasci")
    return {task: index for index, task in enumerate(rasci.ranked(rasci.merged(False)))}


def agent_ranks() -> dict[str, int]:
    return {name: index for index, name in enumerate(sibling("rasci").agent_order())}


def after_waits(entries: list[dict]) -> dict[str, str]:
    rasci = sibling("rasci")
    register = rasci.load()
    waits = {}
    for entry in entries:
        task = entry["task"]
        ahead = [
            other for other in register.get(task, {}).get("after", [])
            if other in register and register[other].get("status") not in rasci.ENDED
        ]
        if entry["status"] == "waiting" and ahead and OVERRIDE not in entry:
            lift = shlex.join(["rasci.py", "set", task, "--drop-after", ahead[0]])
            waits[entry["id"]] = f"waits for {ahead[0]}, an after task of {task} not yet done or stopped; {lift} lifts it"
    return waits


def stage(cfg: dict, free_gb: float, now: float) -> str:
    state = watch.read_json(watch.STATE)
    return state["stage"] if "stage" in state else watch.stage_for(free_gb, [], cfg, now)


def silenced(now: float) -> bool:
    state = watch.read_json(SILENCE)
    return "until" in state and state["until"] > now


def footprint(entry: dict, signatures: dict[tuple[str, str], dict], kinds: dict[str, dict]) -> dict[str, float] | None:
    """Returns:
        The footprint an active entry was granted on (its footprint field,
        so what history learns later never moves a running job's
        reservation); history.ceiling of an active entry an older queue
        granted without one, so it never books less than that queue did;
        else history.footprint of its aliases.
    """
    if entry["status"] == "active":
        if FROZEN in entry:
            return entry[FROZEN]
        return history.ceiling(entry["kind"], aliases_of(entry), signatures, kinds)
    return history.footprint(entry["kind"], aliases_of(entry), signatures, kinds)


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


def evaluate(entries: list[dict], view: Pass, *,
             trace: dict[str, list[str]] | None = None) -> tuple[dict[str, str | None], str | None, list[dict]]:
    """Decide every waiting entry in grant order, without disk or processes.

    Args:
      entries: the queue's entries, active and waiting.
      view: the pass (Pass).
      trace: when given, filled with {waiting entry id: the steps that
        decided it, in order}: its priority() steps, `drain head`,
        `passes <id>: it waits for the machine` (or `<id> can never start,
        <why>`) per entry it passes, then the
        rule that blocked it, or `takes nothing <head> lacks`, the fit and
        `backfilled past <id>` for a granted one.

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
    entries, overrides = forced(entries, view)
    polling = [e for e in entries if e["status"] == "waiting" and not silent(e, view.now)]
    order = in_lines(ordered(polling, view.ranks, view.agents, view.now))
    ledger = opened(entries, overrides, order, view, {} if trace is None else trace)
    for entry in order:
        judge(ledger, entry)
    unpolled(ledger, entries)
    return (overridden(ledger.verdicts, overrides, ledger.steps),
            drained(order, ledger.verdicts, ledger.drain, ledger.could, view.now), order)


@dataclass(frozen=True)
class Live:
    """Args:
        cpu: CPU busy now, in percent.
        mem: RAM used now, in percent.
        admitted: admitted_ram() of the pass.
        now: epoch seconds.
    """

    cpu: float
    mem: float
    admitted: float
    now: float


@dataclass(frozen=True)
class Poll:
    """Args:
        free_gb: free disk in GB.
        now: epoch seconds.
        signatures: the signature map of history.learn().
        kinds: the kind map of history.learn().
        loaded: held_back() of the pass.
        load: live_load() of the pass; None books the active jobs'
            footprints instead, for a caller that samples no load (list).
        drain: the entry the previous pass drained for.
        target: {ram, cpu}, the AIMD target the band's footprints must stay
            within (aimed(), stored_target()); None admits up to the band's
            high.
        memory: the watch memory sample of the pass; None samples it.
        granted: epoch seconds of the last grant (GRANTED), None for none.
    """

    free_gb: float
    now: float
    signatures: dict[str, dict]
    kinds: dict[str, dict]
    loaded: dict[str, str]
    load: dict[str, float] | None
    drain: str | None
    target: dict[str, float] | None
    memory: dict[str, float | None] | None
    granted: float | None


def held_back(cfg: dict, entries: list[dict], signatures: dict[str, dict], kinds: dict[str, dict], live: Live) -> dict[str, str]:
    """Returns:
        {waiting entry id: load_reason()} for the waiting entries the host
        load keeps out, an Outside reason when the load would keep the entry
        out alone with every queue job gone: CPU less the active jobs' CPU
        shares, RAM less the ramped ones' RAM shares.
    """
    busy, ramped = queue_shares([e for e in entries if e["status"] == "active"], signatures, kinds, live.now)
    loaded = {}
    for entry in entries:
        if entry["status"] == "waiting":
            pending = pending_ram(entries, entry["id"], signatures, kinds, live)
            if (reason := load_reason(cfg["load_limits"], live.cpu, live.mem, pending)) is not None:
                alone = load_reason(cfg["load_limits"], live.cpu - busy, live.mem - ramped, ram_share(entry, signatures, kinds))
                loaded[entry["id"]] = reason if alone is None else Outside(reason)
    return loaded


def queue_shares(active: list[dict], signatures: dict[str, dict], kinds: dict[str, dict], now: float) -> tuple[float, float]:
    """Returns:
        (the CPU shares of the active jobs, the RAM shares of the ones
        granted RAMP_SECONDS or more before now).
    """
    ramped = sum(ram_share(e, signatures, kinds) for e in active if now - e.get("granted", now) >= RAMP_SECONDS)
    busy = sum((footprint(e, signatures, kinds) or {"cpu": 0})["cpu"] for e in active)
    return busy, ramped


def footprints_of(cfg: dict, entries: list[dict], poll: Poll) -> dict[str, dict[str, float]]:
    budget = cfg["budget_percent"]
    footprints = {}
    for entry in entries:
        share = footprint(entry, poll.signatures, poll.kinds)
        footprints[entry["id"]] = dict(budget) if share is None else share
    return footprints


def booked(entries: list[dict], footprints: dict[str, dict[str, float]]) -> dict[str, float]:
    return {r: sum(footprints[e["id"]][r] for e in entries if e["status"] == "active") for r in history.RESOURCES}


def pass_of(cfg: dict, poll: Poll, footprints: dict[str, dict[str, float]], load: dict[str, float]) -> Pass:
    now, free_gb = poll.now, poll.free_gb
    return Pass(
        free_gb=free_gb, floor=cfg["thresholds_gb"]["stop"], stage=stage(cfg, free_gb, now),
        memory=watch.memory_stage(watch.memory() if poll.memory is None else poll.memory, cfg), silenced=silenced(now),
        slot_limits=caps(cfg), footprints=footprints, band=band(cfg) | ({} if poll.target is None else {"target": poll.target}),
        load=load, ranks=register_ranks(), agents=agent_ranks(), loaded=poll.loaded,
        exclusive=set(cfg.get("exclusive_kinds", [])), light=set(cfg.get("light_kinds", [])), drain=poll.drain, now=now,
        settle=(cfg["load_limits"]["sample_seconds"], poll.granted),
    )


def decide(cfg: dict, entries: list[dict], poll: Poll, *,
           trace: dict[str, list[str]] | None = None) -> tuple[dict[str, str | None], str | None, list[dict]]:
    """Args:
        cfg: the config; slot_limits caps kinds, budget_percent is the
            footprint of a job whose kind is not learned yet, band() the band,
            load_limits.sample_seconds the settle window after a grant.
        entries: the queue's entries.
        poll: what the pass measured and the store holds (Poll).
        trace: filled as evaluate() fills it.

    Returns:
        evaluate() over the entries no `after` task holds, those led by
        their wait.
    """
    footprints = footprints_of(cfg, entries, poll)
    load = booked(entries, footprints) if poll.load is None else poll.load
    waits = after_waits(entries)
    steps = {} if trace is None else trace
    verdicts, drain, order = evaluate([e for e in entries if e["id"] not in waits], pass_of(cfg, poll, footprints, load), trace=steps)
    steps.update({entry_id: [reason] for entry_id, reason in waits.items()})
    return verdicts | waits, drain, order


def psi_calm(cfg: dict) -> float:
    held = cfg.get(limit_file.KEY)
    return aimd.PSI_CALM if held is None else held["psi"]["lower"]


def aimed(cfg: dict, load: dict[str, float], pressure: dict[str, float | None], now: float) -> dict[str, float]:
    """Args:
        cfg: the config under the limits file in force.
        load: {ram, cpu} measured this poll, in percent.
        pressure: the watch memory sample of this poll.
        now: epoch seconds.

    Returns:
        {ram, cpu}: the AIMD target after this poll's step (aimd.stepped()
        over the band(), at most one step per POLL_SECONDS however many
        holds poll), the state written back to TARGET; called under the
        store lock, so polls never interleave.
    """
    state = aimd.stepped(watch.read_json(TARGET), band(cfg), load, pressure, psi_calm(cfg), now, POLL_SECONDS)
    with contextlib.suppress(OSError):
        nofollow.replace(watch.ROOT, TARGET, json.dumps(state), 0o600)
    return aimd.target(state, band(cfg))


def stored_target(cfg: dict) -> dict[str, float]:
    return aimd.target(watch.read_json(TARGET), band(cfg))


def latched(data: dict, drain: str | None, now: float) -> str | None:
    """Returns:
        drain when the store data drains for it already, or once a new drain
        was proposed at every poll for DEBOUNCE_SECONDS (BLOCKED keeps since
        when), else None; a pass proposing none clears BLOCKED.
    """
    if drain is None or drain == data.get(DRAIN):
        data.pop(BLOCKED, None)
        return drain
    data.setdefault(BLOCKED, now)
    return drain if now - data[BLOCKED] >= DEBOUNCE_SECONDS else None


def labelled(verdicts: dict[str, str | None], fired: list[str]) -> dict[str, str | None]:
    """Returns:
        verdicts with `backfilled` for a granted entry after a blocked one,
        and `escalated <step>: ` before the first entry's reason for the last
        step fired in the stall.
    """
    shown: dict[str, str | None] = {}
    for entry_id, reason in verdicts.items():
        if reason is None:
            shown[entry_id] = "backfilled" if any(shown.values()) else None
        else:
            shown[entry_id] = f"escalated {fired[-1]}: {reason}" if fired and not shown else reason
    return shown


def load_reason(limits: dict, cpu: float, mem: float, ram_share: float) -> str | None:
    """Args:
        limits: load_limits of the config.
        cpu: CPU busy now, in percent.
        mem: RAM used now, in percent; stacks and jobs outside the queue
            included.
        ram_share: what the job and the active ones may still take, in
            percentage points (pending_ram()).

    Returns:
        None when CPU stays below cpu_percent and RAM used plus the share
        below mem_percent, else why not.
    """
    if cpu >= limits["cpu_percent"]:
        return f"CPU {cpu:.0f} % busy reaches the limit {limits['cpu_percent']} %"
    if mem + ram_share >= limits["mem_percent"]:
        return f"RAM {mem:.0f} % used + {ram_share:.0f} % still to come reach the limit {limits['mem_percent']} %"
    return None


def ram_share(entry: dict, signatures: dict[str, dict], kinds: dict[str, dict]) -> float:
    share = footprint(entry, signatures, kinds)
    return history.seed_ram(kinds) if share is None else share["ram"]


def ramping_ram(entries: list[dict], now: float, signatures: dict[str, dict], kinds: dict[str, dict],
                mem: float) -> float:
    """Returns:
        What the active jobs granted less than RAMP_SECONDS ago (or without a
        grant time) may still add: the shares of those whose grant recorded
        the RAM used (GRANTED_MEM) minus what RAM used gained since the
        earliest of these grants, between 0 and those shares (a RAM used
        that fell since counts as no gain), plus the whole share of the
        others. An older job counts as ramped, its RAM inside the RAM used;
        one that peaks later is bounded by the memory stage only.
    """
    return ramping(entries, now, mem, GRANTED_MEM, lambda e: ram_share(e, signatures, kinds))


def ramping_cpu(entries: list[dict], now: float, signatures: dict[str, dict], kinds: dict[str, dict],
                cpu: float) -> float:
    """Returns:
        ramping_ram() for CPU busy cpu: the young jobs' CPU shares (0 for a
        kind not learned yet) less what CPU busy gained since the earliest
        grant that recorded it (GRANTED_CPU).
    """
    return ramping(entries, now, cpu, GRANTED_CPU, lambda e: (footprint(e, signatures, kinds) or {"cpu": 0.0})["cpu"])


def ramping(entries: list[dict], now: float, measured: float, mark: str, share: Callable[[dict], float]) -> float:
    young = [e for e in entries if e["status"] == "active" and now - e.get("granted", now) < RAMP_SECONDS]
    dated = [e for e in young if mark in e]
    gained = max(0.0, measured - min((e[mark] for e in dated), default=measured))
    ramp = max(0.0, sum(share(e) for e in dated) - gained)
    return ramp + sum(share(e) for e in young if mark not in e)


def live_load(entries: list[dict], signatures: dict[str, dict], kinds: dict[str, dict], live: Live) -> dict[str, float]:
    """Returns:
        {ram, cpu}, the load the band starts from: RAM used live.mem plus
        live.admitted (admitted_ram()) and ramping_ram(), CPU busy live.cpu
        plus ramping_cpu().
    """
    return {
        "ram": live.mem + live.admitted + ramping_ram(entries, live.now, signatures, kinds, live.mem),
        "cpu": live.cpu + ramping_cpu(entries, live.now, signatures, kinds, live.cpu),
    }


def pending_ram(entries: list[dict], entry_id: str, signatures: dict[str, dict], kinds: dict[str, dict], live: Live) -> float:
    """Returns:
        The RAM share of entry_id plus live.admitted (admitted_ram()) plus
        ramping_ram() at RAM used live.mem.
    """
    mine = [e for e in entries if e["id"] == entry_id]
    return ram_share(mine[0], signatures, kinds) + live.admitted + ramping_ram(entries, live.now, signatures, kinds, live.mem)


def admitted_ram(data: dict, now: float) -> float:
    return sum(record["ram"] for record in data.get(ADMITS, []) if record["expires"] > now)
