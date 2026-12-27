#!/usr/bin/env python3
"""
Args:
    settle <owner/repo> <number> --fp <fingerprint> --outcome <o>
        --evidence <text> [--label <name>]: one comment holding the outcome
        and its evidence, the outcome's label, and for every outcome but
        valid the close as not planned; then the fingerprint's ack.
        duplicate needs the original as #<n> or its issue URL; valid needs
        --label and leaves the issue open for kvb-git-issue-solve.

Exit codes:
    0 done; 1 a gh step or the ack failed, naming what already happened;
    2 a bad argument.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("kvb_tend_issues_tend", SKILLS / "kvb-ci-tend" / "scripts" / "tend.py")
TEND = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TEND)
ORIGINAL = re.compile(r"#\d+|https://github\.com/[\w.-]+/[\w.-]+/issues/\d+")
OUTCOMES = {
    "duplicate": ("duplicate", "Duplicate of {evidence}; closing in favour of it."),
    "not-reproducible": ("invalid", "Not reproducible: {evidence}"),
    "out-of-scope": ("wontfix", "Out of scope for this repository: {evidence}"),
    "valid": (None, "Valid: {evidence}. A fix follows in a pull request that closes this issue."),
}


class Failed(Exception):
    pass


def plan(repo: str, number: int, outcome: str, evidence: str, label: str | None) -> list[list[str]]:
    """Returns:
        The gh argv per step, in order: comment, label, close.
    """
    default, body = OUTCOMES[outcome]
    if outcome == "duplicate" and not ORIGINAL.fullmatch(evidence.strip()):
        raise ValueError(f"duplicate needs the original as #<n> or its issue URL, got {evidence!r}")
    if outcome == "valid" and not label:
        raise ValueError("valid needs --label")
    if not evidence.strip():
        raise ValueError("every outcome needs its evidence")
    where = [str(number), "--repo", repo]
    steps = [["issue", "comment", *where, "--body", body.format(evidence=evidence.strip())], ["issue", "edit", *where, "--add-label", label or default]]
    return steps if outcome == "valid" else [*steps, ["issue", "close", *where, "--reason", "not planned"]]


def settle(args: argparse.Namespace) -> str:
    done_steps = []
    for argv in plan(args.repo, args.number, args.outcome, args.evidence, args.label):
        ran = subprocess.run(["gh", *argv], capture_output=True, text=True, check=False)
        if ran.returncode:
            raise Failed(f"gh {' '.join(argv[:2])} failed after {done_steps or 'nothing'}: {(ran.stderr.strip().splitlines() or ['no output'])[0]}")
        done_steps.append(argv[1])
    failed = TEND.ack(args.fp, f"{args.outcome}: {args.evidence.strip()}")
    if failed:
        raise Failed(f"{', '.join(done_steps)} done, but the ack failed: {failed}")
    return f"{args.repo}#{args.number}: {args.outcome}, {', '.join(done_steps)}"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Settle a new issue by its triage outcome: comment with the evidence, label, close or hand to kvb-git-issue-solve (requirement 208)."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("settle")
    p.add_argument("repo")
    p.add_argument("number", type=int)
    p.add_argument("--fp", required=True)
    p.add_argument("--outcome", required=True, choices=list(OUTCOMES))
    p.add_argument("--evidence", required=True)
    p.add_argument("--label")
    args = parser.parse_args()
    if not TEND.REPO.fullmatch(args.repo):
        parser.error(f"{args.repo!r} is no owner/repo")
    try:
        print(settle(args))
    except ValueError as error:
        parser.error(str(error))
    except Failed as error:
        print(f"tend-issues: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
