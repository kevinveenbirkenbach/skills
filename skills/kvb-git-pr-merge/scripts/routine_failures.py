"""Where a red job failed, and whether its pull request caused it (requirement 433)."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, NamedTuple

from routine_text import TRACK, one_line, squeezed

if TYPE_CHECKING:
    from routine_github import Check
    from routine_proof import Match

CI = TRACK.CI
RUNNER_GONE = re.compile(r"lost communication with the server|received a shutdown signal|hosted runner encountered an error|runner has been lost", re.IGNORECASE)
TOO_LONG = re.compile(r"exceeded the maximum execution time", re.IGNORECASE)
TASK = re.compile(r"^TASK \[")
ERROR = re.compile(r"^\[ERROR\]:")
FATAL = re.compile(r"^(?:fatal|failed): \[")
MESSAGE = re.compile(r"^\s*(?:msg|\"msg\"): ")
TEST = re.compile(r"^(?:FAILED|ERROR|SUBFAILED\S*)\b.*\S+\.py\b")
FINDING = re.compile(r"^[\w./@+-]++:\d+:\d+:? ")
SPEC = re.compile(r"✘\s+\d+\s+(tests/[^\s:]+)")
PLACED = re.compile(r"[\w.-]+/[\w./-]+\.\w+")
TEST_FILE = re.compile(r"^test[_-]|\.spec\.")
DIGITS = re.compile(r"[0-9]+")
BLOCK = 40
LINES = 200


class Place(NamedTuple):
    """Args:
        error: the line that names the failure, "" when the log shows no
            place.
        text: every line around a failure, the names in it to compare with.
    """

    error: str
    text: str


class Collector:
    """Gathers the failures of one log: the task or test that failed, and the lines that say why."""

    def __init__(self) -> None:
        self.task, self.block, self.held = "", 0, []
        self.lines, self.errors, self.hints, self.specs = [], [], [], {}

    def settle(self) -> None:
        self.lines += self.held
        self.errors += [f"{self.task} {next((line for line in self.held if MESSAGE.match(line)), self.held[1])}".strip()] if self.held else []
        self.held = []

    def feed(self, line: str) -> None:
        if TASK.match(line):
            self.settle()
            self.task, self.block = line.rstrip(" *"), 0
        elif line == CI.IGNORING:
            self.held, self.block = [], 0
        elif ERROR.match(line) or FATAL.match(line):
            self.held += [self.task, line] if not self.held else [line]
            self.block = BLOCK
        elif self.block and line:
            self.held.append(line)
            self.block -= 1
        else:
            self.block = 0
            self.other(line)

    def other(self, line: str) -> None:
        if TEST.match(line):
            self.lines.append(line)
            self.errors.append(line)
        elif "✘" in line and (spec := SPEC.search(line)):
            self.specs[spec[1]] = None
        elif FINDING.match(line) or (line.startswith("##[error]") and PLACED.search(line)):
            self.hints.append(line.removeprefix("##[error]"))


def place_in(lines: Iterable[str]) -> Place:
    """Returns:
        The Place of the job's failure: every failed Ansible task no
        `ignore_errors` let pass and every failed test, else its lint
        findings. The first one names it, since later ones often only pass it
        on, with the browser specs that failed. The log is read up to the
        line that ends the failed step.
    """
    seen = Collector()
    for line in lines:
        if CI.PROCESS_END.search(line):
            break
        seen.feed(line)
    seen.settle()
    errors, text = (seen.errors, seen.lines) if seen.errors else (seen.hints, seen.hints)
    if not errors:
        return Place("", "")
    specs = f" ({', '.join(seen.specs)})" if seen.specs else ""
    return Place(one_line(f"{errors[0]}{specs}"), "\n".join(one_line(line) for line in [*text[-LINES:], *seen.specs]))


def lost(check: Check, notes: list[str], failed_steps: Callable[[], int]) -> bool:
    """Args:
        check: a red or cancelled job.
        notes: its annotations.
        failed_steps: counts the steps of the job that failed.

    Returns:
        Whether the job says nothing about the change: its runner went away,
        no step of it failed, or it was cancelled for another reason than its
        own running time.
    """
    text = "\n".join(notes)
    if RUNNER_GONE.search(text):
        return True
    if TOO_LONG.search(text):
        return False
    return check.state == "cancelled" or failed_steps() == 0


def named_in(text: str, item: Match) -> bool:
    role = item.groups.get("role")
    if role and re.search(rf"(?<![a-z0-9-]){re.escape(role)}(?![a-z0-9])", text):
        return True
    name = PurePosixPath(item.path).name
    return item.path in text or (TEST_FILE.search(name) is not None and re.search(rf"(?<![\w.-]){re.escape(name)}\b", text) is not None)


def cause(check: Check, place: Place, files: list[Match]) -> str:
    """Returns:
        own when the failure's role, test, file or job is one the pull
        request changes; other when it shares nothing with them; unclear when
        the log shows no place, or when the pull request changes a part every
        job uses and so may break any of them.
    """
    if any(item.own_job and item.runs_in(check) for item in files) or any(named_in(place.text, item) for item in files):
        return "own"
    return "unclear" if not place.error or any(item.shared for item in files) else "other"


def fingerprint(check: Check, place: Place) -> str:
    """Returns:
        The same twelve digits for the same failure of the same job, whatever
        its matrix part, numbers and hashes.
    """
    return TRACK.fingerprint(DIGITS.sub("", squeezed(TRACK.MATRIX.sub("", check.name))), CI.normalise(place.error))

