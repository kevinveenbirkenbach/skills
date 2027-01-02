from __future__ import annotations

import argparse
import os
import time

from kvbq_commands import job_class, ranked
from kvbq_common import (
    ALONE,
    BARRIER,
    CALL_SHOWN,
    HOUR,
    JUMP,
    MOVED,
    OPERATOR,
    OVERRIDE,
    OVERRIDE_FIELDS,
    OVERRIDE_HOURS,
    OVERRIDE_SEQ,
    OVERRIDES,
    PARK_SHOWN,
    PARKED,
    PARKED_BY,
    PREFIX,
    REPOSITORY_NAME,
    SCOPE,
    SHARE_FIELDS,
    STOPPED,
    corespan,
    fail,
    ladders,
    pausing,
    priorities,
    sibling,
    strategies,
    watch,
)
from kvbq_escalation import act
from kvbq_order import (
    agent_ranks,
    barred,
    grant_order,
    profiled,
    register_ranks,
    unparked,
)
from kvbq_overrides import kept_overrides
from kvbq_reasons import silent
from kvbq_settings import config, order_rule, profile_knobs, rules_of
from kvbq_store import store


def own_waiting(data: dict, entry_id: str, session: str) -> dict:
    """Returns:
        The waiting entry entry_id of session; fail() without one, so the
        store stays unchanged.
    """
    mine = [e for e in data["entries"] if e["id"] == entry_id and e["status"] == "waiting" and e["session"] == session]
    if not mine:
        fail(f"no waiting entry {entry_id} of this session; `queue.py list` shows the ids")
    return mine[0]


def cmd_cancel(args: argparse.Namespace) -> int:
    if args.operator:
        return operator_cancel(args.id, args.reason)
    if args.reason is not None:
        fail("--reason goes with --operator")
    session, _ = sibling("council").caller(args.session)
    with store() as data:
        data["entries"].remove(own_waiting(data, args.id, session))
    print(f"cancelled {args.id}")
    return 0


def cmd_park(args: argparse.Namespace) -> int:
    """
    Args:
      args: id, a waiting entry of the caller's session, and reason, the
        event it waits for, its whitespace collapsed and cut to
        PARK_SHOWN; parked again it keeps the time it was first parked.
    """
    said = " ".join(args.reason.split())[:PARK_SHOWN]
    if not said:
        fail("a parked job needs a --reason: the event it waits for")
    session, _ = sibling("council").caller(args.session)
    now = time.time()
    with store() as data:
        entry = own_waiting(data, args.id, session)
        if OVERRIDE in entry:
            fail(f"the operator starts {args.id} now; a job started now is not parked")
        entry[PARKED] = {"ts": entry[PARKED]["ts"] if PARKED in entry else now, "reason": said}
        entry.update(reason=PARKED_BY + said, trace=[PARKED_BY + said])
    print(f"parked {args.id}: {said}; the others pass it until `queue.py unpark {args.id}` puts it back in its place")
    return 0


def cmd_unpark(args: argparse.Namespace) -> int:
    session, _ = sibling("council").caller(args.session)
    with store() as data:
        entry = own_waiting(data, args.id, session)
        if not unparked(entry, time.time()):
            fail(f"{args.id} is not parked")
        entry.update(reason=None, trace=[])
    print(f"unparked {args.id}: it waits in its old place again")
    return 0


def operator_cancel(entry_id: str, reason: str | None) -> int:
    """Args:
        entry_id: a waiting entry of any session, or a running one whose
            session is gone (ALONE), as nobody else can end that one.
        reason: why the operator cancels it; its whitespace collapses.

    Returns:
        0 once the entry left the queue, or a running one carries STOPPED,
        on which its hold ends it, and its agent got the radio call
        `Operator cancelled queue job <id> (<command>): <reason>` (act(),
        the command cut to CALL_SHOWN), one call per part of the radio's untrusted.parts();
        a failed part is logged and the entry stays gone.
    """
    said = " ".join((reason or "").split())
    if not said:
        fail("an operator cancel needs a --reason its agent reads")
    with store() as data:
        found = [e for e in data["entries"] if e["id"] == entry_id]
        if not found:
            fail(f"no entry {entry_id}; `queue.py list` shows the ids")
        if found[0]["status"] == "waiting":
            data["entries"].remove(found[0])
        elif ALONE in found[0]:
            found[0][STOPPED] = said
        else:
            fail(f"{entry_id} runs; a running job is never cut short while its session lives")
    entry = found[0]
    text = f"Operator cancelled queue job {entry_id} ({entry['cmd'][:CALL_SHOWN]}): {said}"
    act([(f"called {entry['name']}", ["send", "call", part, "--to", entry["name"], "--sid", entry["session"]]) for part in sibling("untrusted").parts(text)], [], OPERATOR)
    print(f"cancelled {entry_id}")
    return 0


def movable(data: dict, args: argparse.Namespace, register: dict[str, dict]) -> dict:
    """Returns:
        The waiting entry args.id, which may move before args.before; fail()
        when one of them waits nowhere or they are in two bands.
    """
    waiting = {e["id"]: e for e in data["entries"] if e["status"] == "waiting"}
    missing = [entry_id for entry_id in (args.id, args.before) if entry_id not in waiting]
    if missing:
        fail(f"no waiting entry {missing[0]}; `queue.py list` shows the ids")
    bands = [job_class(waiting[entry_id], register.get(waiting[entry_id]["task"], {}).get("prio")) for entry_id in (args.id, args.before)]
    if bands[0] != bands[1]:
        fail(f"{args.id} waits in the {bands[0]} band and {args.before} in the {bands[1]} band; a move stays inside its band and never passes a hotfix")
    return waiting[args.id]


def cmd_move(args: argparse.Namespace) -> int:
    if args.id == args.before:
        fail("a job moves before another job")
    register = sibling("rasci").merged(False)
    cfg = config()
    with store() as data:
        movable(data, args, register)
    order = [entry_id for entry_id in ranked(cfg, watch.disk(cfg)[0], time.time(), {})["competing"] if entry_id != args.id]
    behind = order[order.index(args.before) + 1:] if args.before in order else []
    with store() as data:
        movable(data, args, register)[MOVED] = {"before": args.before, "behind": behind, "ts": time.time()}
    rest = f" and of the {len(behind)} behind it now" if behind else ""
    print(f"moved {args.id} before {args.before}: until {args.id} starts it stays ahead of {args.before}{rest}")
    return 0


def picked(data: dict, ids: list[str]) -> list[dict]:
    """Returns:
        The waiting entries of ids in the order given; fail() on an id named
        twice or one that waits nowhere, so the store stays unchanged.
    """
    if len(set(ids)) != len(ids):
        fail("an id is named twice")
    waiting = {e["id"]: e for e in data["entries"] if e["status"] == "waiting"}
    missing = [entry_id for entry_id in ids if entry_id not in waiting]
    if missing:
        fail(f"no waiting entry {missing[0]}; `queue.py list` shows the ids")
    return [waiting[entry_id] for entry_id in ids]


def cmd_override(args: argparse.Namespace) -> int:
    known = priorities.modes(config())[:-1]
    if args.mode not in known:
        fail(f"--mode is one of {', '.join(known)}")
    now = time.time()
    with store() as data:
        for at, entry in enumerate(picked(data, args.ids)):
            entry[OVERRIDE] = {**entry.get(OVERRIDE, {"ts": now, "at": at}), "mode": args.mode}
    if args.mode == priorities.ABSOLUTE:
        print(f"override {' '.join(args.ids)} absolute: each starts at its next poll while the live guard, the memory stage and the disk allow")
    elif args.mode == priorities.FLEXIBLE:
        print(f"override {' '.join(args.ids)} flexible: each leads the queue and starts at its next poll while the band, its slots and the disk allow")
    else:
        print(f"override {' '.join(args.ids)} {args.mode}: {priorities.sentence(priorities.by_name(config())[args.mode])}")
    return 0


def pause_caller(cfg: dict) -> tuple[str | None, str]:
    """Returns:
        (CLAUDE_CODE_SESSION_ID or None, setter()) once pausing.allowed()
        lets the caller pause or resume; fail() otherwise, nothing changed.
    """
    session = os.environ.get("CLAUDE_CODE_SESSION_ID") or None
    refused = pausing.allowed(cfg, session, bool(session) and watch.chairs(session))
    if refused is not None:
        fail(refused)
    return session, setter()


def pause_told(session: str | None, text: str) -> None:
    """Args:
        session: the agent session that paused or resumed, None for the
            operator.
        text: what happened; every agent gets one post, and for a session
            the operator one security message (requirement 322 decisions 10
            and 11).
    """
    sends = [("pause posted", ["post", f"{PREFIX}{text}"])]
    if session:
        sends.append(("pause reported to the operator", ["send", "security", f"{PREFIX}{text}; not the operator's own change"]))
    act(sends, [], session or OPERATOR)


def cmd_pause(args: argparse.Namespace) -> int:
    """
    Args:
      args: hours, the optional duration of `--for` within pausing.HOURS.
        A pause in force keeps its first since and exits 0 (decision 9).
    """
    cfg = config()
    if args.hours is not None and not pausing.HOURS[0] <= args.hours <= pausing.HOURS[1]:
        fail(f"--for lies from {pausing.HOURS[0]:g} to {pausing.HOURS[1]} hours")
    session, by = pause_caller(cfg)
    now = time.time()
    with store() as data:
        held = pausing.record(data, now)
        if held is None:
            data[pausing.KEY] = held = pausing.paused(now, by, args.hours)
            fresh_pause = True
        else:
            fresh_pause = False
    print(pausing.headline(held))
    if fresh_pause:
        pause_told(session, f"queue {pausing.headline(held)}; holds wait until resume, running jobs finish")
    return 0


def cmd_resume(_: argparse.Namespace) -> int:
    cfg = config()
    session, by = pause_caller(cfg)
    with store() as data:
        found = data.pop(pausing.KEY, None) is not None
    if not found:
        print("not paused")
        return 0
    print(f"resumed by {by}")
    pause_told(session, f"queue resumed by {by}; waiting holds start at their next poll")
    return 0


def cmd_jump(args: argparse.Namespace) -> int:
    now = time.time()
    with store() as data:
        for at, entry in enumerate(picked(data, args.ids)):
            entry[JUMP] = {"ts": now, "at": at}
    print(f"jumped {' '.join(args.ids)} to position 1; each still waits for the band, the limits and its line")
    return 0


def cmd_barrier(args: argparse.Namespace) -> int:
    """
    Args:
      args: ids, each getting a barrier that keeps the ids before it in the
        current grant order (grant_order(), barred()) ahead and holds every
        other one behind it until it starts; lift drops their barriers.
    """
    cfg = config()
    now = time.time()
    with store() as data:
        chosen = picked(data, args.ids)
        if args.lift:
            for entry in chosen:
                entry.pop(BARRIER, None)
        else:
            polling = [e for e in data["entries"] if e["status"] == "waiting" and not silent(e, now)]
            ranks, agents = register_ranks(), agent_ranks()
            modes = profiled(polling, rules_of(cfg), profile_knobs(cfg))[2]
            for entry in chosen:
                order = [e["id"] for e in barred(grant_order(polling, ranks, agents, modes, order_rule(cfg), ladders.soft(cfg)))]
                entry[BARRIER] = {"ts": now, "ahead": order[: order.index(entry["id"])] if entry["id"] in order else []}
    print(f"barrier {'lifted from' if args.lift else 'set on'} {' '.join(args.ids)}")
    return 0


def override_records(cfg: dict, args: argparse.Namespace, entries: list[dict], now: float, by: str) -> list[dict]:
    """
    Args:
      cfg: the config; the scope's kind must be a key of slot_need_gb.
      args: scope (`<kind>` or `<kind>/<sub>`), repo, job, slots, ram, cpu,
        disk, hours and permanent.
      entries: the queue's entries; a job must be one of them, of the
        scope's kind.
      now: epoch seconds.
      by: who sets them.

    Returns:
      One record per value given: {scope, repository, job, field, value,
      expires (now plus hours, policy.override_hours unless set, within
      OVERRIDE_HOURS; None when permanent), by, at}; fail() on a scope,
      repository, job or value that does not fit, or slots with a job or
      repository, as parallel slots override the kind or subkind alone.
    """
    match = SCOPE.fullmatch(args.scope)
    if match is None or match.group(1) not in cfg["slot_need_gb"]:
        fail(f"{args.scope} is no kind of slot_need_gb, optionally /<subkind>")
    if args.repo is not None and not REPOSITORY_NAME.fullmatch(args.repo):
        fail(f"{args.repo!r} is no repository name")
    if args.job is not None and not any(e["id"] == args.job and e["kind"] == match.group(1) for e in entries):
        fail(f"no queue entry {args.job} of kind {match.group(1)}; `queue.py list` shows the ids")
    given = {field: getattr(args, field) for field in OVERRIDE_FIELDS if getattr(args, field) is not None}
    if not given:
        fail("name at least one of --slots, --ram, --cpu, --disk, --cores-min and --cores-max")
    if "slots" in given and (args.job or args.repo):
        fail("parallel slots override the kind or subkind; --slots takes no --job or --repo")
    problem = next((field for field, value in given.items() if not (
        isinstance(value, int) and value >= 0 if field == "slots" else isinstance(value, int) and value >= 1 if field in corespan.FIELDS
        else 0 < value <= 100 if field in SHARE_FIELDS else value >= 0)), None)
    if problem is not None:
        fail(f"--{problem.replace('_', '-')} {given[problem]:g} is out of range: slots a whole number from 0, ram and cpu above 0 up to 100, disk from 0,"
             " cores-min and cores-max a whole number from 1")
    if args.permanent and args.hours is not None:
        fail("--permanent takes no --hours")
    hours = strategies.policy(cfg)["override_hours"] if args.hours is None else args.hours
    if not OVERRIDE_HOURS[0] <= hours <= OVERRIDE_HOURS[1]:
        fail(f"--hours lies from {OVERRIDE_HOURS[0]} to {OVERRIDE_HOURS[1]}")
    expires = None if args.permanent else now + hours * HOUR
    return [{"scope": args.scope, "repository": args.repo, "job": args.job, "field": field, "value": value, "expires": expires, "by": by, "at": now}
            for field, value in given.items()]


def setter() -> str:
    """Returns:
        The name of the session that sets an override, OPERATOR when none
        runs it, as the hub's runner does.
    """
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        return OPERATOR
    return sibling("council").live_sessions().get(session) or session


def cmd_overrides(args: argparse.Namespace) -> int:
    """
    Args:
      args: action set adds override_records(), each replacing the record
        of the same scope, repository, job and field; reset drops the
        records of the ids, or every one with --all, so the learned values
        apply at the next poll.
    """
    now = time.time()
    cfg = config() if args.action == "set" else None
    with store() as data:
        records = kept_overrides({**data, OVERRIDES: data.get(OVERRIDES, [])}, now)
        if args.action == "set":
            fresh_records = override_records(cfg, args, data["entries"], now, setter())
            same = {(r["scope"], r["repository"], r["job"], r["field"]) for r in fresh_records}
            records = [r for r in records if (r["scope"], r.get("repository"), r.get("job"), r["field"]) not in same]
            for record in fresh_records:
                data[OVERRIDE_SEQ] = data.get(OVERRIDE_SEQ, 0) + 1
                records.append({"id": f"o{data[OVERRIDE_SEQ]}", **record})
            shown = [r["id"] for r in records[-len(fresh_records):]]
        else:
            if not args.all and not args.ids:
                fail("name override ids or --all")
            missing = [entry_id for entry_id in args.ids if entry_id not in {r["id"] for r in records}]
            if missing:
                fail(f"no override {missing[0]} in force; `queue.py learned --json` lists them")
            shown = [r["id"] for r in records] if args.all else list(args.ids)
            records = [] if args.all else [r for r in records if r["id"] not in args.ids]
        data[OVERRIDES] = records
    print(f"overrides {args.action}: {' '.join(shown) or 'none'}")
    return 0
