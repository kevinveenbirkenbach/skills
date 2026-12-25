#!/usr/bin/env python3
"""List the default-branch commits that reference each open issue.

Args:
    stdin: JSON list of open issues, as `gh issue list --state open --json
        number` prints it.
    --repo: owner/name of the repository; its own references count, foreign
        ones do not.
    --git-dir: path of a local clone, fetched.
    --ref: the default branch to scan, e.g. origin/main.
    --open: read the open issues from REST instead of stdin, where `gh issue`
        is refused.
    --json: print the result as JSON instead of tab-separated lines.

Output:
    one line per open issue that a commit references: issue, closing or
    mention, the short shas.

Exit codes:
    0 done, 2 usage error, GitHub did not answer, or a shallow clone in a
    cloud session (CLAUDE_CODE_REMOTE=true).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from issues import PATTERN, fail, pages


def references(log: str, own: str, open_issues: set[int]) -> dict[int, dict]:
    found: dict[int, dict] = {}
    for record in filter(None, log.split("\0")):
        sha, _, message = record.partition("\n")
        for match in PATTERN.finditer(message):
            repo = match.group("repo") or match.group("url") or ""
            number = int(match.group("num"))
            if number not in open_issues or (repo and repo.lower() != own.lower()):
                continue
            entry = found.setdefault(number, {"closing": False, "commits": []})
            entry["closing"] = entry["closing"] or bool(match.group("kw"))
            if sha[:10] not in entry["commits"]:
                entry["commits"].append(sha[:10])
    return found


def shallow(git_dir: str) -> bool:
    asked = subprocess.run(["git", "rev-parse", "--is-shallow-repository"], cwd=git_dir, capture_output=True, text=True, check=False)
    return asked.stdout.strip() == "true"


def opened(args: argparse.Namespace) -> set[int]:
    try:
        rows = pages(f"repos/{args.repo}/issues?state=open") if args.open else json.load(sys.stdin)
        return {int(row["number"]) for row in rows if not (args.open and "pull_request" in row)}
    except (ValueError, TypeError, KeyError):
        fail("GitHub answered no list of issues" if args.open else "stdin is not the JSON of gh issue list --json number")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--git-dir", required=True)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if os.environ.get("CLAUDE_CODE_REMOTE") == "true" and shallow(args.git_dir):
        fail("this clone is shallow, older fixes are missing: git fetch --unshallow origin")
    open_issues = opened(args)
    log = subprocess.run(
        ["git", "log", "-z", "--format=%H%n%B", args.ref],
        cwd=args.git_dir,
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    if log.returncode != 0:
        fail(log.stderr.strip() or f"git log {args.ref} failed")
    found = references(log.stdout, args.repo, open_issues)
    rows = [{"issue": number, **found[number]} for number in sorted(found)]
    if args.json:
        print(json.dumps(rows, indent=1))
        return 0
    for row in rows:
        kind = "closing" if row["closing"] else "mention"
        print(f"{row['issue']}\t{kind}\t{', '.join(row['commits'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
