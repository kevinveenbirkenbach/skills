from __future__ import annotations

import multiprocessing
import os
import signal
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from multiprocessing.connection import Connection, wait
from pathlib import Path

from quickcheck import content, documents, tools
from quickcheck.staged import Finding, GitError, NotChecked, Staged, read


@dataclass(frozen=True)
class Check:
    """Args:
        name: the tool the check needs, or what it looks at.
        run: returns the findings, or raises NotChecked.
        install: the command that installs the tool.
    """

    name: str
    run: Callable
    install: str


@dataclass(frozen=True, order=True)
class Unchecked:
    tool: str
    reason: str
    install: str


@dataclass(frozen=True)
class Job:
    check: Check
    process: multiprocessing.Process
    started: float


BUILT_IN = "nothing to install: run quickcheck.py again"
CHECKS = (
    Check("conflict", content.conflicts, BUILT_IN),
    Check("package", content.packages, BUILT_IN),
    Check("json", content.json_syntax, BUILT_IN),
    Check("yaml", content.yaml_syntax, content.YAML_INSTALL),
    Check("toml", content.toml_syntax, BUILT_IN),
    Check("link", documents.links, BUILT_IN),
    Check("requirement", documents.requirements, BUILT_IN),
    Check("skill-words", documents.skill_words, BUILT_IN),
    Check("quality", tools.quality, tools.INSTALL["quality"]),
    Check("jscpd", tools.clones, tools.INSTALL["jscpd"]),
    Check("markdownlint-cli2", tools.markdownlint, tools.INSTALL["markdownlint-cli2"]),
    Check("shellcheck", tools.shellcheck, tools.INSTALL["shellcheck"]),
    Check("ruff", tools.ruff, tools.INSTALL["ruff"]),
    Check("budget", tools.budget, BUILT_IN),
)


def work(check: Check, subject: Staged | tuple[Path, Path], answer: Connection) -> None:
    os.setsid()
    try:
        answer.send(check.run(subject))
    except GitError as error:
        answer.send(error)
    except NotChecked as error:
        answer.send(Unchecked(error.tool, error.reason, error.install))


def start(check: Check, subject: Staged | tuple[Path, Path]) -> tuple[Connection, Job]:
    answer, sender = multiprocessing.Pipe(duplex=False)
    process = multiprocessing.Process(target=work, args=(check, subject, sender))
    process.start()
    sender.close()
    return answer, Job(check, process, time.monotonic())


def stop(job: Job) -> None:
    try:
        os.killpg(job.process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        job.process.kill()
    job.process.join()


def received(answer: Connection, check: Check) -> list[Finding] | Staged | Unchecked | GitError:
    try:
        return answer.recv()
    except EOFError:
        return Unchecked(check.name, "ended without an answer, its error is above", check.install)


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
        stop(job)
    if isinstance(result, GitError):
        raise result
    return result


def out_of_time(jobs: Iterable[Job], waiting: list[Check]) -> list[Unchecked]:
    now = time.monotonic()
    late = [Unchecked(job.check.name, f"no answer after {now - job.started:.0f} seconds", job.check.install) for job in jobs]
    return late + [Unchecked(check.name, "never started, the checks before it used up the time", check.install) for check in waiting]


def run_all(checks: tuple[Check, ...], staged: Staged, at_once: int, end: float) -> tuple[list[Finding], list[Unchecked]]:
    """Args:
        at_once: how many checks run side by side.
        end: the time.monotonic() at which every check still running is
            killed with the processes it started and counts as unchecked.
    """
    waiting = list(checks)
    jobs: dict[Connection, Job] = {}
    findings: set[Finding] = set()
    unchecked: list[Unchecked] = []
    try:
        while waiting or jobs:
            while waiting and len(jobs) < at_once:
                answer, job = start(waiting.pop(0), staged)
                jobs[answer] = job
            ready = wait(list(jobs), max(0.0, end - time.monotonic()))
            if not ready:
                unchecked += out_of_time(jobs.values(), waiting)
                break
            for answer in ready:
                result = received(answer, jobs[answer].check)
                if isinstance(result, Unchecked):
                    unchecked.append(result)
                else:
                    findings.update(result)
                stop(jobs.pop(answer))
                answer.close()
    finally:
        for job in jobs.values():
            stop(job)
    return sorted(findings), sorted(unchecked)
