"""One run of medusa: on which processors, how it is stopped, and whether it reached its end."""

from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

from scanbase import LITERALS, SCRATCH, TRIVYDB, Incomplete, Stopped, imported, plural

CORE_SHARE = 0.85
SCAN_NICE = 10
CPUINFO = Path("/proc/cpuinfo")
KNOB = "MEDUSA_SCANNER_TIMEOUT"
CEILING = 86400
TIMED = re.compile(r"scanner error\(s\)/timeout\(s\) during scan")
FAULT = re.compile(rf"{TIMED.pattern}|could not be read and were skipped")
RERUN = "rerun once the host is idle"
CAPPED = (
    "a scanner crashed or hit medusa's fixed {cap} s cap (medusa counts both together): rerun when idle; "
    f"if it repeats, give medusa the {KNOB} knob"
)
ERRED = "scanner error (no scanner reached the {cap} s cap): rerun when idle"
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
SKIP = re.compile(r"Skipped .+ exceeds .+ limit")


def physical_cores(cpuinfo: str) -> int:
    """Returns:
        The distinct physical id and core id pairs cpuinfo lists, else the
        logical CPU count.
    """
    pairs, socket = set(), ""
    for line in cpuinfo.splitlines():
        key, _, value = line.partition(":")
        if key.strip() == "physical id":
            socket = value.strip()
        elif key.strip() == "core id":
            pairs.add((socket, value.strip()))
    return len(pairs) or os.cpu_count() or 1


def scan_workers(cores: int) -> int:
    """Returns:
        CORE_SHARE of the cores rounded down, at least one core left free and
        at least one worker.
    """
    return max(1, min(int(cores * CORE_SHARE), cores - 1))


def host_workers() -> int:
    try:
        cpuinfo = CPUINFO.read_text(encoding="utf-8", errors="replace")
    except OSError:
        cpuinfo = ""
    return scan_workers(physical_cores(cpuinfo))


def capped(folder: Path) -> int | None:
    """Returns:
        the plain number medusa's core/parallel.py assigns PER_SCANNER_TIMEOUT, its
        fixed cap that ignores KNOB, else None.
    """
    read = imported("kvb_security_literals", LITERALS).assigned
    try:
        return read(folder / "core" / "parallel.py", {"PER_SCANNER_TIMEOUT": int})["PER_SCANNER_TIMEOUT"]
    except (OSError, SyntaxError, ValueError, TypeError):
        return None


def advice(short: str, cap: int | None, lasted: float) -> str:
    """Returns:
        what to do about the FAULT or shortfall short of a run that lasted these
        seconds under medusa's fixed cap: CAPPED, ERRED or RERUN.
    """
    if cap is None or not TIMED.search(short):
        return RERUN
    return (CAPPED if lasted >= cap else ERRED).format(cap=cap)


def halt(group: list[int], handled: Iterable[int]) -> None:
    """Args:
        group: process group ids to kill with SIGKILL.
        handled: signals set to SIG_IGN before the kill.
    """
    for number in handled:
        signal.signal(number, signal.SIG_IGN)
    for pid in group:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(pid, signal.SIGKILL)


def shared_cpus() -> set[int]:
    """Returns:
        The CPUs medusa and every process it forks may use: scan_workers() of
        this process's CPUs, the lowest ones, so the scan's scanners, which fork
        their own pools, stay inside the queue's 85 % share (17 of 20 threads).
    """
    allowed = sorted(os.sched_getaffinity(0))
    return set(allowed[:scan_workers(len(allowed))])


def confined() -> Callable[[], None]:
    """Returns:
        the preexec_fn that pins medusa to shared_cpus(), inherited by every
        child, and kills it when this process dies (deathsig() of trivydb.py).
    """
    cpus, killed = shared_cpus(), imported("kvb_security_trivydb", TRIVYDB).deathsig()

    def start() -> None:
        os.sched_setaffinity(0, cpus)
        os.nice(SCAN_NICE)
        if killed:
            killed()

    return start


@contextlib.contextmanager
def stoppable(group: list[int]) -> Iterator[list[int]]:
    """Args:
        group: the process groups halt() ends on a stop, filled while the
            block runs.

    Yields:
        The STOPS signals the caller does not ignore. The first of them raises
        Stopped while the block runs, which ends a subprocess.run() and its
        child, and the others are ignored. What the block blocks of them comes
        through once their own handlers are back.
    """
    previous = {number: signal.getsignal(number) for number in STOPS}
    previous = {number: handler for number, handler in previous.items() if handler not in (signal.SIG_IGN, None)}

    def stop(number: int, frame: object) -> None:
        halt(group, previous)
        raise Stopped(number)

    for number in previous:
        signal.signal(number, stop)
    try:
        yield list(previous)
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
        signal.pthread_sigmask(signal.SIG_UNBLOCK, previous)


@contextlib.contextmanager
def scratched() -> Iterator[Path]:
    """Yields:
        The folder of one scan, gone once the block ends or a stop
        (stoppable()) ends it, in whatever phase; the folders of killed scans
        go first (clear_ended() of scratch.py).
    """
    scratch = imported("kvb_security_scratch", SCRATCH)
    scratch.clear_ended()
    with stoppable([]) as handled:
        signal.pthread_sigmask(signal.SIG_BLOCK, handled)
        folder, end = scratch.claimed()
        try:
            signal.pthread_sigmask(signal.SIG_UNBLOCK, handled)
            yield Path(folder.name)
        finally:
            signal.pthread_sigmask(signal.SIG_BLOCK, handled)
            folder.cleanup()
            os.close(end)


def medusa_run(command: list[str], work: Path, env: dict[str, str], deadline: int) -> tuple[int, str, float]:
    """Returns:
        medusa's exit code, stdout and seconds. medusa runs in its own process
        group, dies with this process (confined()) and its group is killed
        past deadline seconds (Incomplete), on a stop (stoppable()) or on any
        other exception.
    """
    group: list[int] = []
    start = time.monotonic()
    try:
        with stoppable(group) as handled, subprocess.Popen(
            command, cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env,
            start_new_session=True, preexec_fn=confined(),  # noqa: PLW1509
        ) as process:
            group.append(process.pid)
            try:
                out, _ = process.communicate(timeout=deadline)
            except BaseException:
                halt(group, handled)
                raise
    except subprocess.TimeoutExpired:
        raise Incomplete(
            f"medusa ran past its {deadline} s --deadline: rerun it in the background with --deadline raised, up to {CEILING}"
        ) from None
    return process.returncode, out.decode(errors="replace"), time.monotonic() - start


def uncovered(said: list[str], summary: dict, sizes: dict[str, tuple[int, int, int]]) -> str | None:
    """Returns:
        why medusa never covers the scanned files: its SKIP line, or the count
        it took up when it is not every scanned one, else None.
    """
    for line in said:
        if SKIP.search(line):
            return line
    if summary["files_scanned"] != len(sizes):
        return f"medusa took up {summary['files_scanned']} of {plural(len(sizes), 'file')} its rules take up"
    return None


def cut(code: int, said: list[str], summary: dict, sizes: dict[str, tuple[int, int, int]]) -> str | None:
    """Returns:
        why this run fell short: a non-zero exit, its FAULT line or fewer
        `lines_scanned` than the scanned files hold, else None.
    """
    if code:
        return f"medusa exit {code}"
    for line in said:
        if FAULT.search(line):
            return line
    expected = sum(counted for _, counted, _ in sizes.values())
    if summary["lines_scanned"] != expected:
        return f"medusa counted {summary['lines_scanned']} of {expected} lines"
    return None
