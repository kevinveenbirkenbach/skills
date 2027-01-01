from __future__ import annotations

import argparse
import contextlib
import itertools
import os
import resource
import select
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

from kvbq_common import (
    HELD_RAM,
    HELD_STEP,
    LOG_CHUNK,
    NOT_RUN,
    OVERRIDE,
    POLL_SECONDS,
    REVIEW_KIND,
    SETTLE_POLLS,
    SETTLED,
    TARGET,
    TREE_AWAY,
    TREE_RSS,
    TREE_TICKS,
    aimd,
    cores,
    fail,
    history,
    memcap,
    nofollow,
    shortlane,
    sibling,
    standstill,
    watch,
)
from kvbq_decision import keep_target
from kvbq_load import host_ram, tree_memory, tree_ticks
from kvbq_settings import band
from kvbq_signatures import DEPLOY_TARGET
from kvbq_store import log_path, read_store, store, update
from kvbq_widen import widen

EARLY_SECONDS = (0.05, 0.2, 0.5)
UNREAD = {TREE_RSS: 0, TREE_TICKS: 0, TREE_AWAY: False}


def pause(wake: int, spent: float) -> bool:
    """Args:
        wake: a descriptor that a caught signal or a ring makes readable.
        spent: the seconds of this POLL_SECONDS that are over already.

    Returns:
        Whether one of them ended the pause early; wake is emptied then.
    """
    ready = select.select([wake], [], [], min(POLL_SECONDS, max(0.0, POLL_SECONDS - spent)))[0]
    if ready:
        os.read(wake, LOG_CHUNK)
    return bool(ready)


def send(child: subprocess.Popen, signum: int) -> None:
    if child.returncode is None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(child.pid, signum)


def measure(cfg: dict) -> dict[str, float]:
    free, _ = watch.disk(cfg)
    cpu, mem = watch.load(cfg)
    return {"free_gb": free, "mem": mem, "cpu": cpu}


def settles(peaks: list[int], away: bool) -> bool:
    """Args:
        peaks: the tree's resident bytes, one per poll since the start.
        away: a member ever handed work to a daemon (tree_memory()).

    Returns:
        True once the tree's resident peak stood for SETTLE_POLLS polls, so
        ramping() stops reserving the job's share: its RAM is inside the RAM
        used by then. Never for a tree that handed work away or whose
        memory /proc did not show.
    """
    return not away and len(peaks) > SETTLE_POLLS and 0 < max(peaks) == max(peaks[:-SETTLE_POLLS])


def holding_marks(peaks: list[int], away: bool, told: dict) -> dict:
    """Args:
        peaks: as settles() takes them.
        away: as settles() takes it.
        told: the marks the entry carries, {} before its tree settled.

    Returns:
        The marks the entry shall carry: none before settles(), then SETTLED
        for good and as HELD_RAM the peak in percent of the host's RAM, since
        only the job's own hold sees its tree, another sandbox does not
        (freed()). It follows a peak that grows by HELD_STEP points or more,
        and is None once the tree handed work to a daemon, whose RAM no
        tree shows.
    """
    if not told and not settles(peaks, away):
        return told
    taken = None if away else round(100 * max(peaks) / host_ram(), 2)
    kept = told.get(HELD_RAM)
    same = taken is kept if None in (taken, kept) else taken - kept < HELD_STEP
    return told if told and same else {SETTLED: True, HELD_RAM: taken}


def awaited(child: subprocess.Popen, samples: list[dict], start: tuple[float, resource.struct_rusage, bool]) -> int | None:
    """Args:
        child: the running command.
        samples: the measurements so far.
        start: (the monotonic second supervise() began, the usage of this
            process's ended children then, whether a measurement at the
            grant is there to complete).

    Returns:
        followed() of a child that could still prove its command short, else
        watched() of it over POLL_SECONDS.
    """
    begun, before, granted = start
    if granted and time.monotonic() - begun < shortlane.SECONDS:
        return followed(child, samples[-1], before)
    return watched(child, POLL_SECONDS)


def watched(child: subprocess.Popen, seconds: float) -> int | None:
    """Returns:
        The child's return code once it ends within seconds, else None.
    """
    with contextlib.suppress(subprocess.TimeoutExpired):
        return child.wait(timeout=seconds)
    return None


def followed(child: subprocess.Popen, sample: dict, before: resource.struct_rusage) -> int | None:
    """Args:
        child: the running command, young enough to prove its command short
            (requirement 454): its tree is read after each of EARLY_SECONDS
            and then every second, not only once a poll.
        sample: the last measurement, changed in place: the highest TREE_RSS
            and TREE_TICKS read since and whether a member handed work to a
            daemon (TREE_AWAY); counted() adds what a child that ends
            meanwhile took between two readings.
        before: the usage of this process's ended children at its start.

    Returns:
        watched() of the child over POLL_SECONDS.
    """
    spent = 0.0
    for after in itertools.takewhile(lambda moment: moment < POLL_SECONDS, itertools.chain(EARLY_SECONDS, itertools.count(1.0))):
        if (code := watched(child, after - spent)) is not None:
            return counted(sample, before, code)
        spent = after
        held, handed = tree_memory(child.pid)
        noted(sample, held, tree_ticks(child.pid), handed)
    code = watched(child, POLL_SECONDS - spent)
    return None if code is None else counted(sample, before, code)


def noted(sample: dict, held: int, ticks: int, handed: bool) -> None:
    read = {**UNREAD, **sample}
    sample.update({TREE_RSS: max(held, read[TREE_RSS]), TREE_TICKS: max(ticks, read[TREE_TICKS]), TREE_AWAY: handed or read[TREE_AWAY]})


def counted(sample: dict, before: resource.struct_rusage, code: int) -> int:
    """Args:
        sample: as followed() takes it.
        before: as followed() takes it.
        code: the return code of the child that just ended.

    Returns:
        code, once sample holds what the kernel counted for the ended child
        and its descendants: their CPU time as TREE_TICKS and at least the
        peak of their largest process as TREE_RSS; a child whose tree was
        never read stays unmeasured, as nobody knows whether it used a
        daemon.
    """
    if sample.get(TREE_RSS):
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        spent = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
        peak = after.ru_maxrss * 1024 if after.ru_maxrss > before.ru_maxrss else 0
        noted(sample, peak, round(spent * os.sysconf("SC_CLK_TCK")), False)
    return code


class Job(NamedTuple):
    """Args:
        entry_id: the job's entry.
        pinned: the cores it is pinned to.
        root: the folder whose load-history.jsonl gets one cores.line() per
            measurement, the tree's CPU over the measurement's load window
            among it.
        host: the online cores before the holder pinned itself, with which
            every measurement widens the tree's pin toward the max of its
            core span (widen()), None for a fixed pin.
        look: looked() of the hold after each measurement, None without one.
    """

    entry_id: str
    pinned: list[int]
    root: Path
    host: list[int] | None
    look: Callable[[], None] | None = None


@dataclass
class Tree:
    """Args:
        child: the running command, leading a session of its own.
        entry_id: the job's entry.
        peaks: the resident bytes of its process tree at each poll.
        away: whether the tree handed work to a daemon at any poll.
        told: the holding_marks() the entry holds.
    """

    child: subprocess.Popen
    entry_id: str
    peaks: list[int] = field(default_factory=list)
    away: bool = False
    told: dict = field(default_factory=dict)

    def read(self, sample: dict, ticks: int) -> dict:
        """Args:
            sample: the measurement of this poll.
            ticks: tree_ticks() of the child at it.

        Returns:
            The sample with the tree's memory, time and TREE_AWAY.
        """
        held, handed = tree_memory(self.child.pid)
        self.peaks.append(held)
        self.away = self.away or handed
        return {**sample, TREE_RSS: held, TREE_TICKS: ticks, TREE_AWAY: self.away}

    def tell(self) -> None:
        marks = holding_marks(self.peaks, self.away, self.told)
        if marks != self.told:
            update(self.entry_id, **marks)
            self.told = marks


def supervise(cfg: dict, child: subprocess.Popen, samples: list[dict], job: Job, cap: memcap.Cap | None = None) -> tuple[int, dict | None]:
    """
    Args:
      cfg: the config.
      child: the running command, leading a session of its own.
      samples: the measurements so far, the one at the grant completed by
        followed(); each new one is appended, while the child runs with
        its tree's TREE_RSS, TREE_TICKS and TREE_AWAY (tree_memory()) for
        tree_usage().
      job: a Job, or its first four values.
      cap: the hold's memcap.Cap, None for no cap.

    Returns:
      (the child's return code, None); (standstill.HUNG_EXIT, the probe of
      standstill.Clock.report()) once its process tree stood still for
      standstill.HUNG_SECONDS and stop() ended it; (memcap.CAPPED_EXIT,
      None) once the tree's resident bytes passed the cap and capped()
      ended it, cap.hit naming the peak.
    """
    entry_id, pinned, root, host, look = Job(*job)
    clock = standstill.Clock(child.pid)
    code = None
    ticks, at = tree_ticks(child.pid), time.monotonic()
    tree = Tree(child, entry_id)
    start = (at, resource.getrusage(resource.RUSAGE_CHILDREN), bool(samples))
    while code is None:
        code = awaited(child, samples, start)
        mark, jiffies = tree_ticks(child.pid), watch.cpu_times()[0]
        samples.append(measure(cfg))
        now_ticks, now = tree_ticks(child.pid), time.monotonic()
        window = cores.share(now_ticks - mark, watch.cpu_times()[0] - jiffies)
        if code is None:
            samples[-1] = tree.read(samples[-1], now_ticks)
            if cap is not None and breached(cap, tree.peaks[-1]):
                return capped(entry_id, child, cap), None
            tree.tell()
            pinned = widen(cfg, entry_id, child.pid, host, pinned)
            if look is not None:
                look()
        spent = cores.tree_seconds(max(0, now_ticks - ticks)) / max(now - at, 1e-3) / max(1, len(pinned)) * 100
        cores.append(root, cores.line(entry_id, pinned, samples[-1]["cpu"], samples[-1]["mem"], *((spent, window) if code is None else (None, None))))
        ticks, at = now_ticks, now
        if code is None and clock.hung() and child.poll() is None:
            probe = clock.report()
            print(f"queue: {standstill.told(probe)}; ending the tree", file=sys.stderr, flush=True)
            return stop(child), probe
    return code, None


def breached(cap: memcap.Cap, held: int) -> bool:
    """Args:
        cap: the hold's memcap.Cap.
        held: the tree's resident bytes at this poll.

    Returns:
        Whether the tree passed the cap or, for a cap with a floor,
        MemAvailable fell under it (memcap.Cap.starved()).
    """
    return cap.over(held) or cap.starved(None if cap.floor is None else watch.memory()["available"])


def capped(entry_id: str, child: subprocess.Popen, cap: memcap.Cap) -> int:
    """Args:
        entry_id: the held entry; its reason becomes cap.reason(), so list
            shows why the job ends while stop() takes its grace.
        child: the running command; stop() ends its tree.
        cap: the memcap.Cap that hit.

    Returns:
        memcap.CAPPED_EXIT.
    """
    text = cap.reason()
    print(f"queue: {text}", file=sys.stderr, flush=True)
    update(entry_id, reason=text, **{memcap.CAPPED: cap.hit})
    stop(child)
    return memcap.CAPPED_EXIT


def log_capped(run: str | None, cap: memcap.Cap) -> None:
    """Args:
        run: the job log's name, None for a job without a log.
        cap: the hold's memcap.Cap; after a hit its reason() is appended to
            the log, never followed; a failed write leaves the log as is.
    """
    if run is None or cap.hit is None:
        return
    with contextlib.suppress(OSError):
        nofollow.append(watch.ROOT, log_path(run), f"\nqueue: {cap.reason()}\n", 0o600)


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
        `queue.py override` started it, shortlane.LANE true when the lane
        for short jobs did, history.PREDICTED the footprint
        booked, the margin's prediction, when the grant booked a learned
        one, and the entry's subkind, repository, branch and DEPLOY_TARGET
        (signatures.deploy_target()) where it names them, the keys of its learning layers (history.layer_keys()), and
        its enqueue time and agent name, the flow record of requirement 333,
        with the seconds it was parked and its shortlane.command_id().
    """
    named = {key: entry[key] for key in (history.SUBKIND, history.REPOSITORY, history.BRANCH, "enqueued", "name", DEPLOY_TARGET, shortlane.COMMAND, shortlane.PARKED_SECONDS) if entry.get(key)}
    return {"id": f"{entry['id']}-{time.time_ns()}", "kind": entry["kind"], "signature": name, "workdir": entry["workdir"], **named,
            **({} if hung is None else {history.HUNG: hung}), **({OVERRIDE: True} if overridden else {}),
            **({shortlane.LANE: True} if shortlane.LANE in entry else {}),
            **({history.PREDICTED: booked} if isinstance(booked, dict) else {})}


def tree_usage(samples: list[dict], seconds: float, total: int, count: int) -> dict:
    """Args:
        samples: supervise()'s measurements; those taken while the child ran
            carry its tree's TREE_RSS, TREE_TICKS and TREE_AWAY.
        seconds: the run's wall-clock seconds.
        total: the host's RAM in bytes.
        count: the host's cores; hold pinned itself to the job's cores, so
            cores.online() would count only those.

    Returns:
        The history fields of the job's own tree: history.TREE_RSS, the peak
        resident bytes, and history.TREE_CPU_S, the CPU seconds of the last
        poll (a reaped child's time folds into its parent); with the
        TREE_SHARES in percent of the host, the peak RAM and the mean CPU,
        unless a member handed work to a daemon, whose load the tree does
        not hold. {} without a poll while the child ran.
    """
    read = [s for s in samples if TREE_RSS in s]
    if not read:
        return {}
    rss, cpu_s = max(s[TREE_RSS] for s in read), cores.tree_seconds(max(s[TREE_TICKS] for s in read))
    found = {history.TREE_RSS: rss, history.TREE_CPU_S: round(cpu_s, 2)}
    if any(s[TREE_AWAY] for s in read) or rss == 0:
        return found
    shares = {"mem": rss / total * 100, "cpu": cpu_s / max(seconds, 1e-3) / count * 100}
    return {**found, **{history.TREE_SHARES[source]: round(value, 2) for source, value in shares.items()}}


def record(cfg: dict, job: dict, start: float, code: int, samples: list[dict[str, float]], concurrent: int) -> None:
    if code == NOT_RUN or not job["signature"]:
        return
    row = history.row(job, start, time.time(), code, samples, concurrent)
    keep(row)
    if history.under([row]):
        raise_target(cfg)


def raise_target(cfg: dict) -> None:
    """Args:
        cfg: the config; aimd.raised() steps TARGET within its band().
            Taken under the store lock, like aimed(), so no poll's step is
            lost between the read and the write.
    """
    with store():
        keep_target(aimd.raised(watch.read_json(TARGET), band(cfg)))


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


def inside_review() -> bool:
    """Returns:
        Whether this process runs inside a granted review job: the job id
        cores.environment() put in KVB_QUEUE_JOB names an active entry of
        the review kind in the store.
    """
    job = os.environ.get(cores.JOB)
    return job is not None and any(
        e["id"] == job and e["status"] == "active" and e["kind"] == REVIEW_KIND for e in read_store()["entries"]
    )


def passed_through(command: list[str]) -> int:
    """Args:
        command: a lens hold's command, started inside a granted review.

    Returns:
        Its exit code, 128+N for signal N, without an entry of its own: the
        review run already holds the slot and the RAM the lens uses, so a
        second hold would wait behind its parent (requirement 337,
        decision 3).
    """
    try:
        code = subprocess.call(command)
    except OSError as error:
        print(f"queue: cannot start {command[0]}: {error.strerror}; check the command after --", file=sys.stderr)
        return 2
    return code if code >= 0 else 128 - code
