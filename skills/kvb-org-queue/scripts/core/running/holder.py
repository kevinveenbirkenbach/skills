from __future__ import annotations

import argparse
import functools
import math
import os
import re
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType

from kvbq_block import title_of
from kvbq_bond import Bond, bound, kept_run, looked, parted
from kvbq_common import (
    AFFINITY,
    ALIASES,
    CAP_RAM,
    CLAIMS,
    CODE,
    HOTFIX,
    LESSON_LAG,
    LOG,
    PARENT,
    REVIEW_FLOOR,
    REVIEW_KIND,
    SEED,
    STAYS,
    Stale,
    cores,
    fail,
    failsafe,
    history,
    hubrows,
    memcap,
    shortlane,
    sibling,
    signing,
    strategies,
    watch,
)
from kvbq_forecast import foretold
from kvbq_granted import grant_marks
from kvbq_heat import heat
from kvbq_hold import (
    Job,
    finished,
    gated,
    inside_review,
    keep_receipt,
    log_capped,
    measure,
    passed_through,
    record,
    send,
    start_tree,
    supervise,
    tree_usage,
)
from kvbq_joblog import flushed, forwarded, job_log, outlet, stream_fd
from kvbq_learning import learned
from kvbq_load import host_ram
from kvbq_overrides import layer_of
from kvbq_poll import Listening, wait
from kvbq_results import concluded
from kvbq_settings import config, fresh
from kvbq_signatures import (
    aliases,
    branch,
    claims_for,
    niced,
    origin,
    repository,
    target_field,
    workdir,
)
from kvbq_store import (
    drop_log,
    enqueue,
    hand_over,
    handed_down,
    holding,
    identity,
    leave,
    update,
)
from kvbq_turns import belled
from kvbq_widen import ceiling

REVIEW_RUN = "review.py run"
REVIEW_PROGRAM = re.compile(r"(?:^|/)kvb-code-review/scripts/review\.py$")


def refuse_review(command: list[str]) -> None:
    """Args:
        command: the command as held.

    Raises:
        SystemExit: 2 before the wait when it is `review.py run` of
            kvb-code-review, which takes a hold of its own and would refuse
            to start inside this one.
    """
    words = signing.command_words(command, watch)
    if history.signature(words) != REVIEW_RUN or not any(REVIEW_PROGRAM.search(word) for word in words):
        return
    task = "" if any(word.split("=")[0] == "--task" for word in words) else " and pass it --task <register task>"
    fail(f"{REVIEW_RUN} takes its own hold and refuses to run inside this one; start it without queue.py hold{task}")


def check_hold(args: argparse.Namespace, cfg: dict, row: str | None, names: tuple[str, ...]) -> None:
    """Args:
        args: the hold arguments; fail() exits on an unknown kind, a command
            that is no light run under a light kind (a row's: neither
            watch.light() nor hubrows.approval_steps() accepts it, named by
            its alias alone), a task outside the register, a missing hotfix
            row or --cpus outside 1 to the online cores.
        cfg: the watch config.
        row: hubrows.command() of the hold.
        names: its aliases.
    """
    if args.kind not in cfg["slot_need_gb"]:
        fail(f"kind {args.kind!r} is not in slot_need_gb of {watch.CONFIG}")
    if args.cpus is not None and not 1 <= args.cpus <= len(cores.online()):
        fail(f"--cpus is 1 to {len(cores.online())}, the online cores")
    text = shlex.join(args.command) if row is None else row
    if args.kind in hubrows.light_kinds(cfg, watch.LIGHT_KIND) and not (watch.light(text, os.getcwd()) or row is not None and hubrows.approval_steps(row, watch)):
        fail(f"{text} is no light run and the light kind {args.kind} skips every reservation; run `{watch.queue_hold(text)}`" if row is None else
             f"row {next(iter(names), 'without a step')} is no light run and the light kind {args.kind} skips every reservation; add it with a heavy --kind")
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
        cap: the memory cap of --max-gb (memcap.Cap).
        bond: what ties the job to its session.
        logs: the name of the job's log, once it has one.
    """

    args: argparse.Namespace
    cfg: dict
    here: str
    names: tuple[str, ...]
    gates: ModuleType | None
    out: int | None
    caught: list[int]
    running: list[subprocess.Popen]
    cap: memcap.Cap
    bond: Bond
    logs: list[str]

    def look(self, entry_id: str) -> None:
        looked(self.bond, entry_id, self.running, self.caught)


def hold_need(args: argparse.Namespace, cfg: dict, names: tuple[str, ...]) -> float:
    """Args:
        args: the hold arguments.
        cfg: the watch config.
        names: aliases() of the command.

    Returns:
        --need-gb, else the need history learned for names, else
        hubrows.learned_gb() or slot_need_gb of the kind; fail() exits on a
        negative one.
    """
    signatures, kinds = learned(cfg, time.time(), LESSON_LAG)
    need = args.need_gb
    if need is None:
        need = history.need_gb(signatures, kinds, args.kind, names)
    if need is None:
        need = hubrows.learned_gb(args.kind, kinds)
    if need is None:
        need = cfg["slot_need_gb"][args.kind]
    if need < 0:
        fail("--need-gb must be 0 or more")
    if (refused := memcap.problem(args.max_gb)) is not None:
        fail(refused)
    if args.seed_gb is not None and not args.seed_gb > 0:
        fail("--seed-gb must be more than 0")
    return need


def ram_bounds(seed_gb: float | None, max_gb: float | None) -> dict[str, float]:
    """Args:
        seed_gb: --seed-gb of the hold, None without it.
        max_gb: its --max-gb, None without it.

    Returns:
        {SEED: --seed-gb, CAP_RAM: --max-gb} as percentage points of
        MemTotal, each only when given.
    """
    return {key: 100 * gb * memcap.GB / host_ram() for key, gb in ((SEED, seed_gb), (CAP_RAM, max_gb)) if gb is not None}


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


def channels_of(out: int | None, entry_id: str, cap: int, bond: Bond) -> tuple[list[int | None], object, str | None]:
    """Returns:
        (the descriptors the command writes to, the copier of outlet() or
        None, the job log's name while a copier writes it, else None); a log
        no copier writes is dropped. The log keeps at most cap bytes
        (policy.log_cap_mb).
    """
    run, log = job_log(entry_id, cap)
    sinks = (stream_fd(sys.stdout), stream_fd(sys.stderr)) if out is None else (out, out)
    given: list[int | None] = [out, out]
    copier = None
    try:
        given[:], copier = outlet(sinks, log, bond.left if bond.stays is None else None)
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


def spawn(holder: Holder, place: tuple[int, str, list[int], int], given: list[int | None], copier: object,
          logged: str | None) -> subprocess.Popen | None:
    """Args:
        holder: the hold.
        place: (the hold's lock, which the command keeps, the entry id, the
            cores granted_cores() gave it, pinned with cores.pin(), the
            worker count of cores.environment(), ceiling() of the entry).
        given: the descriptors the command writes to.
        copier: the copier of outlet() or None.
        logged: the job log's name, else None.

    Returns:
        The command started on given in a session of its own under the
        held_nice of heat() (niced()) and cores.environment(); None when it
        cannot start, its log dropped. The copier's copies of given close
        either way.
    """
    lock_fd, entry_id, pinned, workers = place
    command = holder.args.command
    try:
        cores.pin(pinned)
        return subprocess.Popen(
            niced(command, heat(holder.cfg)["held_nice"]), start_new_session=True, pass_fds=(lock_fd,), stdout=given[0], stderr=given[1],
            env=cores.environment(workers, entry_id),
        )
    except OSError as error:
        if logged is not None:
            drop_log({LOG: logged})
        print(f"queue: cannot start {command[0]}: {error.strerror}", file=sys.stderr)
        return None
    finally:
        close_given(copier, given)


def run_job(holder: Holder, entry: dict, grant: tuple[int, bool, dict | None, list[int]], lock_fd: int) -> int:
    """Args:
        holder: the hold.
        entry: its granted entry; one with shortlane.LANE stays on the core
            it names, with one worker.
        grant: (other active jobs at the grant, whether OVERRIDE started it,
            the footprint the grant booked, the cores it gave).
        lock_fd: the hold's lock, which the command keeps.

    Returns:
        The command's exit code, 128+N for signal N, 2 when it cannot start.
    """
    cfg, caught = holder.cfg, holder.caught
    samples = [measure(cfg)]
    before = start_tree(holder.gates, holder.here)
    start_time = time.time()
    given, copier, logged = channels_of(holder.out, entry["id"], strategies.policy(fresh(cfg))["log_cap_mb"] * 1024 * 1024, holder.bond)
    holder.logs[:] = [logged] if logged is not None else []
    if caught:
        abandon(copier, given, logged)
        return 128 + caught[0]
    pinned, host = grant[3], None if shortlane.LANE in entry else cores.online()
    child = spawn(holder, (lock_fd, entry["id"], pinned, len(pinned) if host is None else ceiling(cfg, entry, host)), given, copier, logged)
    if child is None:
        return 2
    holder.running.append(child)
    for signum in caught:
        send(child, signum)
    update(entry["id"], child=child.pid, child_start=identity(child.pid), **{LOG: logged})
    try:
        code, hung = supervise(cfg, child, samples, Job(entry["id"], pinned, watch.ROOT, host, functools.partial(holder.look, entry["id"])), holder.cap)
    except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a failed supervision must still wait for the child
        failsafe.told(error, "the job's supervision failed; the entry stays until the command ends")
        code, hung = child.wait(), None
    if copier is not None:
        flushed(copier)
    log_capped(logged, holder.cap)
    code = code if code >= 0 else 128 - code
    kept_row(holder, entry, grant, (start_time, code, samples, hung, logged))
    keep_receipt(holder.gates, holder.args, holder.here, before, code)
    return code


def kept_row(holder: Holder, entry: dict, grant: tuple[int, bool, dict | None, list[int]], run: tuple) -> None:
    """Args:
        holder: the hold.
        entry: its finished entry.
        grant: as run_job() got it.
        run: (start epoch seconds, exit code, samples, standstill's probe
            or None, the job log's name or None) of the command; record()
            keeps its row with tree_usage(), its learning layer
            (layer_of(), of any lesson the council has, so the job holds its
            slot for no learning) and memcap.CAPPED when the cap hit; a
            failed row is told, never raised, so the exit code comes through.
    """
    start, code, samples, hung, logged = run
    concurrent, overridden, booked, _ = grant
    cfg = holder.cfg
    try:
        layer = layer_of(entry, learned(cfg, time.time(), math.inf)[1])
        job = {**finished(entry, next(iter(holder.names), ""), hung, overridden, booked), "task": entry["task"], **({LOG: logged} if logged is not None else {}),
               **tree_usage(samples, time.time() - start, host_ram(), len(watch.core_times())), **({history.LAYER: layer["layer"]} if layer else {}),
               **({memcap.CAPPED: holder.cap.hit} if holder.cap.hit else {})}
        record(fresh(cfg), job, start, code, samples, concurrent)
    except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a failed history row must not hide the job's exit code
        failsafe.told(error, "the job's history row failed; its exit code still comes through")


def granted_run(holder: Holder, entry: dict, wake: int, lock_fd: int, unsaid: bool) -> int:
    """Args:
        holder: the hold.
        entry: its queued entry.
        wake: the read end of the signal wakeup pipe.
        lock_fd: the hold's lock, which the command keeps.
        unsaid: whether foretold() of the entry said nothing.
    """
    try:
        code, concurrent, overridden, booked, pinned = wait(holder.cfg, entry["id"], Listening(holder.caught, wake, functools.partial(holder.look, entry["id"])), unsaid)
    except Stale:
        hand_over(entry["id"])
        raise
    if code is not None:
        return code
    holder.look(entry["id"])
    if holder.caught:
        return 128 + holder.caught[0]
    return run_job(holder, {**entry, **grant_marks(entry["id"])}, (concurrent, overridden, booked, pinned), lock_fd)


def split_kind(text: str) -> tuple[str, str | None]:
    """Returns:
        (the kind, `<kind>/<sub>` or None) of a --kind value; fail() on a
        subkind history.SUBKIND_NAME does not match.
    """
    kind, _, sub = text.partition("/")
    if not sub:
        return kind, None
    if not history.SUBKIND_NAME.fullmatch(sub):
        fail(f"--kind {text!r}: the subkind after / is lower case letters, digits, _ and -")
    return kind, text


def teach(holder: Holder) -> None:
    """Args:
        holder: a hold whose entry left the queue: the run that ended is
            learned now for every waiting hold (learned()), so neither its
            slot nor a waiting one's poll pays for it; a command that never
            ran has nothing to teach. No command is left to forward a signal
            to, so each forwarded() one ends the hold itself again.
    """
    if not holder.running:
        return
    for signum in forwarded():
        signal.signal(signum, signal.SIG_DFL)
    try:
        learned(fresh(holder.cfg), time.time(), 0)
    except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a failed lesson must not hide the job's exit code
        failsafe.told(error, "the job's run was not learned; the next poll learns it")


def asked_fields(args: argparse.Namespace, here: str, names: tuple[str, ...], row: str | None) -> dict:
    """Args:
        args: the hold's arguments, the kind split.
        here: workdir().
        names: the aliases of the command.
        row: hubrows.command() of it, None for a job that is no row of the
            hub.

    Returns:
        The fields of the hold's entry its command line and its worktree
        settle.
    """
    line = shlex.join(args.command)
    return {
        "kind": args.kind, "task": args.task, "hotfix": args.hotfix, "workdir": here, "cmd": line, ALIASES: list(names),
        shortlane.COMMAND: shortlane.command_id(next(iter(names), None), line if row is None else row, os.getcwd(), here), CLAIMS: claims_for(here, line),
        cores.CPUS: args.cpus, history.REPOSITORY: (origin if args.kind == REVIEW_KIND else repository)(here), history.BRANCH: branch(here),
        **({hubrows.ROW: True} if row is not None else {}), **ram_bounds(args.seed_gb, args.max_gb), **target_field(args.command),
    }


def cmd_hold(args: argparse.Namespace) -> int:
    title, called = title_of(sys.argv[2:]), time.time()
    refuse_review(args.command)
    cfg = config()
    args.kind, explicit = split_kind(args.kind)
    if args.kind == REVIEW_KIND and inside_review():
        return passed_through(args.command)
    here = workdir()
    row = hubrows.command(args.command)
    names = aliases(here, args.command, os.getcwd()) if row is None else signing.row_aliases(repository(here), row, watch, history)
    check_hold(args, cfg, row, names)
    gates, out = gated(args, here)
    need = hold_need(args, cfg, names)
    council = sibling("council")
    session, _ = council.caller(args.session)
    bond, asked = bound(args.command, session), os.getpid()
    if (ended := parted(bond, armed)) is not None:
        return ended
    holder = Holder(args=args, cfg=cfg, here=here, names=names, gates=gates, out=out, caught=[], running=[], cap=memcap.Cap(args.max_gb, REVIEW_FLOOR if args.kind == REVIEW_KIND else None), bond=bond, logs=[])

    def forward(signum: int, _frame: object) -> None:
        if holder.running:
            send(holder.running[0], signum)
        else:
            holder.caught.append(signum)

    wake = armed(forward)
    fields = {
        **asked_fields(args, here, names, row), "need_gb": need, "session": session, "name": council.live_sessions().get(session) or session,
        "code": CODE, "pid": os.getpid(), "pid_start": identity(os.getpid()), "child": None,
        "child_start": None, "status": "waiting", "enqueued": called, "granted": None, "title": title, AFFINITY: cores.online(),
        history.SUBKIND: explicit or history.subkind(args.kind, shlex.join(args.command)), STAYS: bond.stays, PARENT: bond.session,
        **({hubrows.STATED: need} if row is not None and args.need_gb is not None else {}),
    }
    return kept_run(bond, functools.partial(entered, holder, fields, wake, asked))


def entered(holder: Holder, fields: dict, wake: int, asked: int) -> int:
    """Args:
        holder: the hold.
        fields: of its entry, but for the lock.
        wake: the read end of the signal wakeup pipe.
        asked: the pid of the hold before its keeper parted from it.

    Returns:
        The exit code of the hold once its job ended or left the queue; the
        result waits in the store when nobody is left to take it.
    """
    handed_down(asked)
    with holding() as (tag, lock_fd), belled(tag, wake) as bell:
        fields = {**fields, "lock": tag}
        unsaid = not foretold(holder.cfg, fields)
        entry = enqueue(fields)
        try:
            code = granted_run(holder, entry, bell, lock_fd, unsaid)
            if holder.bond.gone():
                concluded(entry, code, next(iter(holder.logs), None))
        finally:
            leave(entry["id"])
        teach(holder)
        return code
