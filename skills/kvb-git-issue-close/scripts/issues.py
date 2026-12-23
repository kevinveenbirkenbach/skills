#!/usr/bin/env python3
"""List the issues a pull request references, from `gh pr view --json` on stdin or from REST.

Args:
    stdin: JSON with number, body, headRefName, commits and
        closingIssuesReferences, as `gh pr view <pr> --json
        number,body,headRefName,commits,closingIssuesReferences` prints it.
    --repo: owner/name of the pull request's repository; its own references
        are reported without a repository.
    --pull: read this pull request from REST instead of stdin, where `gh pr`
        is refused; REST does not name the issues GitHub links by hand.
    --json: print the candidates as JSON instead of tab-separated lines.

Exit codes:
    0 done, 2 usage error, or GitHub did not answer.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

KEYWORD = r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)"
REF = r"(?:(?<![\w.-])(?P<repo>[\w.-]+/[\w.-]+)#|https://github\.com/(?P<url>[\w.-]+/[\w.-]+)/issues/|(?<![\w/])#)(?P<num>[1-9]\d*)"
PATTERN = re.compile(rf"(?P<kw>\b{KEYWORD}\b:?\s+)?{REF}", re.IGNORECASE)
BRANCH = re.compile(r"[/-](\d+)$")
PAGE = 100


def fail(message: str) -> None:
    print(f"issues: {message}", file=sys.stderr)
    sys.exit(2)


def rest(path: str) -> dict | list:
    try:
        done = subprocess.run(["gh", "api", path], capture_output=True, text=True, check=False)
    except OSError as error:
        fail(f"gh cannot start: {error}")
    if done.returncode != 0:
        fail(f"gh api {path}: {done.stderr.strip()[-300:]}")
    try:
        return json.loads(done.stdout)
    except ValueError:
        fail(f"gh api {path} answered no JSON: {done.stdout[:100]!r}")


def pages(path: str) -> list[dict]:
    """Args:
        path: a REST list with its query, such as `repos/o/r/issues?state=open`.

    Returns:
        Every entry. It asks page by page: the cloud's proxy can end
        `gh api --paginate` after the first one without an error.
    """
    found: list[dict] = []
    while len(found) % PAGE == 0:
        page = rest(f"{path}{'&' if '?' in path else '?'}per_page={PAGE}&page={len(found) // PAGE + 1}")
        if not page:
            break
        found += page
    return found


def pulled(repo: str, number: int) -> dict:
    """Returns:
        The pull request in the shape `gh pr view --json` prints.
    """
    pull = rest(f"repos/{repo}/pulls/{number}")
    commits = pages(f"repos/{repo}/pulls/{number}/commits")
    if len(commits) < pull["commits"]:
        print(f"issues: GitHub lists {len(commits)} of {pull['commits']} commits; the others are not read", file=sys.stderr)
    return {
        "number": number, "body": pull["body"], "headRefName": pull["head"]["ref"],
        "commits": [{"oid": one["sha"], "messageBody": one["commit"]["message"]} for one in commits],
    }


def scan(text: str, source: str, found: dict) -> None:
    for match in PATTERN.finditer(text or ""):
        repo = match.group("repo") or match.group("url") or ""
        entry = found.setdefault(
            (repo, int(match.group("num"))), {"closing": False, "sources": []}
        )
        entry["closing"] = entry["closing"] or bool(match.group("kw"))
        if source not in entry["sources"]:
            entry["sources"].append(source)


def candidates(pr: dict, own: str) -> list[dict]:
    found: dict = {}
    scan(pr.get("body", ""), "body", found)
    for commit in pr.get("commits", []):
        text = f"{commit.get('messageHeadline', '')}\n{commit.get('messageBody', '')}"
        scan(text, f"commit {commit.get('oid', '')[:10]}", found)
    branch = BRANCH.search(pr.get("headRefName", ""))
    if branch:
        found.setdefault(("", int(branch.group(1))), {"closing": False, "sources": []})[
            "sources"
        ].append("branch")
    for linked in pr.get("closingIssuesReferences", []):
        url = re.search(r"github\.com/([\w.-]+/[\w.-]+)/issues/", linked.get("url", ""))
        key = (url.group(1) if url else "", int(linked["number"]))
        entry = found.setdefault(key, {"closing": False, "sources": []})
        entry["closing"] = True
        entry["sources"].append("linked")
    merged: dict = {}
    for (repo, num), entry in found.items():
        key = ("" if repo.lower() == own.lower() else repo, num)
        if key == ("", pr.get("number")):
            continue
        target = merged.setdefault(key, {"closing": False, "sources": []})
        target["closing"] = target["closing"] or entry["closing"]
        target["sources"] += [s for s in entry["sources"] if s not in target["sources"]]
    return [{"repo": repo, "issue": num, **entry} for (repo, num), entry in sorted(merged.items())]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pull", type=int)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        pr = json.load(sys.stdin) if args.pull is None else pulled(args.repo, args.pull)
    except ValueError:
        fail("stdin is not the JSON of gh pr view --json")
    if not isinstance(pr, dict):
        fail("stdin is not a pull request object")
    rows = candidates(pr, args.repo)
    if args.json:
        print(json.dumps(rows, indent=1))
        return 0
    for row in rows:
        kind = "closing" if row["closing"] else "mention"
        print(f"{row['repo'] or '-'}\t{row['issue']}\t{kind}\t{', '.join(row['sources'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
