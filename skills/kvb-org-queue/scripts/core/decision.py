from __future__ import annotations

import contextlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from kvbq_common import (
    BACKFILLED,
    BLOCKED,
    BOOKED_RAM,
    DEBOUNCE_SECONDS,
    DRAIN,
    MINUTES,
    POLL_SECONDS,
    SILENCE,
    TARGET,
    WSJF,
    aimd,
    corespan,
    history,
    hubrows,
    ladders,
    limit_file,
    memcap,
    nofollow,
    pausing,
    priorities,
    shortlane,
    strategies,
    watch,
)
from kvbq_grant import judge, opened, unpolled
from kvbq_heat import Heat
from kvbq_lane import in_lane, lane_of, lane_share, small_ids
from kvbq_load import need_of
from kvbq_order import (
    after_waits,
    agent_ranks,
    barred,
    grant_order,
    parked_waits,
    profiled,
    promoted,
    register_ranks,
    register_scores,
    remembered,
)
from kvbq_overrides import disk_need, slot_caps
from kvbq_reasons import Pass, drained, forced, overridden, silent
from kvbq_settings import (
    band,
    order_rule,
    overbook,
    overbooked,
    profile_knobs,
    rules_of,
)
from kvbq_signatures import aliases_of


def stage(cfg: dict, free_gb: float, now: float) -> str:
    state = watch.read_json(watch.STATE)
    return state["stage"] if "stage" in state else watch.stage_for(free_gb, [], cfg, now)


def silenced(now: float) -> bool:
    state = watch.read_json(SILENCE)
    return "until" in state and state["until"] > now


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
      that is the first blocked entry a running job's end can help or an exclusive entry that only
      running jobs of other kinds keep out (alone_reason()). Behind the
      head every later entry, light ones too, starts only when it takes
      nothing the head still lacks: the load plus the head's footprint
      plus its own stays at or below the band's high, for a review head at
      or below what the review RAM floor allows (reserved()), the disk after both
      needs above floor, the last capped slot of its kind included (takes();
      beside a head that is exclusive or waits for an exclusive job only
      light jobs count, the load less the footprints of the other running
      jobs); one that takes what the head lacks waits `reserved for <head>`,
      or `drained for <head>` when the head cannot fit even with nothing
      backfilled (live load holds it or its own footprint breaks the band),
      unless it takes only band room and backfills() lets it pass
      (`backfills past <head>`); every later one but light ones waits behind
      a hotfix head, and behind any head whose kind is exclusive or that live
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
      need cuts into floor, its kind is capped at 0 slots, load holds it that no
      queue job causes: an Outside reason, or no queue job active, or the
      review RAM floor holds it even with their RAM given back (floored()),
      for the drain by more than LATCH_SLACK)
      is no head and holds nobody back; one with an Outside reason holds no line either. A waiting
      entry whose holder has not polled for CLAIM_SECONDS reserves nothing
      and comes last. An entry passes a waiting entry of its line whose need, cap or
      floor no job's end changes (startable()) and takes its place in that line. An entry
      resting() in line or for a slot of its own kind, a hotfix too,
      reserves, drains and holds back nothing until that frees; while the
      drain rests, the first
      blocked entry of the order that could start and does not rest
      reserves in its place (requirement 288); one a light run passed keeps its slot as above.
      Before all of it every absolute entry the live guard, the host, the
      disk and, beside another absolute job, the band's high let start is
      granted (forced()) and counts as active; an absolute entry held back
      leads the order, its reason the override's. A running absolute job
      goes first, not alone: its footprint counts against the band like
      any active job's, and every other entry starts beside it while the
      band, its slots and the disk leave room; only exclusive_kinds run
      alone. A flexible entry ranks
      ahead of the normal ones (priority()) and, blocked, reserves like a
      head (`reserved for <id>`), so later entries backfill only the room
      it leaves.
      The order is grant_order(), the drain head promoted(), then barred():
      while an entry with a BARRIER waits, every entry after it waits with
      `held by barrier <id>`, light ones too (requirement 265).
      An entry all of this leaves waiting, whose command is measured as
      short, starts through the lane of view.lane (through()) while the
      line of its worktree, a waiting hotfix, a barrier and the limits of
      the host let it (requirement 454).
    """
    shortlane.emptied(view.lane)
    modes = profiled(entries, view.rules or [], priorities.by_name({}) if view.profiles is None else view.profiles)
    paused = view.paused
    halted = {e["id"]: why for e in entries if e["status"] == "waiting" and paused and (why := paused(e))}
    pasts = {entry_id for entry_id, k in modes[1].items() if k and k["admit"] == priorities.PAST_BAND and entry_id not in halted}
    forced_entries, overrides = forced(entries, view, pasts)
    polling = [e for e in forced_entries if e["status"] == "waiting" and not silent(e, view.now)]
    order = grant_order(polling, view.ranks, view.agents, modes[2], view.order, view.ladder)
    ledger = opened(forced_entries, overrides, order, view, {} if trace is None else trace, modes, halted)
    order = barred(promoted(order, ledger.drain, modes[2]))
    ledger.by_id = {e["id"]: e for e in order}
    for entry in order:
        judge(ledger, entry)
    unpolled(ledger, forced_entries)
    relay = next((e["id"] for e in order if e["id"] in ledger.could and ledger.verdicts[e["id"]] is not None and e["id"] not in ledger.in_line), None)
    if ledger.drain in ledger.in_line and view.relayed is None and relay is not None:
        return evaluate(entries, replace(view, relayed=relay), trace=trace)
    return overridden(ledger.verdicts, overrides, ledger.steps), drained(order, ledger.verdicts, ledger.drain, ledger.could), order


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
        hot: pass_heat() of the pass, None for no thermal gate.
        step: heat_step() of the pass, None where only the temperature
            counts (list).
        pause: pausing.record() of the store, None while the queue runs;
            every waiting entry pausing.passes() does not let through waits
            with pausing.reason() (requirement 322).
        since: shortlane.SINCE of the store, None without one.
        lanes: filled by decide() with {entry id: the trace step} of each
            entry it lets into the lane for short jobs.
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
    hot: Heat | tuple[float, int, int] | None = None
    pause: dict | None = None
    step: str | None = None
    since: float | None = None
    lanes: dict[str, str] = field(default_factory=dict)


def footprints_of(cfg: dict, entries: list[dict], poll: Poll) -> dict[str, dict[str, float]]:
    return {entry["id"]: need_of(cfg, entry, poll.signatures, poll.kinds) for entry in entries}


def booked(entries: list[dict], footprints: dict[str, dict[str, float]]) -> dict[str, float]:
    return {r: sum(footprints[e["id"]][r] for e in entries if e["status"] == "active") for r in history.RESOURCES}


def stop_why(sample: dict[str, float | None], cfg: dict, stage_now: str) -> str | None:
    """Returns:
        memcap.breach() of the stop bound while the memory stage is
        stop, else None; psi_some counts under the limits file.
    """
    if stage_now != "stop":
        return None
    pressures = (*watch.PRESSURES["stop"], *(("psi_some",) if limit_file.KEY in cfg else ()))
    return memcap.breach(sample, cfg["memory_limits"]["stop"], pressures)


def pass_of(cfg: dict, poll: Poll, footprints: dict[str, dict[str, float]], load: dict[str, float]) -> Pass:
    now, free_gb = poll.now, poll.free_gb
    sample = watch.memory() if poll.memory is None else poll.memory
    stage_now = watch.memory_stage(sample, cfg)
    return Pass(
        free_gb=free_gb, floor=cfg["thresholds_gb"]["stop"], stage=stage(cfg, free_gb, now),
        memory=stage_now, silenced=silenced(now),
        memory_why=stop_why(sample, cfg, stage_now), available=sample["available"],
        slot_limits=slot_caps(cfg, poll.kinds), footprints=footprints,
        band=overbooked(band(cfg) | ({} if poll.target is None else {"target": poll.target}), overbook(cfg)),
        load=load, ranks=register_ranks(), agents=agent_ranks(), loaded=poll.loaded,
        exclusive=set(cfg.get("exclusive_kinds", [])), light=hubrows.light_kinds(cfg), drain=poll.drain, now=now,
        settle=(cfg["load_limits"]["sample_seconds"], poll.granted), rules=rules_of(cfg), order=order_rule(cfg), hot=poll.hot, step=poll.step,
        profiles=profile_knobs(cfg), ladder=ladders.soft(cfg), backfill=strategies.backfill(cfg),
        drain_after=strategies.policy(cfg)["drain_after_minutes"] * 60, paused=pause_gate(cfg, poll.pause),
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
        evaluate() under the config's profiles, priority_ladder,
        strategy.backfill and policy.drain_after_minutes over the entries
        no `after` task holds, each carrying
        its learned MINUTES (history.learned_value(), None unknown) for
        backfills() and ordered(), its task's WSJF score under the WSJF
        rule (register_scores()), its BOOKED_RAM footprint, and a waiting
        one its disk override as need_gb
        (disk_need()), under slot_caps() and priority_rules (rules_of()),
        with the lane for short jobs once one waits (lane_of()), those led
        by their wait.
    """
    footprints = footprints_of(cfg, entries, poll)
    load = booked(entries, footprints) if poll.load is None else poll.load
    steps = {} if trace is None else trace
    with remembered():
        waits = after_waits(entries, rules_of(cfg), profile_knobs(cfg)) | parked_waits(entries)
        scores = register_scores() if order_rule(cfg) == WSJF else {}
        signatures, kinds = poll.signatures, poll.kinds
        timed = [{**e, MINUTES: history.learned_value(signatures, e["kind"], aliases_of(e), "minutes"), "need_gb": disk_need(e, kinds),
                  WSJF: scores.get(e["task"]), BOOKED_RAM: footprints[e["id"]]["ram"]}
                 for e in entries if e["id"] not in waits]
        view, small = pass_of(cfg, poll, footprints, load), small_ids(timed, (signatures, kinds), poll.now)
        lane = lane_of(cfg, timed, small, kept_waiting(timed, view, small), poll) if small else None
        verdicts, drain, order = evaluate(timed, replace(view, lane=lane), trace=steps)
    steps.update({entry_id: [reason] for entry_id, reason in waits.items()})
    return verdicts | waits, drain, order


def kept_waiting(entries: list[dict], view: Pass, small: frozenset[str]) -> str | None:
    """Args:
        entries: the entries evaluate() decides.
        view: the pass without a lane.
        small: small_ids() of the entries.

    Returns:
        The first waiting entry that is not short and would start in this
        pass were the jobs in the lane gone, with their lane_share(), slots
        and disk; None without one. One that lacks only cores counts not:
        a job in the lane holds none.
    """
    running = in_lane(entries)
    gone, share = {e["id"] for e in running}, lane_share()
    load = {resource: max(0.0, view.load[resource] - len(gone) * share[resource]) for resource in view.load}
    left = [e for e in entries if e["id"] not in gone]
    skipped = small | {e["id"] for e in left if corespan.floored(e)}
    verdicts = evaluate(left, replace(view, load=load))[0]
    return next((entry_id for entry_id, reason in verdicts.items() if reason is None and entry_id not in skipped), None)


def pause_gate(cfg: dict, pause: dict | None) -> Callable[[dict], str | None] | None:
    """Returns:
        (entry) -> pausing.reason() of pause unless pausing.passes() lets
        entry through, else None; None while no pause is in force.
    """
    if pause is None:
        return None
    light = hubrows.light_kinds(cfg)
    return lambda entry: None if pausing.passes(entry, cfg, light, hubrows.ROW) else pausing.reason(pause)


def psi_calm(cfg: dict) -> float:
    held = cfg.get(limit_file.KEY)
    return aimd.PSI_CALM if held is None else held["psi"]["lower"]


def aimed(cfg: dict, load: dict[str, float], pressure: dict[str, float | None], now: float) -> dict:
    """Args:
        cfg: the config under the limits file in force.
        load: {ram, cpu} measured this poll, in percent.
        pressure: the watch memory sample of this poll.
        now: epoch seconds.

    Returns:
        The AIMD state after this poll's step (aimd.stepped() over the
        band(), at most one step per POLL_SECONDS however many holds poll),
        which wait() keeps (keep_target()) only with a pass that raised
        nothing, under the store lock, so polls never interleave.
    """
    return aimd.stepped(watch.read_json(TARGET), band(cfg), load, pressure, aimd.Pace(psi_calm(cfg), now, POLL_SECONDS))


def keep_target(state: dict) -> None:
    if state != watch.read_json(TARGET):
        with contextlib.suppress(OSError):
            nofollow.replace(watch.ROOT, TARGET, json.dumps(state), 0o600)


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
            shown[entry_id] = BACKFILLED if any(shown.values()) else None
        else:
            shown[entry_id] = f"escalated {fired[-1]}: {reason}" if fired and not shown else reason
    return shown
