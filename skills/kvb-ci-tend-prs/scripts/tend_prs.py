#!/usr/bin/env python3
"""
Args:
    threads <owner/repo> <number>: one line per unresolved thread: thread
        id, author, link, first line.
    answer <owner/repo> --thread <id> --fp <fingerprint> --verdict <v>
        --link <text>: reply by verdict, resolve the thread, ack the
        fingerprint with track.py. valid needs the fixing commit's URL,
        out-of-scope the new issue's URL, invalid the evidence (file:line,
        a test, a log line); disputed is refused until the
        kvb-think-dialectic skill decided it.
    card <owner/repo> <number> --dir <sidetree> --evidence <check>=<line>
        ... [--side <login> ...] [--session <id>]: the Merge card, an
        operator row `gh pr merge`, added only when merge_gate.py is green,
        every required check has its evidence line and the kvb-code-review
        stamp covers the sidetree's head.

Exit codes:
    0 done; 1 not ready, with the reasons; 2 a bad argument or a failed call.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
OPERATOR = SKILLS / "kvb-org-operator" / "scripts" / "operator.py"
REVIEW = SKILLS / "kvb-code-review" / "scripts"
DISPUTED = "disputed"
REPLIES = {
    "valid": (re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/commit/[0-9a-f]{7,40}"), "Fixed in {link}."),
    "invalid": (re.compile(r"\S.*"), "Not changed: {link}"),
    "out-of-scope": (re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/issues/\d+"), "Out of scope for this pull request; tracked in {link}."),
}
REPLY = "mutation($id: ID!, $body: String!) { addPullRequestReviewThreadReply(input: {pullRequestReviewThreadId: $id, body: $body}) { comment { url } } }"
RESOLVE = "mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { isResolved } } }"


class NotReady(Exception):
    pass


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_tend_prs_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GATE = load("merge_gate", SKILLS / "kvb-git-pr-merge" / "scripts" / "merge_gate.py")
TEND = load("tend", SKILLS / "kvb-ci-tend" / "scripts" / "tend.py")


def graphql(query: str, **fields: str) -> None:
    argv = ["gh", "api", "graphql", "-f", f"query={query}", *[item for key, value in fields.items() for item in ("-f", f"{key}={value}")]]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    if done.returncode:
        raise GATE.Unanswered(GATE.first_line(done.stderr) or "gh api graphql failed")


def reply_of(verdict: str, link: str) -> str:
    """Returns:
        The reply body for the verdict; raises NotReady for disputed and
        ValueError for a link the verdict does not accept.
    """
    if verdict == DISPUTED:
        raise NotReady("a disputed thread goes through the kvb-think-dialectic skill first; answer with its verdict")
    pattern, body = REPLIES[verdict]
    if not pattern.fullmatch(link.strip()):
        raise ValueError(f"{verdict} needs {'a commit URL' if verdict == 'valid' else 'an issue URL' if verdict == 'out-of-scope' else 'its evidence'}, got {link!r}")
    return body.format(link=link.strip())


def stamp_refusal(directory: str, head: str) -> str | None:
    """Args:
        head: the commit the row will merge; the stamp speaks for the one
            checked out in directory.
    """
    if not Path(directory).is_dir():
        raise ValueError(f"--dir {directory} is no folder")
    here = subprocess.run(["git", "rev-parse", "HEAD"], cwd=directory, capture_output=True, text=True, check=False).stdout.strip()
    if not here:
        return f"{directory} has no commit checked out"
    if here != head:
        return f"{directory} stands at {here[:12]}, the pull request at {head[:12]}"
    if str(REVIEW) not in sys.path:
        sys.path.insert(0, str(REVIEW))
    import review_stamp

    return review_stamp.refusal(directory, "")


def evidence_of(pairs: list[str]) -> dict[str, str]:
    found = {}
    for pair in pairs:
        name, sep, line = pair.partition("=")
        if not sep or not name.strip() or not line.strip():
            raise ValueError(f"--evidence takes <check>=<log line>, got {pair!r}")
        found[name.strip()] = line.strip()
    return found


def card_reasons(items: list[str], pull: dict, evidence: dict[str, str], stamp: str | None) -> list[str]:
    """Args:
        items: what the merge gate finds open.

    Returns:
        Every reason the Merge card may not be added yet; empty when it may.
    """
    reasons = [*items, *(f"no evidence line for the required check {name}" for name, _, _ in GATE.required(pull) if name not in evidence)]
    return [*reasons, *([f"review stamp: {stamp}"] if stamp else [])]


def merge_command(repo: str, number: int, pull: dict) -> str:
    """Args:
        pull: a pull request the gate calls ready; a BLOCKED one is blocked
            by the lock alone, which only --admin of the operator passes.
    """
    admin = [GATE.ADMIN] if pull["mergeStateStatus"] == "BLOCKED" else []
    return " ".join([*GATE.MERGE, str(number), "--repo", repo, "--merge", *admin, GATE.PINNED, pull["headRefOid"]])


def cmd_threads(args: argparse.Namespace) -> int:
    pull = GATE.fetch(args.repo, args.number)
    for thread in pull["reviewThreads"]["nodes"]:
        if not thread["isResolved"]:
            head = (thread["comments"]["nodes"] or [{}])[0]
            print(f"{thread['id']}\t{GATE.login(head)}\t{head.get('url', '-')}\t{GATE.first_line(head.get('body', ''))}")
    return 0


def cmd_answer(args: argparse.Namespace) -> int:
    body = reply_of(args.verdict, args.link)
    graphql(REPLY, id=args.thread, body=body)
    graphql(RESOLVE, id=args.thread)
    failed = TEND.ack(args.fp, f"{args.verdict}: {args.link.strip()}")
    if failed:
        raise NotReady(f"replied and resolved, but the ack failed: {failed}")
    print(f"answered {args.thread} as {args.verdict}")
    return 0


def cmd_card(args: argparse.Namespace) -> int:
    evidence = evidence_of(args.evidence)
    pull = GATE.fetch(args.repo, args.number)
    reasons = card_reasons(GATE.every_item(args.repo, pull, args.side), pull, evidence, stamp_refusal(args.dir, pull["headRefOid"]))
    if reasons:
        print("\n".join(reasons))
        return 1
    checks = "; ".join(f"{name}: {evidence[name]}" for name, _, _ in GATE.required(pull))
    argv = [sys.executable, str(OPERATOR), "add", f"merge-{args.repo.replace('/', '-')}-{args.number}", "--dir", args.dir,
            "--command", merge_command(args.repo, args.number, pull), "--check", "manual", "--kind", "operator",
            "--reason", f"Merge {args.repo}#{args.number}: gate green, threads resolved, review stamp on the head. Checks: {checks or 'none required'}",
            *(["--session", args.session] if args.session else [])]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return 2 if done.returncode else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Answer review threads by verdict and add the Merge card once the pull request is ready (requirement 207).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("threads")
    p.add_argument("repo")
    p.add_argument("number", type=int)
    p = sub.add_parser("answer")
    p.add_argument("repo")
    p.add_argument("--thread", required=True)
    p.add_argument("--fp", required=True)
    p.add_argument("--verdict", required=True, choices=[*REPLIES, DISPUTED])
    p.add_argument("--link", required=True)
    p = sub.add_parser("card")
    p.add_argument("repo")
    p.add_argument("number", type=int)
    p.add_argument("--dir", required=True)
    p.add_argument("--evidence", action="append", default=[])
    p.add_argument("--side", action="append", default=[])
    p.add_argument("--session")
    args = parser.parse_args()
    if not GATE.REPO.fullmatch(args.repo):
        parser.error(f"{args.repo!r} is no owner/repo")
    try:
        return {"threads": cmd_threads, "answer": cmd_answer, "card": cmd_card}[args.cmd](args)
    except ValueError as error:
        parser.error(str(error))
    except (NotReady, GATE.Unanswered) as error:
        print(f"tend-prs: {error}", file=sys.stderr)
        return 1 if isinstance(error, NotReady) else 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
