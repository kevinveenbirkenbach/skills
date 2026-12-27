#!/usr/bin/env python3
"""
Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory; its
        merge-routine/ holds kept.json (what finished jobs showed),
        card-<mark>.json (a card an agent has to send), state-<mark>.json
        (what it offers) and sent.json (what the card sent last offers).

Args:
    look [owner/repo ...] [--json] [--side LOGIN ...]: collect the facts of
        every open pull request, of the repositories kvb-ci-tend registered
        when none is named, and print one verdict each: ready, proven, fix,
        look or wait, with its reason. Writes nothing to GitHub.
    round [--language de|en] [--side LOGIN ...]: look over the registered
        repositories, open one issue per failure of another cause, write the
        card, in German without --language, and say whether an agent has to
        send it.
    sent ID MARK: record that card-<MARK>.json is the decision ID, so the
        next round compares with it.
    merge URL --head SHA --base BRANCH [--past] [--without MARK ...] [--side
        LOGIN ...]: what a tick runs. Asks GitHub for every fact again, reads
        no kept one, and merges exactly SHA into BRANCH; --past stands on the
        tick that says it merges past checks, a MARK per required check it
        named as never run. Then it stops the unfinished runs of SHA.

Exit codes:
    0 done; for round no agent is needed. 10 the round has a card an agent
    has to send, its text on stdout. 1 not merged, the reason on stderr. 2 a
    bad argument, or GitHub did not answer.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import merge_gate as gate
import merge_round as merging
import routine_issues as issues
from routine_card import INSTALLED, card_of, differs, facts_of, key_of, state_of
from routine_github import open_pulls
from routine_merge import Tick, merge, said
from routine_proof import LOGS, RULES, Reader, rules_of
from routine_text import SKILLS, TRACK, load, plain
from routine_verdict import Case, Verdict, judge

DUE = 10
DECISION = re.compile(r"[0-9a-f]{8,64}")
CARDS = 8
TASK = (
    "Send the arguments in {card} unchanged as one decision_request; add, drop and reword nothing. "
    "Then run: python3 {script} sent <the decision id> {mark}.{old}"
)
OLD = " It takes the place of decision {id}: tell the operator that the older card is out of date if it still waits."


def folder() -> Path:
    return TRACK.COUNCIL.directory(TRACK.COUNCIL.root(), "merge-routine")


def write(path: Path, data: dict) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def registered() -> list[str]:
    tend = load("tend", SKILLS / "kvb-ci-tend" / "scripts" / "tend.py")
    return sorted(tend.read(tend.folder() / "tend" / "registry.json"))


def silent(repo: str, number: int, error: Exception) -> dict:
    print(f"merge_routine: {repo}#{number}: {error}", file=sys.stderr)
    return {"repo": repo, "number": number, "kind": "wait", "reason": "unanswered", "detail": gate.first_line(str(error)), "red": [], "minor": 0, "draft": False}


def looked(repo: str, kept: dict, rules: dict, sides: list[str]) -> list[tuple[Case | None, dict]]:
    """Args:
        kept: what earlier looks found per finished job; grows.

    Returns:
        (case, facts) of every open pull request; a case is None for one
        GitHub did not answer about.
    """
    found = []
    for number in open_pulls(repo):
        write(folder() / "kept.json", kept)
        try:
            case = Case(number, Reader(repo, kept, LOGS), rules, sides)
            found.append((case, facts_of(case, judge(case))))
        except (ValueError, gate.Unanswered) as error:
            found.append((None, silent(repo, number, error)))
    return found


def recent(kept: dict, used: dict) -> dict:
    """Returns:
        kept without the jobs no open pull request asks about any more.
    """
    return {key: entry for key, entry in kept.items() if key in used}


class Kept(dict):
    """Remembers which entries a look asked for."""

    def __init__(self, data: dict) -> None:
        super().__init__(data)
        self.used: dict[str, None] = {}

    def setdefault(self, key: str, value: dict) -> dict:
        self.used[key] = None
        return super().setdefault(key, value)


def over(repos: list[str], sides: list[str]) -> dict[str, list[tuple[Case | None, dict]]]:
    rules, home = rules_of(RULES), folder()
    kept = Kept(TRACK.read(home / "kept.json"))
    found = {repo: looked(repo, kept, rules, sides) for repo in repos}
    others = {key: entry for key, entry in kept.items() if key.rpartition("/")[0] not in repos}
    write(home / "kept.json", {**others, **recent(kept, kept.used)})
    return found


def proof_of(proof: dict) -> str:
    line = plain(proof["line"])
    return f"{'named ' if proof['named'] else ''}{plain(proof['job'])}: {line if line else 'passed'}"


def line_of(facts: dict) -> str:
    verdict, parts = Verdict(facts["kind"], facts["reason"], facts["detail"]), []
    if verdict.reason:
        parts.append(said(verdict))
    if facts.get("proofs"):
        parts += [proof_of(facts["proofs"][0]), f"{facts['running']} running", f"{len(facts['red'])} red", f"{facts['stopped']} without a result"]
    return "\t".join([key_of(facts), facts["kind"], "; ".join(parts) if parts else "every check green"])


def cmd_look(args: argparse.Namespace) -> int:
    found = [facts for each in over(args.repos or registered(), args.side).values() for _, facts in each]
    print(json.dumps(found, ensure_ascii=False, indent=1) if args.json else "\n".join(line_of(facts) for facts in found))
    return 0


def written(home: Path, card: dict, state: dict) -> tuple[Path, str]:
    """Returns:
        The file of the card and its mark, one per content, so an agent sends
        and records the same card also when a later round wrote another.
    """
    mark = TRACK.fingerprint(json.dumps([card, state], sort_keys=True))
    file = home / f"card-{mark}.json"
    write(file, card)
    write(home / f"state-{mark}.json", state)
    for old in sorted(home.glob("card-*.json"), key=lambda each: each.stat().st_mtime_ns)[:-CARDS]:
        old.unlink()
        home.joinpath(old.name.replace("card-", "state-", 1)).unlink(missing_ok=True)
    return file, mark


def reported(found: dict[str, list[tuple[Case | None, dict]]]) -> None:
    """Args:
        found: what over() answered; each failure of another cause gets its
            one issue.
    """
    for repo, each in found.items():
        topics = issues.causes([(case, facts) for case, facts in each if case])
        known = issues.tracked(repo) if topics else []
        for topic in topics:
            url, new = issues.ensure(repo, known, topic)
            print(f"issue {url} {'opened' if new else 'known'}", file=sys.stderr)


def cmd_round(args: argparse.Namespace) -> int:
    if not INSTALLED.is_file():
        raise ValueError(f"{INSTALLED} is not installed; a tick runs only the installed script, never one an agent may still change")
    found = over(registered(), args.side)
    reported(found)
    every, home = [facts for each in found.values() for _, facts in each], folder()
    now, last = state_of(every), TRACK.read(home / "sent.json")
    if not differs(now, last):
        print("no change")
        return 0
    file, mark = written(home, card_of(every, args.side, args.language), now)
    print(TASK.format(card=file, script=INSTALLED, mark=mark, old=OLD.format(id=last["id"]) if last else ""))
    return DUE


def cmd_sent(args: argparse.Namespace) -> int:
    if not DECISION.fullmatch(args.id) or not TRACK.FINGERPRINT.fullmatch(args.mark):
        raise ValueError("sent takes the id decision_request answered and the mark of the card's file name")
    state = TRACK.read(folder() / f"state-{args.mark}.json")
    if not state:
        raise ValueError(f"no round wrote a card {args.mark}")
    write(folder() / "sent.json", {"id": args.id, **state})
    print(f"recorded {args.id}")
    return 0


def cmd_merge(args: argparse.Namespace) -> int:
    repo, number = merging.pull_of(args.url, args.head)
    rules, reader = rules_of(RULES), Reader(repo, {}, None)
    return merge(lambda: Case(number, reader, rules, args.side), args.url, Tick(args.head, args.base, args.past, args.without), args.side)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="merge_routine.py", description="Find proven pull requests, put them on one merge card, stop leftover jobs after the merge (requirement 433).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    look = sub.add_parser("look")
    look.add_argument("repos", nargs="*")
    look.add_argument("--json", action="store_true")
    turn = sub.add_parser("round")
    turn.add_argument("--language", choices=sorted(merging.WORDS), default="de")  # nocheck: clean.default-value -- German, the operator's language
    done = sub.add_parser("sent")
    done.add_argument("id")
    done.add_argument("mark")
    one = sub.add_parser("merge")
    one.add_argument("url")
    one.add_argument("--head", required=True)
    one.add_argument("--base", required=True)
    one.add_argument("--past", action="store_true")
    one.add_argument("--without", action="append", default=[])
    for each in (look, turn, one):
        each.add_argument("--side", action="append", default=[])
    args = parser.parse_args(argv)
    if args.cmd == "look" and not all(gate.REPO.fullmatch(repo) for repo in args.repos):
        parser.error("look takes repositories as owner/repo")
    try:
        return {"look": cmd_look, "round": cmd_round, "sent": cmd_sent, "merge": cmd_merge}[args.cmd](args)
    except (OSError, ValueError, gate.Unanswered) as error:
        print(f"merge_routine: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
