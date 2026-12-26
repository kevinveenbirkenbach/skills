"""One verdict per pull request: ready, proven, fix, look or wait (requirement 433)."""

from __future__ import annotations

import functools
import re
from typing import NamedTuple

import cloud_duty
import merge_gate as gate
import merge_round as merging
import routine_comments as comments
import routine_failures as failures
import routine_github as github
import routine_proof as proving
import scan_duty

TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")
FILES = 3000
NAMED = 200
TICKS = ("ready", "proven")
FREE = ("CLEAN", "HAS_HOOKS", "UNSTABLE")


class Verdict(NamedTuple):
    """Args:
        kind: ready (the whole merge gate passes), proven (its change is,
            other checks are not done), fix (an agent has work), look (the
            operator looks) or wait (nothing to do before a job ends).
        reason: the key of the reason in routine_card.WORDS, "" for a tick.
        detail: what the reason is about, foreign text.
    """

    kind: str
    reason: str
    detail: str


class Red(NamedTuple):
    check: github.Check
    place: failures.Place
    cause: str


class Case:
    """Args:
        number: the pull request.
        reader: names the repository and reads the logs of its jobs.
        rules: proof-rules.json.
        sides: logins that answer for the author.
    """

    def __init__(self, number: int, reader: proving.Reader, rules: dict, sides: list[str]) -> None:
        self.repo, self.number, self.reader, self.rules, self.sides = reader.repo, number, reader, rules, sides
        self.pull = merging.steady(self.repo, number, github.fetch)

    @property
    def head(self) -> str:
        return self.pull["headRefOid"]

    @functools.cached_property
    def paths(self) -> list[dict]:
        return github.files_of(self.repo, self.number, self.rules["moded"])

    @functools.cached_property
    def files(self) -> list[proving.Match]:
        return [proving.match_of(self.rules, self.repo, item["path"]) for item in self.paths]

    @functools.cached_property
    def checks(self) -> list[github.Check]:
        return github.checks_of(self.repo, self.head)

    @functools.cached_property
    def talks(self) -> list[comments.Talk]:
        return comments.open_talks(self.repo, self.pull, self.sides, self.rules["notes"])

    @functools.cached_property
    def passed(self) -> list[github.Check]:
        return [check for check in self.checks if check.state == "passed" and check.job]

    @functools.cached_property
    def missing(self) -> list[str]:
        reported = {check.name for check in self.checks}
        return [name for name in dict.fromkeys(gate.protected(self.pull)) if name not in reported]

    @functools.cached_property
    def running(self) -> int:
        return sum(check.state == "running" for check in self.checks)

    @functools.cached_property
    def skipped(self) -> list[str]:
        """Returns:
            The checks the target branch requires that ran nowhere, because
            every job of that name was skipped.
        """
        needed = {*gate.protected(self.pull), *(name for name, _, _ in gate.required(self.pull))}
        ran = {check.name for check in self.checks if check.state != "quiet"}
        return list(dict.fromkeys(check.name for check in self.checks if check.state == "quiet" and check.name in needed - ran))

    @functools.cached_property
    def lost(self) -> list[github.Check]:
        return self.reader.lost([check for check in self.checks if check.state in ("red", "cancelled") and check.job])

    def ended(self) -> list[github.Check]:
        """Returns:
            Every job that failed or was cancelled, without the jobs that
            only sum up others while there is another one.
        """
        bad = [check for check in self.checks if check.state in ("red", "cancelled")]
        sums = [check for check in bad if any(re.search(rule, check.key) for rule in self.rules["sums"])]
        single = [check for check in bad if check not in sums]
        return single or sums

    @functools.cached_property
    def reds(self) -> list[Red]:
        """Returns:
            Every job of ended() that was not lost, with the cause.
        """
        found = []
        for check in self.ended():
            if check not in self.lost:
                place = self.reader.place(check) if check.job else failures.Place("", "")
                found.append(Red(check, place, failures.cause(check, place, self.files)))
        return found

    @functools.cached_property
    def evidence(self) -> proving.Evidence:
        """Returns:
            What proves the change. The run of a role without a test of its
            own is green and silent and counts as no proof; a file that
            speaks of the mode needs one in each.
        """
        named, needed = self.pull["body"] if self.pull["authorAssociation"] in TRUSTED else "", []
        for item, row in zip(self.files, self.paths, strict=True):
            if item.role in self.untested:
                needed.append(item._replace(rule=None))
            else:
                modes = item.rule["modes"] if row["moded"] and item.rule and "modes" in item.rule else [""]
                needed += [item._replace(mode=mode) for mode in modes]
        return proving.prove(self.reader, needed, self.passed, named or "")

    @functools.cached_property
    def untested(self) -> set[str]:
        """Returns:
            The changed roles whose tree at the head commit holds no test.
        """
        roles = {item.role for item in self.files if item.role}
        return {role for role in roles if not any(re.search(self.rules["tests"], path) for path in github.tree(self.repo, self.head, f"roles/{role}"))}

    def idle(self, item: proving.Match) -> bool:
        """Returns:
            Whether the role of the file is in a stage no run deploys unless
            someone asks for that stage.
        """
        return bool(item.role and re.search(self.rules["idle"], github.content(self.repo, self.head, f"roles/{item.role}/meta/services.yml"), re.MULTILINE))

    def required_open(self) -> list[str]:
        """Returns:
            The checks the target branch requires that are not green yet.
        """
        waiting = {check.name for check in self.checks if check.state not in ("passed", "quiet")} | set(self.missing)
        return list(dict.fromkeys([*(name for name in gate.protected(self.pull) if name in waiting),
                                   *(name for name, state, _ in gate.required(self.pull) if state not in (*gate.GREEN, *gate.QUIET))]))


def foreign(case: Case) -> Verdict | None:
    pull = case.pull
    if pull["isCrossRepository"]:
        return Verdict("look", "fork", gate.login(pull))
    if pull["authorAssociation"] not in TRUSTED and comments.person(pull):
        return Verdict("look", "stranger", gate.login(pull))
    return None


def stated(case: Case) -> Verdict | None:
    pull, state = case.pull, case.pull["mergeStateStatus"]
    if pull["state"] != "OPEN":
        return Verdict("fix", "gone", "")
    if state in ("DIRTY", "BEHIND"):
        return Verdict("fix", state.lower(), "")
    if state == "UNKNOWN":
        return Verdict("wait", "unknown", "")
    if pull["reviewDecision"] == "CHANGES_REQUESTED" or any(node["state"] == "CHANGES_REQUESTED" for node in pull["latestOpinionatedReviews"]["nodes"]):
        return Verdict("fix", "changes", "")
    return None


def guarded(case: Case) -> Verdict | None:
    if case.pull["changedFiles"] > FILES or gate.unread(case.pull):
        return Verdict("look", "size", "")
    if not case.paths:
        return Verdict("fix", "empty", "")
    touched = [path for item in case.paths for path in (item["path"], item["before"]) if path and any(re.search(rule, path) for rule in case.rules["guard"])]
    return Verdict("look", "guard", touched[0]) if touched else None


def scanned(case: Case) -> Verdict | None:
    """Returns:
        fix while the scan GitHub ran for this commit was not judged here:
        its green light only says that it ran.
    """
    left = scan_duty.owed(case.repo, case.pull)
    return Verdict("fix", "scan", left[0].removeprefix("scan ").removesuffix(" -")) if left else None


def green(case: Case) -> Verdict | None:
    """Returns:
        ready once the merge gate holds nothing and a job really passed; the
        gate also lets a commit through whose checks were all skipped.
    """
    return Verdict("ready", "", "") if not merging.blockers(case.pull, lambda pull: gate.open_items(pull, case.sides)) and case.passed else None


def talked(case: Case) -> Verdict | None:
    heavy = [talk for talk in case.talks if talk.weight == comments.MAJOR]
    return Verdict("fix", "comment", f"{heavy[0].who}: {heavy[0].text}") if heavy else None


def failed(case: Case) -> Verdict | None:
    for cause, kind in (("own", "fix"), ("unclear", "look")):
        found = next((red for red in case.reds if red.cause == cause), None)
        if found:
            return Verdict(kind, cause, f"{found.check.name}: {found.place.error}")
    return None


def roles_left(case: Case, evidence: proving.Evidence) -> dict[str, proving.Match]:
    """Returns:
        {role: one of its files} of every changed role with an unproven file.
    """
    return {item.role: item for item in case.files if item.role and any(item.path == left.path for left in evidence.left)}


def lacking(case: Case, evidence: proving.Evidence) -> Verdict:
    first = evidence.left[0]
    detail = f"{first.path} {first.mode}".strip() + f" (+{len(evidence.left) - 1})"
    roles = roles_left(case, evidence)
    idle = next((role for role, item in roles.items() if case.idle(item)), None)
    if idle:
        return Verdict("fix", "idle", idle)
    silent = next((role for role in roles if role in case.untested), None)
    if silent:
        return Verdict("look", "untested", silent)
    waits = "wait" if evidence.more or case.running else "fix"
    return Verdict(waits, "unread" if evidence.more else "unproven", detail)


def proven(case: Case) -> Verdict:
    evidence = case.evidence
    if evidence.left:
        return lacking(case, evidence)
    if case.pull["reviewDecision"] == "REVIEW_REQUIRED":
        return Verdict("look", "review", "")
    if case.pull["mergeStateStatus"] not in FREE and not (case.pull["isDraft"] or case.talks or case.required_open()):
        return Verdict("look", "blocked", "")
    if len("".join([*case.skipped, *case.missing, merging.foreign_base(case.pull)])) > NAMED:
        return Verdict("look", "size", "")
    return Verdict("proven", "", "")


def owed(case: Case) -> Verdict | None:
    """Returns:
        fix while a cloud agent's pull request does not name the five skills:
        no proof of its change stands in for them.
    """
    missing = cloud_duty.refusals(case.pull)
    return Verdict("fix", "duty", missing[0].removeprefix("duty ").removesuffix(" -")) if missing else None


def spread(case: Case) -> Verdict | None:
    return Verdict("look", "size", "") if proving.wide(case.files) else None


STEPS = (foreign, stated, guarded, scanned, green, owed, talked, spread, failed, proven)


def judge(case: Case) -> Verdict:
    """Returns:
        The verdict of the first step that has one. A fork, a stranger and a
        changed workflow or proof rule come before the merge gate: such a
        pull request writes the names and results of its jobs itself.
    """
    return next(found for step in STEPS if (found := step(case)) is not None)


def risk(case: Case, kind: str) -> str:
    """Returns:
        low when every check is green, medium when the script found the proof
        of every file itself, high when it rests on a line the author named.
    """
    return "low" if kind == "ready" else "high" if any(proof.named for proof in case.evidence.proofs) else "medium"
