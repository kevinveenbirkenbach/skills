from __future__ import annotations

import contextlib
import copy
import functools
import itertools
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from kvbq_backfill import (
    resting,
)
from kvbq_common import (
    AFFINITY,
    ALIASES,
    CANCELLED,
    CLEANUP,
    CODE,
    DRAIN,
    DRAINED,
    EVALUATED,
    FITS_SINCE,
    GRANTED,
    HOST_SKILLS,
    LESSON_LAG,
    PREFIX,
    SAMPLE,
    SKILLS,
    STALL,
    SYS,
    Stale,
    aimd,
    code_of,
    cores,
    failsafe,
    hubrows,
    pausing,
    shortlane,
    sibling,
    strategies,
    swapgate,
    unmark,
    watch,
)
from kvbq_decision import Poll, aimed, decide, keep_target, labelled, latched
from kvbq_escalation import DiskState, act, cleaned, cleanup_outcome, stall_logs
from kvbq_forecast import told_held
from kvbq_granted import lane_granted, mark_granted
from kvbq_heat import heat_step, pass_heat
from kvbq_hold import pause
from kvbq_lane import longer_waits
from kvbq_learning import forget, learned
from kvbq_load import (
    Live,
    admitted_ram,
    core_shares,
    damped,
    ease_margins,
    footprint,
    held_back,
    live_load,
    swap_held,
)
from kvbq_overrides import kept_overrides, steered
from kvbq_reasons import rejoin
from kvbq_settings import band, fresh
from kvbq_store import drop_log, living, seen_by, store
from kvbq_turns import Share, explain, heard, publish, ring, stands
from kvbq_widen import budget_of, claimed, retarget_tree


@dataclass
class Outcome:
    """Args:
        session: the session of this hold's entry.
        cmd: its command.
        told: the quarantine posts of the poll (quarantine.posts()).
        gone: the entries of dead holders the pass dropped; their logs go.
        granted: wait()'s result once the pass granted the entry, else None.
        sends: the radio sends of stall_logs() or failsafe.posted().
        logs: the lines to log.
        clean: whether to start the cleanup.
        head: the head of the stored CLEANUP state the cleanup is for.
        failure: the error the pass raised, else None.
        position: the entry's place in the grant order, None after a failure.
        reason: why it waits.
        shrunk: reclaim()'s (pid, cores until now, cores kept) of the
            running jobs the pass shrank, retargeted once it is stored.
        evaluated: what the pass left for the holds that follow (publish()),
            None after a failure.
        bell: the lock tag of the entry whose turn comes next, else None.
    """

    session: str
    cmd: str
    told: list
    gone: list[dict] = field(default_factory=list)
    granted: tuple | None = None
    sends: list = field(default_factory=list)
    logs: list[str] = field(default_factory=list)
    clean: bool = False
    head: str | None = None
    failure: BaseException | None = None
    position: int | None = None
    reason: str | None = None
    shrunk: list[tuple[int, list[int], list[int]]] = field(default_factory=list)
    evaluated: dict | None = None
    bell: str | None = None


def wait(cfg: dict, entry_id: str, caught: list[int], wake: int, unsaid: bool = False) -> tuple[int | None, int, bool, dict | None, list[int]]:
    """Poll until the grant.

    Args:
      cfg: the config at the hold's start; every pass reads it anew. A poll
        that Share.followed() answers has no pass.
      entry_id: this hold's entry.
      caught: signals the caller caught; the first ends the wait.
      wake: the hold's bell (belled()), readable once a signal is caught or
        another hold's pass gives this one its turn (pause()).
      unsaid: whether its expected wait is still to be said: the first poll
        that leaves it waiting says it (told_held()).

    Returns:
      (None, other active jobs at the grant, whether the entry carries
      OVERRIDE, the footprint the grant booked or None, the cores
      granted_cores() gave it) once granted, else (the exit code, 0, False,
      None, []). Each pass puts a quarantine.stand_in() in place of each
      broken entry and posts it once, steps the AIMD target (aimed()) and
      decides on a copy of the store, which replaces the store, the target,
      the job logs of gone entries and a cleanup start only when nothing
      raised, a SystemExit included; a raising poll grants nothing and keeps
      the entry waiting with failsafe.reason() (failsafe.posted()), one that
      raised while granting marks it failsafe.UNGRANTED (override_reason())
      until its own next pass raises nothing. A cleanup that did not start
      settles its head only.
    """
    shown = None
    seen: set[str] = set()
    with contextlib.closing(Share(entry_id)) as share:
        while not caught:
            host = code_of(HOST_SKILLS)
            if host not in (None, CODE):
                raise Stale(host, caught)
            window = cfg["load_limits"]["sample_seconds"]
            place = share.followed(window)
            if place is None:
                cfg = fresh(cfg)
                outcome = polled(cfg, entry_id, seen, share.sample)
                if isinstance(outcome, tuple):
                    return outcome
                share.decided(outcome.evaluated if outcome.granted is None else None)
                stored(outcome)
                if outcome.granted is not None:
                    say(None if shown is None else f"{entry_id} granted after waiting; running {outcome.cmd}")
                    return outcome.granted
                reported(outcome)
                place = outcome.position, outcome.reason
            if unsaid:
                told_held(cfg, entry_id)
                unsaid = False
            shown = waits_said(entry_id, place, shown)
            share.rung = pause(wake, share.spent(window))
    return 128 + caught[0], 0, False, None, []


def say(line: str | None) -> None:
    if line is not None:
        print("queue:", line, file=sys.stderr, flush=True)


def stored(outcome: Outcome) -> None:
    """Args:
        outcome: of a pass the store holds now; its bell rings, its
            quarantine posts go out and the logs of its gone entries go.
    """
    ring(outcome.bell)
    if outcome.told:
        sibling("quarantine").sent(act(outcome.told, [], outcome.session), store)
    for e in outcome.gone:
        drop_log(e)


def waits_said(entry_id: str, place: tuple[int | None, str | None], shown: tuple[int | None, str | None] | None) -> tuple[int | None, str | None]:
    """Args:
        entry_id: a waiting entry.
        place: (its position, None for one without; its reason) now.
        shown: the place its holder said last, None before the first.

    Returns:
        place, said on stderr when it changed.
    """
    position, reason = place
    where = "" if position is None else f" at position {position}"
    say(None if place == shown else f"{entry_id} waits{where}: {reason}")
    return place


def reported(outcome: Outcome) -> None:
    """Starts the cleanup the pass asked for, settling the stored CLEANUP of
    the same head when it did not start, then sends and logs what the pass
    found; a sent failure post releases the failsafe (failsafe.release()).
    """
    if outcome.clean:
        settled, started = cleaned({})
        outcome.logs.append(started)
        if settled:
            with store() as data:
                if (data.get(CLEANUP) or {}).get("head") == outcome.head:
                    data[CLEANUP] = {**data[CLEANUP], **settled}
    if failsafe.LABEL in act(outcome.sends, outcome.logs, outcome.session):
        with store() as data:
            failsafe.release(data, outcome.failure, SKILLS)


def measured(cfg: dict) -> dict:
    before = watch.core_times()
    cpu, mem = watch.load(cfg)
    return {"cpu": cpu, "mem": mem, "busy": watch.core_busy(before, watch.core_times())}


def polled(cfg: dict, entry_id: str, seen: set[str], given: dict | None) -> tuple | Outcome:
    """Args:
        cfg: the config of this poll.
        entry_id: this hold's entry.
        seen: the failure lines logged before (failsafe.logged()).
        given: the sampled() of the pass that gave this hold its turn; None,
            or one judged() refuses, measures the load anew.

    Returns:
        judged() of the one sample or the other.
    """
    taught = failsafe.attempted(lambda: learned(cfg, time.time(), LESSON_LAG))
    found = None if given is None else judged(cfg, entry_id, seen, surrounded(cfg, given, taught))
    return judged(cfg, entry_id, seen, surrounded(cfg, measured(cfg), taught)) if found is None else found


def surrounded(cfg: dict, load: dict, taught: Callable[[], tuple]) -> dict:
    """Returns:
        passed()'s sample but now: load, taught as its learned, and the rest
        read at this moment.
    """
    return {**load, "pressure": watch.memory(), "free": watch.disk(cfg)[0], "learned": taught, "swapped": swapgate.read(watch.ROOT, cfg, time.time())}


def judged(cfg: dict, entry_id: str, seen: set[str], sample: dict) -> tuple | Outcome | None:
    """Args:
        cfg, entry_id, seen: as polled() takes them.
        sample: surrounded(); one with a time at was taken over.

    Returns:
        wait()'s result once the entry was cancelled, else the Outcome of
        one pass under the store lock (passed() on a copy of the store,
        failed() when it raises); None, the store untouched, where a sample
        taken over no longer stands() once the lock is held.
    """
    with store() as data:
        if "at" in sample and not stands(sample, data, cfg["load_limits"]["sample_seconds"]):
            return None
        now = sample["now"] = time.time()
        sample.setdefault("at", now)
        sibling("quarantine").sound(data, now, ALIASES)
        mine = [e for e in data["entries"] if e["id"] == entry_id]
        if not mine:
            print(f"queue: {entry_id} was cancelled", file=sys.stderr)
            return CANCELLED, 0, False, None, []
        outcome = Outcome(session=mine[0]["session"], cmd=mine[0]["cmd"], told=sibling("quarantine").posts(data["entries"], PREFIX))
        granting: list[bool] = []
        try:
            view = copy.deepcopy(data)
            state = passed(cfg, view, entry_id, sample, outcome, granting)
        except (Exception, SystemExit) as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; failsafe posts and logs any error of the stall pass
            failed(data, mine[0], error, outcome, (seen, now, bool(granting)))
        else:
            data.clear()
            data.update(view)
            keep_target(state)
    for pid, before, kept in outcome.shrunk:
        retarget_tree(pid, before, kept)
    return outcome


def passed(cfg: dict, view: dict, entry_id: str, sample: dict, outcome: Outcome, granting: list[bool]) -> dict:
    """Args:
        cfg: the config of this poll.
        view: a copy of the store data, changed in place.
        entry_id: this hold's entry.
        sample: {cpu, mem, busy, pressure, free, swapped} measured this
            poll, learned, what failsafe.attempted() of learned() read
            before the store lock, and now, taken under it: a poll that
            waited for the lock still counts from the moment it decides; at
            is now, or the time of the pass whose sample this one took over.
        outcome: filled with what the pass found.
        granting: gets True once the pass grants the entry.

    Returns:
        The AIMD state of this poll (aimed()), kept once the pass is stored.
        The eased margin (ease_margins()) decides only whether the entry
        starts: a grant drops EASED_MARKS and books, as
        FROZEN and as the history row's PREDICTED, the footprint at the
        full learned margin, the booking margin() measures every run of
        the signature against.
    """
    now = sample["now"]
    cpu, mem, free = sample["cpu"], sample["mem"], sample["free"]
    signatures, kinds = sample["learned"]()
    own, outcome.gone = present(view, entry_id, now)
    view[SAMPLE] = {"cpu": cpu, "mem": mem, "at": sample["at"], "busy": {str(core): share for core, share in sample["busy"].items()}}
    kinds = steered(kinds, kept_overrides(view, now), cfg["load_limits"])
    taken = cores.committed(view["entries"], sample["busy"], core_shares(view["entries"], signatures, len(sample["busy"])))
    policy = strategies.policy(cfg)
    live = Live(cpu=cpu, mem=mem, admitted=admitted_ram(view, now), now=now, ramp=policy["ramp_seconds"])
    ease_margins(cfg, view["entries"], (signatures, kinds), live, policy["drain_after_minutes"] * 60)
    loaded = damped(swap_held(held_back(cfg, view["entries"], signatures, kinds, replace(live, cpu=max(cpu, taken))), view["entries"],
                              sample["swapped"], signatures, kinds), view["entries"], now)
    load = live_load(view["entries"], signatures, kinds, live)
    load["cpu"] = max(load["cpu"], taken)
    state = aimed(cfg, {"cpu": cpu, "ram": mem}, sample["pressure"], now)
    if pausing.expired(view, now):
        view.pop(pausing.KEY)
    halt = pausing.record(view, now)
    hot = pass_heat(cfg, view, SYS, now)
    poll = Poll(free_gb=free, now=now, signatures=signatures, kinds=kinds, loaded=loaded, load=load, drain=view.get(DRAIN),
                target=aimd.target(state, band(cfg)), memory=sample["pressure"], granted=view.get(GRANTED), hot=hot,
                pause=halt, step=heat_step(view, hot, now), since=passing_since(view, (signatures, kinds), now))
    steps: dict[str, list[str]] = {}
    verdicts, drain, order = decide(cfg, view["entries"], poll, trace=steps)
    view[DRAIN] = latched(view, drain, now)
    fitting(view, verdicts, hubrows.light_kinds(cfg), now)
    own["trace"] = steps[entry_id]
    claims = functools.partial(claiming, cfg, Decided(poll, order, dict(verdicts)))
    if entry_id in poll.lanes:
        granting.append(True)
        outcome.granted = lane_granted(view, own, live, (signatures, kinds), own[AFFINITY][:budget_of(cfg, kinds, own[AFFINITY]).size])
        published(view, own, verdicts, claims, outcome)
        return state
    if verdicts[entry_id] is None:
        granting.append(True)
        given, verdicts[entry_id], outcome.shrunk = claims(view["entries"], own)
        if verdicts[entry_id] is not None:
            granting.clear()
    if verdicts[entry_id] is None:
        unmark(own)
        outcome.granted = mark_granted(view, own, labelled(verdicts, [])[entry_id], live, (footprint(own, signatures, kinds), given))
        published(view, own, verdicts, claims, outcome)
        return state
    verdicts |= published(view, own, verdicts, claims, outcome)
    outcome.reason = explain(view, own, verdicts, steps, left_waiting(cfg, view, Decided(poll, order, verdicts), outcome))
    outcome.position = list(verdicts).index(entry_id) + 1
    return state


@dataclass(frozen=True)
class Decided:
    """Args:
        poll: what decide() decided on, with the jobs it lets into the lane.
        order: the polling waiting entries in grant order.
        verdicts: {waiting entry id: None or why it waits} in that order.
    """

    poll: Poll
    order: list[dict]
    verdicts: dict[str, str | None]


def present(view: dict, entry_id: str, now: float) -> tuple[dict, list[dict]]:
    """Returns:
        (the entry of entry_id, marked polled at now, with the cores its
        hold may run on now and free of the mark of a failed grant; the
        entries of dead holders, dropped from view). Every other hold that
        follows is marked polled at its sign of life (heard()).
    """
    gone = [e for e in view["entries"] if not living(e)]
    view["entries"] = [e for e in view["entries"] if e not in gone]
    [own] = [e for e in view["entries"] if e["id"] == entry_id]
    rejoin(own, now)
    own[AFFINITY] = cores.online()
    heard(view["entries"], own)
    own.pop(failsafe.UNGRANTED, None)
    return own, gone


def claiming(cfg: dict, decided: Decided, entries: list[dict], entry: dict) -> tuple[list[int], str | None, list]:
    """Returns:
        claimed() of entry among entries, behind those decided names before
        it, on the cores its own hold sees, whichever hold evaluates. A job
        the lane lets in claims none and keeps none from the others.
    """
    poll = decided.poll
    if entry["id"] in poll.lanes:
        return [], None, []
    before = itertools.takewhile(lambda told: told[0] != entry["id"], decided.verdicts.items())
    ahead = {told: reason for told, reason in before if told not in poll.lanes}
    return claimed(cfg, entries, entry, ahead, budget_of(cfg, poll.kinds, seen_by(entry)))


def published(view: dict, own: dict, verdicts: dict[str, str | None], claims: Callable[[list[dict], dict], tuple], outcome: Outcome) -> dict[str, str]:
    """Args:
        view: the store data of the pass.
        own: this hold's entry in it, granted or not.
        verdicts: decide()'s.
        claims: claiming() of the pass.
        outcome: gets what publish() left and the bell of the next turn.

    Returns:
        publish()'s entries that lack cores.
    """
    lacking = publish(view, own, verdicts, lambda entries, entry: claims(entries, entry)[1])
    outcome.evaluated = view[EVALUATED]
    outcome.bell = next((e.get("lock") for e in view["entries"] if e["id"] == outcome.evaluated["turn"]), None)
    return lacking


def left_waiting(cfg: dict, view: dict, decided: Decided, outcome: Outcome) -> list[str] | None:
    """Args:
        cfg: the config of this poll.
        view: a copy of the store data, changed in place.
        decided: what the pass decided, with a reason also for each job
            that only lacks cores. A job the lane lets in is no grant
            to the others: it neither ends nor mutes the alarm of the longer
            job it passes.
        outcome: gets what the stall of the head calls for (stall_logs()).

    Returns:
        The steps fired in the stall, None while the queue is paused.
    """
    poll = decided.poll
    if poll.pause is not None:
        return None
    disk = DiskState(cfg["thresholds_gb"]["stop"], poll.free_gb, functools.partial(cleanup_outcome, poll.now), poll.now)
    order = [entry for entry in decided.order if entry["id"] not in poll.lanes]
    others = {entry_id: reason for entry_id, reason in decided.verdicts.items() if entry_id not in poll.lanes}
    outcome.sends, outcome.logs, outcome.clean = stall_logs(view, order, others, disk, strategies.policy(cfg)["idle_minutes"] * 60)
    outcome.head = (view.get(CLEANUP) or {}).get("head")
    return view[STALL]["fired"] if STALL in view else []


def passing_since(view: dict, learned: tuple[dict, dict], now: float) -> float | None:
    """Args:
        view: a copy of the store data, changed in place.
        learned: the signature and the kind map of the pass.
        now: epoch seconds.

    Returns:
        shortlane.SINCE of the store, dropped once no longer job waits.
    """
    if not longer_waits(view["entries"], learned, now):
        view.pop(shortlane.SINCE, None)
    return view.get(shortlane.SINCE)


def heads_of(view: dict, verdicts: dict[str, str | None]) -> list[dict]:
    """Returns:
        The drain head and every entry a verdict names as the one the queue
        drains for.
    """
    named = {view[DRAIN], *(reason.removeprefix(DRAINED) for reason in verdicts.values() if reason and reason.startswith(DRAINED))}
    return [e for e in view["entries"] if e["id"] in named]


def fitting(view: dict, verdicts: dict[str, str | None], light: set[str], now: float) -> None:
    """Marks the drain head, and the entry that reserves in place of a
    resting one, with FITS_SINCE, when the queue first drained for it
    (backfills()), and clears the mark while it rests (resting()) or the
    queue drains for another one.
    """
    active = [e for e in view["entries"] if e["status"] == "active"]
    for e in heads_of(view, verdicts):
        reason = verdicts.get(e["id"])
        if resting(e, reason, active, light) or (reason or "").startswith(DRAINED):
            e.pop(FITS_SINCE, None)
        else:
            e.setdefault(FITS_SINCE, now)


def failed(data: dict, entry: dict, error: BaseException, outcome: Outcome, when: tuple[set[str], float, bool]) -> None:
    """What was learned goes with the failed pass (forget()).

    Args:
        data: the store data, left as it was but for entry.
        entry: this hold's entry; it keeps waiting with failsafe.reason(),
            marked failsafe.UNGRANTED when the pass raised while granting.
        error: what the pass raised.
        outcome: gets the failure, its posts and log lines.
        when: (the failure lines logged before, epoch seconds, whether the
            pass was granting).
    """
    seen, now, granting = when
    reason = failsafe.reason(error)
    forget()
    outcome.failure, outcome.gone, outcome.granted, outcome.clean, outcome.head, outcome.shrunk = error, [], None, False, None, []
    outcome.evaluated = outcome.bell = None
    outcome.sends, outcome.logs = failsafe.posted(data, error, PREFIX, SKILLS, now), failsafe.logged(error, seen, SKILLS)
    outcome.reason, outcome.position = reason, None
    with contextlib.suppress(Exception):
        rejoin(entry, now)
    entry.update(reason=reason, trace=[reason], polled=now, **({failsafe.UNGRANTED: reason} if granting else {}))
