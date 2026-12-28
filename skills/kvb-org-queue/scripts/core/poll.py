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
    BARRIER,
    CANCELLED,
    CLEANUP,
    CODE,
    DRAIN,
    DRAINED,
    EVALUATED,
    FITS_SINCE,
    FROZEN,
    GRANTED,
    GRANTED_CPU,
    GRANTED_MEM,
    HOST_SKILLS,
    JUMP,
    LESSON_LAG,
    MOVED,
    OVERRIDE,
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
    sibling,
    strategies,
    swapgate,
    unmark,
    watch,
)
from kvbq_decision import Poll, aimed, decide, keep_target, labelled, latched
from kvbq_escalation import DiskState, act, cleaned, cleanup_outcome, stall_logs
from kvbq_heat import heat_step, pass_heat
from kvbq_hold import pause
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
from kvbq_turns import Share, explain, heard, publish, ring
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


def wait(cfg: dict, entry_id: str, caught: list[int], wake: int) -> tuple[int | None, int, bool, dict | None, list[int]]:
    """Poll until the grant.

    Args:
      cfg: the config at the hold's start; every pass reads it anew. A poll
        that Share.followed() answers has no pass.
      entry_id: this hold's entry.
      caught: signals the caller caught; the first ends the wait.
      wake: the hold's bell (belled()), readable once a signal is caught or
        another hold's pass gives this one its turn (pause()).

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
            say(None if place == shown else f"{entry_id} waits{'' if place[0] is None else f' at position {place[0]}'}: {place[1]}")
            shown = place
            share.rung = pause(wake, share.spent(window))
    return 128 + caught[0], 0, False, None, []


def say(line: str | None) -> None:
    if line is not None:
        print(f"queue: {line}", file=sys.stderr, flush=True)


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
        given: the sampled() of the pass that gave this hold its turn; None
            measures the load anew.

    Returns:
        wait()'s result once the entry was cancelled, else the Outcome of
        one pass under the store lock (passed() on a copy of the store,
        failed() when it raises).
    """
    taught = failsafe.attempted(lambda: learned(cfg, time.time(), LESSON_LAG))
    sample = {**(measured(cfg) if given is None else given), "pressure": watch.memory(), "free": watch.disk(cfg)[0], "learned": taught}
    sample["swapped"] = swapgate.read(watch.ROOT, cfg, time.time())
    with store() as data:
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
                pause=halt, step=heat_step(view, hot, now))
    steps: dict[str, list[str]] = {}
    verdicts, drain, order = decide(cfg, view["entries"], poll, trace=steps)
    view[DRAIN] = latched(view, drain, now)
    fitting(view, verdicts, hubrows.light_kinds(cfg), now)
    own["trace"] = steps[entry_id]
    claims = functools.partial(claiming, cfg, dict(verdicts), kinds)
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
    fired = None
    if halt is None:
        disk = DiskState(cfg["thresholds_gb"]["stop"], free, functools.partial(cleanup_outcome, now), now)
        outcome.sends, outcome.logs, outcome.clean = stall_logs(view, order, verdicts, disk, policy["idle_minutes"] * 60)
        outcome.head = (view.get(CLEANUP) or {}).get("head")
        fired = view[STALL]["fired"] if STALL in view else []
    outcome.reason = explain(view, own, verdicts | published(view, own, verdicts, claims, outcome), steps, fired)
    outcome.position = list(verdicts).index(entry_id) + 1
    return state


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


def claiming(cfg: dict, verdicts: dict[str, str | None], kinds: dict[str, dict], entries: list[dict], entry: dict) -> tuple[list[int], str | None, list]:
    """Returns:
        claimed() of entry among entries, behind those verdicts names before
        it, on the cores its own hold sees, whichever hold evaluates.
    """
    ahead = dict(itertools.takewhile(lambda one: one[0] != entry["id"], verdicts.items()))
    return claimed(cfg, entries, entry, ahead, budget_of(cfg, kinds, seen_by(entry)))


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


def mark_granted(data: dict, entry: dict, reason: str | None, live: Live,
                 grant: tuple[dict | None, list[int]]) -> tuple[None, int, bool, dict | None, list[int]]:
    """Args:
        data: the store data the grant lands in.
        entry: the granted entry; its MOVED, JUMP and BARRIER pins go.
        reason: its labelled() reason.
        live: the poll's sample.
        grant: (the footprint the grant booked, the cores it gave).

    Returns:
        wait()'s result once entry is marked active on live and booked.
    """
    booked, given = grant
    concurrent = sum(e["status"] == "active" for e in data["entries"])
    for pin in (MOVED, JUMP, BARRIER):
        entry.pop(pin, None)
    entry.update(status="active", granted=live.now, reason=reason,
                 **{GRANTED_MEM: live.mem, GRANTED_CPU: live.cpu, FROZEN: booked, cores.CORES: given})
    data[GRANTED] = live.now
    data.pop(STALL, None)
    return None, concurrent, OVERRIDE in entry, booked, given
