from __future__ import annotations

import multiprocessing
import os
import signal
import time
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection, wait

from quickcheck import content, documents, tools
from quickcheck.staged import Finding, NotChecked, Staged


@dataclass(frozen=True)
class Check:
    """Args:
        name: the tool the check needs, or what it looks at.
        run: returns the findings, or raises NotChecked.
        install: the command that installs the tool.
    """

    name: str
    run: Callable[[Staged], list[Finding]]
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
    deadline: float


BUILT_IN = "nothing to install: run quickcheck.py again"
CHECKS = (
    Check("quality", tools.quality, tools.INSTALL["quality"]),
    Check("jscpd", tools.clones, tools.INSTALL["jscpd"]),
    Check("markdownlint-cli2", tools.markdownlint, tools.INSTALL["markdownlint-cli2"]),
    Check("shellcheck", tools.shellcheck, tools.INSTALL["shellcheck"]),
    Check("ruff", tools.ruff, tools.INSTALL["ruff"]),
    Check("budget", tools.budget, BUILT_IN),
    Check("conflict", content.conflicts, BUILT_IN),
    Check("package", content.packages, BUILT_IN),
    Check("json", content.json_syntax, BUILT_IN),
    Check("yaml", content.yaml_syntax, content.YAML_INSTALL),
    Check("toml", content.toml_syntax, BUILT_IN),
    Check("link", documents.links, BUILT_IN),
    Check("requirement", documents.requirements, BUILT_IN),
    Check("skill-words", documents.skill_words, BUILT_IN),
)


def work(check: Check, staged: Staged, answer: Connection) -> None:
    os.setsid()
    try:
        answer.send(check.run(staged))
    except NotChecked as error:
        answer.send(Unchecked(error.tool, error.reason, error.install))


def start(check: Check, staged: Staged, seconds: float) -> tuple[Connection, Job]:
    answer, sender = multiprocessing.Pipe(duplex=False)
    process = multiprocessing.Process(target=work, args=(check, staged, sender))
    process.start()
    sender.close()
    return answer, Job(check, process, time.monotonic() + seconds)


def stop(job: Job) -> None:
    try:
        os.killpg(job.process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        job.process.kill()
    job.process.join()


def received(answer: Connection, check: Check) -> list[Finding] | Unchecked:
    try:
        return answer.recv()
    except EOFError:
        return Unchecked(check.name, "ended without an answer, its error is above", check.install)


def run_all(checks: tuple[Check, ...], staged: Staged, at_once: int, seconds: float) -> tuple[list[Finding], list[Unchecked]]:
    """Args:
        at_once: how many checks run side by side.
        seconds: what each check gets from its own start; then it is killed
            with every process it started and counts as unchecked.
    """
    waiting = list(checks)
    jobs: dict[Connection, Job] = {}
    answers: list[list[Finding] | Unchecked] = []
    try:
        while waiting or jobs:
            while waiting and len(jobs) < at_once:
                answer, job = start(waiting.pop(0), staged, seconds)
                jobs[answer] = job
            ready = wait(list(jobs), max(0.0, min(job.deadline for job in jobs.values()) - time.monotonic()))
            late = [answer for answer, job in jobs.items() if answer not in ready and job.deadline <= time.monotonic()]
            for answer in ready:
                answers.append(received(answer, jobs[answer].check))
            for answer in late:
                answers.append(Unchecked(jobs[answer].check.name, f"no answer within {seconds:g} seconds", jobs[answer].check.install))
            for answer in (*ready, *late):
                stop(jobs.pop(answer))
                answer.close()
    finally:
        for job in jobs.values():
            stop(job)
    findings = sorted({finding for answer in answers if isinstance(answer, list) for finding in answer})
    return findings, sorted(answer for answer in answers if isinstance(answer, Unchecked))
