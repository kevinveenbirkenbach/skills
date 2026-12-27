"""What a tick of the routine's card runs, from asking again to the merge (requirement 433)."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from typing import NamedTuple

import merge_gate as gate
import merge_round as merging
import routine_comments as comments
import routine_github as github
import routine_issues as issues
from routine_card import WORDS
from routine_text import SKILLS, TRACK, plain
from routine_verdict import FREE, Case, Verdict, judge

TEND = SKILLS / "kvb-ci-tend-prs" / "scripts" / "tend_prs.py"
CHECKS_ALONE = (None, "", "APPROVED")


class Refused(Exception):
    pass


class Tick(NamedTuple):
    """Args:
        head: the commit the card named.
        base: the branch it goes into, as on the card.
        past: whether the tick said that it merges past checks.
        without: the marks of the required checks the card named as never
            run.
    """

    head: str
    base: str
    past: bool
    without: list[str]


def tended(repo: str, talk: comments.Talk, issue: str) -> None:
    """Runs `tend_prs.py answer` on the thread; whether it worked is read from GitHub afterwards."""
    fp = TRACK.fingerprint("thread", repo, talk.thread)
    argv = [sys.executable, str(TEND), "answer", repo, "--thread", talk.thread, "--fp", fp, "--verdict", "out-of-scope", "--link", issue]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    if done.returncode:
        print(f"merge_routine: {talk.url}: {gate.first_line(done.stderr)}", file=sys.stderr)


def moved_to_issue(case: Case) -> None:
    """Puts every minor comment into the pull request's one issue and answers each with its address."""
    issue, _ = issues.ensure(case.repo, issues.tracked(case.repo), issues.minors(case))
    for talk in case.talks:
        if talk.thread:
            tended(case.repo, talk, issue)
    posts = [talk.url for talk in case.talks if not talk.thread]
    if posts:
        github.out("pr", "comment", str(case.number), "--repo", case.repo, "--body", "\n".join([f"Out of scope for this pull request; tracked in {issue}:", "", *(f"- {url}" for url in posts)]))


def past_checks(case: Case) -> list[str]:
    """Returns:
        The words gh needs to merge past the checks that are not done:
        nothing where GitHub merges anyway, --admin where only checks hold it.
        Refused for every other block; a review is never merged past.
    """
    pull, state = case.pull, case.pull["mergeStateStatus"]
    if state in FREE:
        return []
    if pull["reviewDecision"] not in CHECKS_ALONE or state != "BLOCKED" or case.talks or not case.required_open():
        raise Refused(f"GitHub holds it as {state.lower()} for more than its checks")
    return ["--admin"]


def said(verdict: Verdict) -> str:
    return f"{WORDS['en'][verdict.reason]}{f': {plain(verdict.detail)}' if verdict.detail else ''}"


def merged(case: Case, tick: Tick) -> bool:
    """Returns:
        Whether the pull request is merged as the card named it; Refused when
        it was merged at another commit or into another branch.
    """
    if case.pull["state"] != "MERGED":
        return False
    if other := merging.moved(case.pull, tick.head, tick.base):
        raise Refused(f"someone else merged it, {other}")
    return True


def pinned(case: Case, tick: Tick) -> Verdict:
    """Returns:
        The verdict now; Refused when the commit or the branch it goes into
        moved, when the change is no longer proven, or when checks are open
        that the tick did not mention.
    """
    if other := merging.moved(case.pull, tick.head, tick.base):
        raise Refused(other)
    verdict = judge(case)
    if verdict.reason:
        raise Refused(said(verdict))
    if verdict.kind == "proven" and not tick.past:
        raise Refused("checks are open that were green on the card")
    unnamed = [name for name in (*case.skipped, *case.missing) if TRACK.fingerprint(name) not in tick.without] if verdict.kind == "proven" else []
    if unnamed:
        raise Refused(f"required checks never ran and the card did not name them: {', '.join(plain(name) for name in unnamed)}")
    return verdict


def obeyed(*argv: str) -> None:
    """Raises:
        Refused: gh pr did not do it, with its reason.
    """
    if held := merging.gh(*argv):
        raise Refused("; ".join(held))


def early(look: Callable[[], Case], case: Case, tick: Tick) -> None:
    """Args:
        look: asks for the pull request's facts anew.
        case: the facts the verdict proven stands on.
        tick: what the card named.
    """
    repo, number = case.repo, str(case.number)
    if case.talks:
        moved_to_issue(case)
        case = look()
        pinned(case, tick)
        if case.talks:
            raise Refused(f"{len(case.talks)} minor comments stay open")
    draft = case.pull["isDraft"]
    if draft:
        obeyed("ready", number, "--repo", repo)
    try:
        case = look() if draft else case
        if merged(case, tick):
            return
        pinned(case, tick)
        obeyed("merge", number, "--repo", repo, "--merge", "--match-head-commit", tick.head, *past_checks(case))
    except (Refused, gate.Unanswered) as error:
        undone = merging.gh("ready", number, "--repo", repo, "--undo") if draft and case.pull["state"] == "OPEN" else []
        raise Refused("; ".join([str(error), *undone])) from error


def merge(look: Callable[[], Case], url: str, tick: Tick, sides: list[str]) -> int:
    """Args:
        look: asks for the facts of the pull request, without what an earlier
            look kept.
        url: its address.
        tick: what the card named.
        sides: logins that answer for the author.

    Returns:
        0 once it is merged, also by someone else in the meantime, and its
        unfinished runs were asked to stop; 1 when it is not merged.
    """
    case = look()
    ref = f"{case.repo}#{case.number}"
    try:
        if merged(case, tick):
            print(f"already merged {ref} at {tick.head[:12]}")
        elif pinned(case, tick).kind == "ready":
            if code := merging.main(["merge", url, "--head", tick.head, "--base", tick.base, *(word for side in sides for word in ("--side", side))]):
                return code
        else:
            early(look, case, tick)
            print(f"merged {ref} at {tick.head[:12]} past its open checks")
    except Refused as error:
        print(f"this tick merged nothing: {ref}: {error}", file=sys.stderr)
        return 1
    stopped, errors = github.cancel_runs(case.repo, tick.head, case.pull["baseRefName"])
    print(f"stopped {len(stopped)} leftover runs")
    if errors:
        print("\n".join(errors), file=sys.stderr)
    return 0
