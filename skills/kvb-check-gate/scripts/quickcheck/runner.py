from __future__ import annotations

import multiprocessing
import os
import signal
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from multiprocessing.connection import Connection, wait
from pathlib import Path

from quickcheck import content, documents, markdownlint, tools
from quickcheck.staged import Finding, GitError, NotChecked, Staged, Unchecked, read


@dataclass(frozen=True)
class Check:
    """Args:
        name: the tool the check needs, or what it looks at.
        run: returns the findings, with an Unchecked for what it could not
            judge beside them, or raises NotChecked.
        by_hand: what to do when it gives no answer.
    """

    name: str
    run: Callable
    by_hand: str


@dataclass(frozen=True)
class Job:
    check: Check
    process: multiprocessing.Process
    started: float


GRACE_SECONDS = 1.0
POLL_SECONDS = 0.01
ENDINGS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
BUILT_IN = "run quickcheck.py again with fewer files staged"
CHECKS = (
    Check("conflict", content.conflicts, BUILT_IN),
    Check("package", content.packages, BUILT_IN),
    Check("json", content.json_syntax, BUILT_IN),
    Check("yaml", content.yaml_syntax, BUILT_IN),
    Check("toml", content.toml_syntax, BUILT_IN),
    Check("link", documents.links, BUILT_IN),
    Check("requirement", documents.requirements, BUILT_IN),
    Check("skill-words", documents.skill_words, BUILT_IN),
    Check("quality", tools.quality, tools.by_hand("quality")),
    Check("jscpd", tools.clones, tools.by_hand("jscpd")),
    Check("markdownlint-cli2", markdownlint.check, tools.by_hand("markdownlint-cli2")),
    Check("shellcheck", tools.shellcheck, tools.by_hand("shellcheck")),
    Check("ruff", tools.ruff, tools.by_hand("ruff")),
    Check("budget", tools.budget, tools.by_hand(tools.BUDGET)),
)


def work(check: Check, subject: Staged | tuple[Path, Path], answer: Connection) -> None:
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    os.setsid()
    try:
        answer.send(check.run(subject))
    except GitError as error:
        answer.send(error)
    except NotChecked as error:
        answer.send([Unchecked(error.tool, error.reason, error.next_step)])


def start(check: Check, subject: Staged | tuple[Path, Path]) -> tuple[Connection, Job]:
    answer, sender = multiprocessing.Pipe(duplex=False)
    process = multiprocessing.Process(target=work, args=(check, subject, sender))
    process.start()
    sender.close()
    return answer, Job(check, process, time.monotonic())


def signalled(job: Job, number: int) -> bool:
    """Args:
        number: the signal its processes get, 0 for none.

    Returns:
        Whether one of its processes was there to take it.
    """
    job.process.join(0)
    try:
        os.killpg(job.process.pid, number)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def stop(jobs: Iterable[Job]) -> None:
    """Args:
        jobs: their processes are asked to end first, because quality runs
            its tools in sessions of their own and ends them only then; what
            is left after GRACE_SECONDS is killed. A signal to this program
            waits until then.
    """
    jobs = list(jobs)
    end = time.monotonic() + GRACE_SECONDS
    before = signal.pthread_sigmask(signal.SIG_BLOCK, ENDINGS)
    left = [job for job in jobs if signalled(job, signal.SIGTERM)]
    while left and time.monotonic() < end:
        time.sleep(POLL_SECONDS)
        left = [job for job in left if signalled(job, 0)]
    for job in jobs:
        if not signalled(job, signal.SIGKILL):
            job.process.kill()
        job.process.join()
    signal.pthread_sigmask(signal.SIG_SETMASK, before)


def received(answer: Connection, check: Check) -> list[Finding | Unchecked] | Staged:
    try:
        result = answer.recv()
    except EOFError:
        return [Unchecked(check.name, "ended without an answer, its error is above", check.by_hand)]
    if isinstance(result, GitError):
        raise result
    return result


def read_index(root: Path, scratch: Path, end: float) -> Staged | Unchecked:
    """Args:
        root: the top folder of the work tree.
        scratch: an empty folder.
        end: the time.monotonic() at which git is killed with every filter
            and fetch it waits for.
    """
    reading = Check("git", read, "run git diff --cached and git checkout-index --all --prefix=<empty folder>/ to see what takes so long")
    answer, job = start(reading, (root, scratch))
    try:
        if not answer.poll(max(0.0, end - time.monotonic())):
            return out_of_time([job], [])[0]
        result = received(answer, reading)
    finally:
        stop([job])
    return result[0] if isinstance(result, list) else result


def out_of_time(jobs: Iterable[Job], waiting: list[Check]) -> list[Unchecked]:
    now = time.monotonic()
    late = [Unchecked(job.check.name, f"no answer after {now - job.started:.0f} seconds", job.check.by_hand) for job in jobs]
    return late + [Unchecked(check.name, "never started, the checks before it used up the time", check.by_hand) for check in waiting]


def run_all(checks: tuple[Check, ...], staged: Staged, at_once: int, end: float) -> tuple[list[Finding], list[Unchecked]]:
    """Args:
        at_once: how many checks run side by side.
        end: the time.monotonic() at which every check still running is
            killed with the processes it started and counts as unchecked.
    """
    waiting = list(checks)
    jobs: dict[Connection, Job] = {}
    rows: set[Finding | Unchecked] = set()
    try:
        while waiting or jobs:
            while waiting and len(jobs) < at_once:
                answer, job = start(waiting.pop(0), staged)
                jobs[answer] = job
            ready = wait(list(jobs), max(0.0, end - time.monotonic()))
            if not ready:
                rows.update(out_of_time(jobs.values(), waiting))
                break
            for answer in ready:
                rows.update(received(answer, jobs[answer].check))
                stop([jobs.pop(answer)])
                answer.close()
    finally:
        stop(jobs.values())
    findings = {row for row in rows if isinstance(row, Finding)}
    return sorted(findings), sorted(rows - findings)
