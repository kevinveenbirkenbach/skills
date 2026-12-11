from __future__ import annotations

import argparse
import contextlib
import functools
import os
import select
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType

from kvbq_block import title_of
from kvbq_common import (
    ALIASES,
    CANCELLED,
    CLAIMS,
    CODE,
    DRAIN,
    FROZEN,
    GRANTED,
    GRANTED_CPU,
    GRANTED_MEM,
    HOST_SKILLS,
    HOTFIX,
    LOG,
    NOT_RUN,
    OVERRIDE,
    POLL_SECONDS,
    STALL,
    Stale,
    code_of,
    config,
    fail,
    fresh,
    history,
    learned,
    nofollow,
    sibling,
    standstill,
    watch,
)
from kvbq_decision import (
    Live,
    Poll,
    admitted_ram,
    aimed,
    decide,
    footprint,
    held_back,
    labelled,
    latched,
    live_load,
)
from kvbq_escalation import DiskState, act, cleanup_outcome, stall_logs
from kvbq_joblog import flushed, forwarded, job_log, outlet, stream_fd
from kvbq_reasons import rejoin
from kvbq_signatures import aliases, claims_of, workdir
from kvbq_store import (
    drop_log,
    enqueue,
    hand_over,
    holding,
    identity,
    leave,
    prune,
    store,
    update,
)


def pause(wake: int) -> None:
    select.select([wake], [], [], POLL_SECONDS)


def wait(cfg: dict, entry_id: str, caught: list[int], wake: int) -> tuple[int | None, int, bool]:
    """Poll until the grant.

    Args:
      cfg: the config at the hold's start; every poll reads it anew.
      entry_id: this hold's entry.
      caught: signals the caller caught; the first ends the wait.
      wake: the read end of the signal wakeup pipe; a caught signal makes it
        readable, so a pause between polls ends at once.

    Returns:
      (None, other active jobs at the grant, whether the entry carries
      OVERRIDE, the footprint the grant booked or None) once granted, else
      (the exit code, 0, False, None). Each poll steps the AIMD target
      (aimed()) and decides under it.
    """
    shown = None
    while not caught:
        host = code_of(HOST_SKILLS)
        if host not in (None, CODE):
            raise Stale(host, caught)
        cfg = fresh(cfg)
        done, waiting = polled(cfg, entry_id, shown is not None)
        if done is not None:
            return done
        sends, logs, session, position, reason = waiting
        act(sends, logs, session)
        if (position, reason) != shown:
            print(f"queue: {entry_id} waits at position {position}: {reason}", file=sys.stderr, flush=True)
            shown = (position, reason)
        pause(wake)
    return 128 + caught[0], 0, False, None


def polled(cfg: dict, entry_id: str, waited: bool) -> tuple[tuple | None, tuple | None]:
    """Args:
        cfg: the config of this poll.
        entry_id: this hold's entry.
        waited: whether the hold showed a wait before; a grant then says so.

    Returns:
        (wait()'s result once the entry was cancelled or granted, None), else
        (None, (the radio sends and log lines of stalled(), the entry's
        session, its position, its reason)), from one pass under the store
        lock.
    """
    cpu, mem = watch.load(cfg)
    pressure = watch.memory()
    free, _ = watch.disk(cfg)
    now = time.time()
    signatures, kinds = learned(cfg, now)
    with store() as data:
        data["entries"] = prune(data["entries"])
        mine = [e for e in data["entries"] if e["id"] == entry_id]
        if not mine:
            print(f"queue: {entry_id} was cancelled", file=sys.stderr)
            return (CANCELLED, 0, False, None), None
        rejoin(data, mine[0], now)
        live = Live(cpu=cpu, mem=mem, admitted=admitted_ram(data, now), now=now)
        poll = Poll(
            free_gb=free, now=now, signatures=signatures, kinds=kinds, loaded=held_back(cfg, data["entries"], signatures, kinds, live),
            load=live_load(data["entries"], signatures, kinds, live), drain=data.get(DRAIN),
            target=aimed(cfg, {"cpu": cpu, "ram": mem}, pressure, now), memory=pressure, granted=data.get(GRANTED),
        )
        steps: dict[str, list[str]] = {}
        verdicts, drain, order = decide(cfg, data["entries"], poll, trace=steps)
        data[DRAIN] = latched(data, drain, now)
        mine[0]["trace"] = steps[entry_id]
        if verdicts[entry_id] is None:
            started = mark_granted(data, mine[0], labelled(verdicts, [])[entry_id], live, footprint(mine[0], signatures, kinds))
            if waited:
                print(f"queue: {entry_id} granted after waiting; running {mine[0]['cmd']}", file=sys.stderr, flush=True)
            return started, None
        sends, logs = stall_logs(data, order, verdicts, DiskState(cfg["thresholds_gb"]["stop"], free, functools.partial(cleanup_outcome, now), now))
        reason = labelled(verdicts, data[STALL]["fired"] if STALL in data else [])[entry_id]
        mine[0]["reason"] = reason
    return None, (sends, logs, mine[0]["session"], list(verdicts).index(entry_id) + 1, reason)


def mark_granted(data: dict, entry: dict, reason: str | None, live: Live, booked: dict | None) -> tuple[None, int, bool, dict | None]:
    """Returns:
        wait()'s result once entry is marked active on live and booked, the
        grant stored in data.
    """
    concurrent = sum(e["status"] == "active" for e in data["entries"])
    entry.update(status="active", granted=live.now, reason=reason, **{GRANTED_MEM: live.mem, GRANTED_CPU: live.cpu, FROZEN: booked})
    data[GRANTED] = live.now
    data.pop(STALL, None)
    return None, concurrent, OVERRIDE in entry, booked


def send(child: subprocess.Popen, signum: int) -> None:
    if child.returncode is None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(child.pid, signum)


def measure(cfg: dict) -> dict[str, float]:
    free, _ = watch.disk(cfg)
    cpu, mem = watch.load(cfg)
    return {"free_gb": free, "mem": mem, "cpu": cpu}


def supervise(cfg: dict, child: subprocess.Popen, samples: list[dict[str, float]]) -> tuple[int, dict | None]:
    """Wait for the child, measuring every POLL_SECONDS and once at its end.

    Args:
      cfg: the config.
      child: the running command, leading a session of its own.
      samples: the measurements so far; each new one is appended.

    Returns:
      (the child's return code, None); (standstill.HUNG_EXIT, the probe of
      standstill.Clock.report()) once its process tree stood still for
      standstill.HUNG_SECONDS and stop() ended it.
    """
    clock = standstill.Clock(child.pid)
    code = None
    while code is None:
        with contextlib.suppress(subprocess.TimeoutExpired):
            code = child.wait(timeout=POLL_SECONDS)
        samples.append(measure(cfg))
        if code is None and clock.hung() and child.poll() is None:
            probe = clock.report()
            print(f"queue: {standstill.told(probe)}; ending the tree", file=sys.stderr, flush=True)
            return stop(child), probe
    return code, None


def stop(child: subprocess.Popen) -> int:
    """SIGTERM every process of the child's tree (standstill.members()), of
    the sessions its members lead and the descendants those have now,
    SIGKILL the ones still there after standstill.KILL_GRACE_SECONDS and
    those standstill.settle() found during it, again at each pass of the
    SIGKILL grace, a recorded member only while its start time matches; the
    child's process group (send()) when /proc does not show the child. A
    process that leaves the tree and every recorded session between two
    passes (setsid, then its parent dies) escapes; only a subreaper or a
    cgroup per job would hold it.

    Returns:
        standstill.HUNG_EXIT, also when a process outlives SIGKILL by another
        grace (uninterruptible sleep), so hold never waits on it.
    """
    targets = standstill.members(child.pid)
    for signum, repeat in ((signal.SIGTERM, None), (signal.SIGKILL, signal.SIGKILL)):
        living = standstill.signal_all(targets, signum)
        if child.pid not in living:
            send(child, signum)
        targets = standstill.settle(targets | living, child.poll, repeat)
    return standstill.HUNG_EXIT


def keep(row: dict) -> None:
    try:
        nofollow.append(watch.ROOT, watch.HISTORY, history.line(row), 0o600)
    except OSError as error:
        # A full disk refuses the row; the job's exit code must still come through.
        print(f"queue: no history row for {row['id']}: {error.strerror}", file=sys.stderr)


def finished(entry: dict, name: str, hung: dict | None, overridden: bool, booked: dict | None) -> dict:
    """Returns:
        The job record() keeps for entry under its signature name: HUNG
        with standstill's report when hold ended it, OVERRIDE true when
        `queue.py override` started it, history.PREDICTED the footprint
        booked, the margin's prediction, when the grant booked a learned
        one.
    """
    return {"id": f"{entry['id']}-{time.time_ns()}", "kind": entry["kind"], "signature": name, "workdir": entry["workdir"],
            **({} if hung is None else {history.HUNG: hung}), **({OVERRIDE: True} if overridden else {}),
            **({history.PREDICTED: booked} if isinstance(booked, dict) else {})}


def record(job: dict, start: float, code: int, samples: list[dict[str, float]], concurrent: int) -> None:
    if code != NOT_RUN:
        keep(history.row(job, start, time.time(), code, samples, concurrent))


def gated(args: argparse.Namespace, here: str) -> tuple[ModuleType | None, int | None]:
    if args.receipt is None:
        if args.log is not None:
            fail("--log goes with --receipt")
        return None, None
    gates = sibling("gates")
    if args.receipt not in gates.LEVELS[1:] or args.log is None:
        fail(f"--receipt takes one of {', '.join(gates.LEVELS[1:])} and needs --log")
    gates.root(here)
    try:
        return gates, os.open(args.log, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except OSError as error:
        fail(f"cannot write the log {args.log}: {error.strerror}")


def start_tree(gates: ModuleType | None, here: str) -> str | None:
    return None if gates is None else gates.worktree_tree(here)


def keep_receipt(gates: ModuleType | None, args: argparse.Namespace, here: str, before: str | None, code: int) -> None:
    if gates is None or code != 0:
        return
    after = gates.worktree_tree(here)
    if after != before:
        print(f"queue: the command changed the tree from {before} to {after}; no receipt", file=sys.stderr)
        return
    gates.add_receipt(gates.root(here), before, args.receipt, os.path.abspath(args.log))
    print(f"queue: receipt {args.receipt} for tree {before}", file=sys.stderr)


def check_hold(args: argparse.Namespace, cfg: dict) -> None:
    """Args:
        args: the hold arguments; fail() exits on an unknown kind, a command
            that is no light run under a light kind, a task outside the
            register or a missing hotfix row.
        cfg: the watch config.
    """
    if args.kind not in cfg["slot_need_gb"]:
        fail(f"kind {args.kind!r} is not in slot_need_gb of {watch.CONFIG}")
    shown = shlex.join(args.command)
    if args.kind in {watch.LIGHT_KIND, *cfg.get("light_kinds", [])} and not watch.light(shown, os.getcwd()):
        fail(f"{shown} is no light run and the light kind {args.kind} skips every reservation; run `{watch.queue_hold(shown)}`")
    rasci = sibling("rasci")
    if args.task not in rasci.merged(False):
        fail(f"{args.task} is no open task of the kvb-org-rasci register")
    if args.hotfix is not None and HOTFIX + args.hotfix not in rasci.load():
        fail(f"the register has no row {HOTFIX}{args.hotfix}")


@dataclass(frozen=True)
class Holder:
    """Args:
        args: the hold arguments.
        cfg: the config at the hold's start.
        here: the hold's workdir.
        names: aliases() of the command.
        gates: gated() of the hold: the gates module, None without --receipt.
        out: the --log descriptor, None without --receipt.
        caught: the signals caught before the command started.
        running: the started command, once it runs; forward() sends to it.
    """

    args: argparse.Namespace
    cfg: dict
    here: str
    names: tuple[str, ...]
    gates: ModuleType | None
    out: int | None
    caught: list[int]
    running: list[subprocess.Popen]


def need_of(args: argparse.Namespace, cfg: dict, names: tuple[str, ...]) -> float:
    """Returns:
        --need-gb, else the need history learned for names, else
        slot_need_gb of the kind; fail() exits on a negative one.
    """
    signatures, kinds = learned(cfg, time.time())
    need = args.need_gb
    if need is None:
        need = history.need_gb(signatures, kinds, args.kind, names)
    if need is None:
        need = cfg["slot_need_gb"][args.kind]
    if need < 0:
        fail("--need-gb must be 0 or more")
    return need


def armed(forward: Callable[[int, object], None]) -> int:
    """Returns:
        The read end of the signal wakeup pipe, once every forwarded()
        signal calls forward.
    """
    wake, alarm = os.pipe()
    os.set_blocking(alarm, False)
    signal.set_wakeup_fd(alarm, warn_on_full_buffer=False)
    for signum in forwarded():
        signal.signal(signum, forward)
    return wake


def channels_of(out: int | None, entry_id: str) -> tuple[list[int | None], object, str | None]:
    """Returns:
        (the descriptors the command writes to, the copier of outlet() or
        None, the job log's name while a copier writes it, else None); a log
        no copier writes is dropped.
    """
    run, log = job_log(entry_id)
    sinks = (stream_fd(sys.stdout), stream_fd(sys.stderr)) if out is None else (out, out)
    given: list[int | None] = [out, out]
    copier = None
    try:
        given[:], copier = outlet(sinks, log)
    except OSError as error:
        print(f"queue: the command writes to the caller itself, without a job log: {error.strerror}", file=sys.stderr, flush=True)
    if log is None:
        return given, copier, None
    log.close()
    if copier is None:
        drop_log({LOG: run})
        return given, copier, None
    return given, copier, run


def close_given(copier: object, given: list[int | None]) -> None:
    if copier is not None:
        for fd in set(given):
            os.close(fd)


def abandon(copier: object, given: list[int | None], logged: str | None) -> None:
    if copier is not None:
        close_given(copier, given)
        flushed(copier)
    if logged is not None:
        drop_log({LOG: logged})


def spawn(holder: Holder, lock_fd: int, given: list[int | None], copier: object, logged: str | None) -> subprocess.Popen | None:
    """Returns:
        The command started on given in a session of its own, keeping
        lock_fd; None when it cannot start, its log dropped. The copier's
        copies of given close either way.
    """
    command = holder.args.command
    try:
        return subprocess.Popen(command, start_new_session=True, pass_fds=(lock_fd,), stdout=given[0], stderr=given[1])
    except OSError as error:
        if logged is not None:
            drop_log({LOG: logged})
        print(f"queue: cannot start {command[0]}: {error.strerror}", file=sys.stderr)
        return None
    finally:
        close_given(copier, given)


def run_job(holder: Holder, entry: dict, grant: tuple[int, bool, dict | None], lock_fd: int) -> int:
    """Args:
        holder: the hold.
        entry: its granted entry.
        grant: (other active jobs at the grant, whether OVERRIDE started it,
            the footprint the grant booked).
        lock_fd: the hold's lock, which the command keeps.

    Returns:
        The command's exit code, 128+N for signal N, 2 when it cannot start.
    """
    cfg, caught = holder.cfg, holder.caught
    samples = [measure(cfg)]
    before = start_tree(holder.gates, holder.here)
    start_time = time.time()
    given, copier, logged = channels_of(holder.out, entry["id"])
    if caught:
        abandon(copier, given, logged)
        return 128 + caught[0]
    child = spawn(holder, lock_fd, given, copier, logged)
    if child is None:
        return 2
    holder.running.append(child)
    for signum in caught:
        send(child, signum)
    update(entry["id"], child=child.pid, child_start=identity(child.pid), **{LOG: logged})
    code, hung = supervise(cfg, child, samples)
    if copier is not None:
        flushed(copier)
    code = code if code >= 0 else 128 - code
    concurrent, overridden, booked = grant
    job = {**finished(entry, holder.names[0], hung, overridden, booked), "task": entry["task"], **({LOG: logged} if logged is not None else {})}
    record(job, start_time, code, samples, concurrent)
    keep_receipt(holder.gates, holder.args, holder.here, before, code)
    return code


def granted_run(holder: Holder, entry: dict, wake: int, lock_fd: int) -> int:
    try:
        code, concurrent, overridden, booked = wait(holder.cfg, entry["id"], holder.caught, wake)
    except Stale:
        hand_over(entry["id"])
        raise
    if code is not None:
        return code
    if holder.caught:
        return 128 + holder.caught[0]
    return run_job(holder, entry, (concurrent, overridden, booked), lock_fd)


def cmd_hold(args: argparse.Namespace) -> int:
    title = title_of(sys.argv[2:])
    cfg = config()
    check_hold(args, cfg)
    here = workdir()
    gates, out = gated(args, here)
    names = aliases(here, args.command, os.getcwd())
    need = need_of(args, cfg, names)
    council = sibling("council")
    session, _ = council.caller(args.session)
    holder = Holder(args=args, cfg=cfg, here=here, names=names, gates=gates, out=out, caught=[], running=[])

    def forward(signum: int, _frame: object) -> None:
        if holder.running:
            send(holder.running[0], signum)
        else:
            holder.caught.append(signum)

    wake = armed(forward)
    with holding() as (tag, lock_fd):
        entry = enqueue({
            "kind": args.kind, "task": args.task, "need_gb": need, "hotfix": args.hotfix,
            "workdir": here, "session": session, "name": council.live_sessions().get(session) or session,
            "lock": tag, "code": CODE, "pid": os.getpid(), "pid_start": identity(os.getpid()), "child": None,
            "child_start": None, "status": "waiting", "enqueued": time.time(), "granted": None,
            "cmd": shlex.join(args.command), "title": title, ALIASES: list(names), CLAIMS: claims_of(here),
        })
        try:
            return granted_run(holder, entry, wake, lock_fd)
        finally:
            leave(entry["id"])
