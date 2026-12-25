"""Which passed job ran which changed file, read from its log (requirement 433)."""

from __future__ import annotations

import functools
import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

import routine_github as github
from routine_failures import Place, lost, place_in
from routine_text import one_line, squeezed

RULES = Path(__file__).resolve().parents[1] / "proof-rules.json"
SLOT = re.compile(r"\{([a-z]+)\}")
NAMED = re.compile(r"^\s*(?:[-*]\s+)?Proof:\s*(?P<job>.+?)\s*\|\s*(?P<text>\S.*?)\s*$", re.MULTILINE)
LOGS = 4
WIDE = 60


class Enough(Exception):
    pass


class Want(NamedTuple):
    """Args:
        after: regex of the line that opens the place where the proof may
            stand, "" for anywhere.
        until: regex of the line that closes it again; it also matches every
            line after matches.
        near: without after, a regex every proving line matches, so the many
            files of one rule cost one search per line.
        line: regex of the line that proves.
    """

    after: str
    until: str
    near: str
    line: str

    @property
    def key(self) -> str:
        return json.dumps(self)


class Match(NamedTuple):
    """Args:
        path: the changed file.
        rule: the rule of proof-rules.json that covers it, None without one.
        groups: the named groups of the rule's path.
        mode: what the name of the proving job must hold, "" for any job.
    """

    path: str
    rule: dict | None
    groups: dict[str, str]
    mode: str

    @property
    def documentation(self) -> bool:
        return self.rule is not None and self.rule.get("documentation", False)

    @property
    def shared(self) -> bool:
        return self.rule is None or self.rule.get("shared", False)

    @property
    def own_job(self) -> bool:
        return self.rule is not None and SLOT.search(self.rule["jobs"]) is not None

    @property
    def role(self) -> str:
        """Returns:
            The role that needs a test of its own before its run proves
            anything, "" for any other file.
        """
        return self.groups["role"] if self.rule is not None and self.rule.get("tested", False) else ""

    def runs_in(self, check: github.Check) -> bool:
        return self.rule is not None and re.search(SLOT.sub(lambda slot: squeezed(self.groups[slot[1]]), self.rule["jobs"]), check.key) is not None

    def want(self) -> Want:
        return Want(*(SLOT.sub(lambda slot: re.escape(self.groups[slot[1]]), self.rule.get(name, "")) for name in Want._fields))


class Proof(NamedTuple):
    """Args:
        check: the passed job.
        line: what its log says, "" when passing is the proof.
        named: whether a `Proof:` line of the pull request named it.
    """

    check: github.Check
    line: str
    named: bool


class Evidence(NamedTuple):
    """Args:
        proofs: one per job that proves something.
        left: the changed files without a proof, once per mode that lacks it.
        more: whether logs stay unread because of the reader's limit.
    """

    proofs: list[Proof]
    left: list[Match]
    more: bool


def rules_of(file: Path) -> dict:
    return json.loads(file.read_text(encoding="utf-8"))


def match_of(rules: dict, repo: str, path: str) -> Match:
    for rule in rules["rules"]:
        found = re.search(rule["path"], path) if re.search(rule.get("repo", ""), repo) else None
        if found:
            return Match(path, rule, found.groupdict(), "")
    return Match(path, None, {}, "")


def grouped(wants: Iterable[Want], name: str) -> dict[str, list[Want]]:
    groups: dict[str, list[Want]] = {}
    for want in wants:
        groups.setdefault(getattr(want, name), []).append(want)
    return groups


def places(line: str, opened: dict[Want, str], placed: dict[str, list[Want]], left: set[Want]) -> dict[Want, str]:
    """Args:
        line: the next line of the log.
        opened: the line that opened the place of each want, before it.
        placed: the wants with a place, by the regex that closes it.
        left: the wants without a proof yet.

    Returns:
        opened after the line.
    """
    for until, group in placed.items():
        if re.search(until, line):
            opened = {want: first for want, first in opened.items() if want not in group}
            opened |= {want: line for want in group if want in left and re.search(want.after, line)}
    return opened


def proving(line: str, opened: dict[Want, str], loose: dict[str, list[Want]], left: set[Want]) -> dict[Want, str]:
    """Args:
        line: the next line of the log.
        opened: places() after it.
        loose: the wants without a place, by the regex all their lines match.
        left: the wants without a proof yet.

    Returns:
        The text that proves each want this line proves.
    """
    hits = {want: f"{first.strip(' *-')} → {line[hit.start():]}" for want, first in opened.items() if first is not line and (hit := re.search(want.line, line))}
    return hits | {want: line for near, group in loose.items() if re.search(near, line) for want in group if want in left and re.search(want.line, line)}


def search(lines: Iterable[str], wants: Iterable[Want]) -> dict[Want, str]:
    """Returns:
        The first line that proves each want, joined with the line that
        opened its place; a want nothing proves is missing. Reading ends with
        the last want.
    """
    placed, loose = grouped((want for want in wants if want.after), "until"), grouped((want for want in wants if not want.after), "near")
    left = {want for group in (*placed.values(), *loose.values()) for want in group}
    found: dict[Want, str] = {}
    opened: dict[Want, str] = {}
    for line in lines:
        opened = places(line, opened, placed, left)
        for want, text in proving(line, opened, loose, left).items():
            found[want] = one_line(text)
            opened.pop(want, None)
            left.discard(want)
        if not left:
            break
    return found


class Reader:
    """Args:
        repo: owner/repo.
        kept: what earlier looks found per finished job, {"<repo>/<job>":
            {"found", "place", "lost"}}; the reader adds to it.
        logs: how many logs it may still download for proofs, None for all.
    """

    def __init__(self, repo: str, kept: dict, logs: int | None) -> None:
        self.repo, self.kept, self.logs = repo, kept, logs

    def entry(self, check: github.Check) -> dict:
        return self.kept.setdefault(f"{self.repo}/{check.job}", {"found": {}})

    def find(self, check: github.Check, wants: list[Want]) -> dict[Want, str]:
        known = self.entry(check)["found"]
        unknown = [want for want in wants if want.key not in known]
        if unknown:
            if self.logs == 0:
                raise Enough
            self.logs = None if self.logs is None else self.logs - 1
            try:
                found = search(github.log_lines(self.repo, check.job), unknown)
            except github.Gone:
                found = {}
            known.update({want.key: found.get(want, "") for want in unknown})
        return {want: known[want.key] for want in wants if known[want.key]}

    def place(self, check: github.Check) -> Place:
        entry = self.entry(check)
        if "place" not in entry:
            try:
                entry["place"] = place_in(github.log_lines(self.repo, check.job))
            except github.Gone:
                entry["place"] = Place("", "")
        return Place(*entry["place"])

    def lost(self, checks: list[github.Check]) -> list[github.Check]:
        """Returns:
            The checks of red or cancelled jobs that say nothing about the
            change.
        """
        fresh = [check for check in checks if "lost" not in self.entry(check)]
        notes = github.annotations(fresh)
        for check in fresh:
            self.entry(check)["lost"] = lost(check, notes[check.id], functools.partial(github.failed_steps, self.repo, check))
        return [check for check in checks if self.entry(check)["lost"]]


def named_wants(body: str) -> dict[str, list[Want]]:
    """Returns:
        {job name: [the text its log must hold]} of every `Proof:` line.
    """
    wants: dict[str, list[Want]] = {}
    for found in NAMED.finditer(body.replace("\r\n", "\n")):
        wants.setdefault(found["job"].strip("` "), []).append(Want("", "", "", re.escape(found["text"].strip("` "))))
    return {job: [want for want in each if want.line] for job, each in wants.items()}


def documented(files: list[Match], passed: list[github.Check]) -> Evidence:
    check = next((check for check in passed if all(item.runs_in(check) for item in files)), None)
    return Evidence([Proof(check, "", False)], [], False) if check else Evidence([], files, False)


def wide(files: list[Match]) -> bool:
    """Returns:
        Whether the change needs more different proofs than a look can search
        every log for.
    """
    return len({item.want() for item in files if item.rule and not item.documentation}) > WIDE


def wants_in(check: github.Check, left: dict[tuple[str, str], Match], texts: list[Want]) -> dict[tuple[str, str], Want]:
    """Args:
        check: a passed job.
        left: the changes without a proof, by path and mode.
        texts: what `Proof:` lines say about the job.

    Returns:
        What the job's log is searched for, per change.
    """
    return {place: item.want() for place, item in left.items() if item.rule and item.mode in check.name and (texts or item.runs_in(check))}


def found_in(reader: Reader, check: github.Check, left: dict[tuple[str, str], Match], texts: list[Want]) -> tuple[list[tuple[str, str]], list[Proof]]:
    """Args:
        reader: reads the logs; Enough once it may download no more.
        check: a passed job.
        left: the changes without a proof, by path and mode.
        texts: what `Proof:` lines say about the job.

    Returns:
        The changes the job's log proves, and what it proves them with.
    """
    wants = wants_in(check, left, texts)
    if not (texts or wants):
        return [], []
    found = reader.find(check, list(dict.fromkeys([*wants.values(), *texts])))
    hits = [place for place, want in wants.items() if want in found]
    ruled = [Proof(check, found[wants[place]], False) for place in hits[:1]]
    return hits, [*ruled, *(Proof(check, found[want], True) for want in texts if want in found)]


def searched(reader: Reader, work: list[Match], passed: list[github.Check], named: dict[str, list[Want]]) -> tuple[list[Match], list[Proof], bool]:
    """Args:
        reader: reads the logs.
        work: the changed files that need a proof.
        passed: the passed Actions jobs of the head commit, oldest first.
        named: named_wants() of the pull request's text.

    Returns:
        What no log proves, the proofs found, and whether logs stay unread.
    """
    left, proofs = {(item.path, item.mode): item for item in work}, []
    for check in passed:
        if not left:
            break
        try:
            hits, said = found_in(reader, check, left, named.get(check.name, []))
        except Enough:
            return list(left.values()), proofs, True
        proofs += said
        left = {place: item for place, item in left.items() if place not in hits}
    return list(left.values()), proofs, False


def prove(reader: Reader, files: list[Match], passed: list[github.Check], body: str) -> Evidence:
    """Args:
        reader: reads the logs.
        files: every changed file; of documentation alone the lint job that
            passed is the proof, beside other changes it needs none.
        passed: the passed Actions jobs of the head commit, oldest first.
        body: the pull request's text when its author may name a proof, "".

    Returns:
        What proves the change. A job a `Proof:` line names is searched for
        the rules' lines too; its text covers the files no rule found.
    """
    work = [item for item in files if not item.documentation]
    if not work:
        return documented(files, passed)
    left, proofs, more = searched(reader, work, passed, named_wants(body))
    ruled, spoken = [proof for proof in proofs if not proof.named], [proof for proof in proofs if proof.named]
    if left and spoken:
        return Evidence([*ruled, *spoken], [], False)
    return Evidence(ruled, left, more)
