#!/usr/bin/env python3
"""
Args:
    gate <owner/repo> <number> [--side <login> ...] [--json]: one GraphQL
        query; exit 0 when every check on the head commit is green (a
        skipped one passes only outside the required set), every context the
        base branch requires (refUpdateRule) has reported on the head commit,
        mergeStateStatus is CLEAN or HAS_HOOKS,
        every review thread is resolved, and every top-level comment and
        review body by someone outside the PR's side has a later comment or
        review from that side that links it (its URL or #anchor) or quotes
        one of its lines (a "> " line). The side is the PR's author plus each
        --side login. A post whose first line starts with AGENT_NOTE (the
        "🤖 Agent" note of an agent at work) answers nothing. Otherwise exit 1 and one
        line per open item: kind, author or check, link, first line.
    hook: the pre-bash entry of hooks.py; refuses an `operator.py add` whose
        --command runs `gh pr merge` while that pull request's gate fails.

Exit codes:
    0 green; 1 open items; 2 a bad argument or gh failed to answer.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

GREEN = ("SUCCESS", "NEUTRAL")
QUIET = ("SKIPPED",)
MERGEABLE = ("CLEAN", "HAS_HOOKS")
AGENT_NOTE = "🤖 Agent"
FIRST_LINE = 120
SEPARATORS = ("&&", "||", ";", "|")
PR_URL = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)")
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
QUERY = """query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      author { login }
      mergeStateStatus
      baseRef { refUpdateRule { requiredStatusCheckContexts } }
      commits(last: 1) { nodes { commit { statusCheckRollup { contexts(first: 100) { nodes {
        __typename
        ... on CheckRun { name status conclusion detailsUrl isRequired(pullRequestNumber: $number) }
        ... on StatusContext { context state targetUrl isRequired(pullRequestNumber: $number) }
      } } } } } }
      reviewThreads(first: 100) { nodes { id isResolved comments(first: 1) { nodes { author { login } url body } } } }
      comments(first: 100) { nodes { author { login } url body createdAt } }
      reviews(first: 100) { nodes { author { login } url body submittedAt } }
    }
  }
}"""


class Unanswered(Exception):
    pass


def login(node: dict) -> str:
    return (node.get("author") or {}).get("login") or "ghost"


def first_line(text: str) -> str:
    return next((line.strip() for line in (text or "").splitlines() if line.strip()), "")[:FIRST_LINE]


def fetch(repo: str, number: int) -> dict:
    owner, name = repo.split("/", 1)
    argv = ["gh", "api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}"]
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    try:
        pull = json.loads(done.stdout)["data"]["repository"]["pullRequest"]
    except (ValueError, KeyError, TypeError) as error:
        raise Unanswered(first_line(done.stderr) or f"no pull request {repo}#{number}") from error
    if pull is None:
        raise Unanswered(f"no pull request {repo}#{number}")
    return pull


def contexts(pull: dict) -> list[tuple[str, str, str, bool]]:
    """Returns:
        (name, state, link, required) of every check and status on the head commit.
    """
    commits = pull["commits"]["nodes"]
    rollup = commits[0]["commit"]["statusCheckRollup"] if commits else None
    found = []
    for node in (rollup or {}).get("contexts", {}).get("nodes", []):
        if node["__typename"] == "CheckRun":
            found.append((node["name"], node.get("conclusion") or node.get("status") or "PENDING", node.get("detailsUrl") or "-", bool(node.get("isRequired"))))
        else:
            found.append((node["context"], node.get("state") or "PENDING", node.get("targetUrl") or "-", bool(node.get("isRequired"))))
    return found


def protected(pull: dict) -> list[str]:
    """Returns:
        the status check contexts the base branch's protection requires, as
        a non-admin sees them.
    """
    rule = (pull.get("baseRef") or {}).get("refUpdateRule") or {}
    return [name for name in rule.get("requiredStatusCheckContexts") or [] if name]


def required(pull: dict) -> list[tuple[str, str, str]]:
    """Returns:
        (name, state, link) of every check on the head commit that is marked
        required or that the base branch's protection names.
    """
    names = set(protected(pull))
    return [(name, state, link) for name, state, link, marked in contexts(pull) if marked or name in names]


def checks(pull: dict) -> list[str]:
    names = dict.fromkeys(protected(pull))
    found = contexts(pull)
    reported = {name for name, _, _, _ in found}
    needed = {name for name, _, _ in required(pull)}
    failing = [f"check {name} {state.lower()} {link}" for name, state, link, _ in found if state not in GREEN and (name in needed or state not in QUIET)]
    missing = [f"check {name} missing -" for name in names if name not in reported]
    state = pull.get("mergeStateStatus") or "UNKNOWN"
    return [*failing, *missing, *([f"merge {state.lower()} -"] if state not in MERGEABLE else [])]


def threads(pull: dict) -> list[str]:
    lines = []
    for thread in pull["reviewThreads"]["nodes"]:
        if thread["isResolved"]:
            continue
        head = (thread["comments"]["nodes"] or [{}])[0]
        lines.append(f"thread {login(head)} {head.get('url', '-')} {first_line(head.get('body', ''))}")
    return lines


def answers(reply: str, item: dict) -> bool:
    url = item.get("url") or ""
    anchor = url.rpartition("#")[2] if "#" in url else ""
    if (url and url in reply) or (anchor and anchor in reply):
        return True
    lines = {line.strip() for line in (item.get("body") or "").splitlines() if line.strip()}
    return any(line.strip().startswith(">") and line.strip()[1:].strip() in lines for line in reply.splitlines())


def unanswered(pull: dict, side: set[str]) -> list[str]:
    posts = [(node.get("createdAt") or "", node, "comment") for node in pull["comments"]["nodes"]]
    posts += [(node.get("submittedAt") or "", node, "review") for node in pull["reviews"]["nodes"]]
    replies = [(at, node.get("body") or "") for at, node, _ in posts if login(node) in side and not first_line(node.get("body", "")).startswith(AGENT_NOTE)]
    return [f"{kind} {login(node)} {node.get('url', '-')} {first_line(node['body'])}" for at, node, kind in sorted(posts, key=lambda post: post[0])
            if login(node) not in side and first_line(node.get("body", "")) and not any(when > at and answers(body, node) for when, body in replies)]


def open_items(pull: dict, sides: list[str]) -> list[str]:
    return [*checks(pull), *threads(pull), *unanswered(pull, {login(pull), *sides})]


def target(command: str) -> tuple[str, int] | None:
    """Returns:
        (owner/repo, number) of the `gh pr merge` in command, None when it
        merges nothing; raises ValueError when the repository is not named.
    """
    words = shlex.split(command)
    at = next((index for index in range(len(words) - 2) if words[index:index + 3] == ["gh", "pr", "merge"]), None)
    if at is None:
        return None
    rest = words[at + 3:]
    for word in rest:
        if found := PR_URL.fullmatch(word):
            return found[1], int(found[2])
    repo = next((rest[index + 1] for index, word in enumerate(rest[:-1]) if word in ("--repo", "-R")), None)
    number = next((int(word) for word in rest if word.isdigit()), None)
    if repo is None or number is None or not REPO.fullmatch(repo):
        raise ValueError("a merge row names its pull request as a URL or as <number> --repo <owner/repo>")
    return repo, number


def merge_rows(command: str) -> list[str]:
    try:
        tokens = shlex.split(command)
    except ValueError:
        return []
    rows = []
    for start in [index + 2 for index, token in enumerate(tokens[:-1]) if Path(token).name == "operator.py" and tokens[index + 1] == "add"]:
        rest = tokens[start:]
        rest = rest[:next((index for index, word in enumerate(rest) if word in SEPARATORS or Path(word).name == "operator.py"), len(rest))]
        rows += [rest[index + 1] for index, word in enumerate(rest[:-1]) if word == "--command"]
    return rows


def cmd_gate(args: argparse.Namespace) -> int:
    if not REPO.fullmatch(args.repo):
        print(f"merge gate: {args.repo!r} is no owner/repo", file=sys.stderr)
        return 2
    try:
        items = open_items(fetch(args.repo, args.number), args.side)
    except Unanswered as error:
        print(f"merge gate: {error}", file=sys.stderr)
        return 2
    print(json.dumps(items, indent=1) if args.json else "\n".join(items or [f"green: {args.repo}#{args.number}"]))
    return 1 if items else 0


def cmd_hook(_args: argparse.Namespace) -> int:
    raw = sys.stdin.read()
    if "operator.py" not in raw or "merge" not in raw:
        return 0
    try:
        event = json.loads(raw)
    except ValueError:
        return 0
    command = ((event.get("tool_input") or {}) if isinstance(event, dict) else {}).get("command")
    for row in merge_rows(command if isinstance(command, str) else ""):
        try:
            found = target(row)
            items = [] if found is None else open_items(fetch(*found), [])
        except (ValueError, Unanswered) as error:
            print(f"kvb-git-pr-merge: {error}", file=sys.stderr)
            return 2
        if items:
            shown = "; ".join(items[:5])
            print(f"kvb-git-pr-merge: {found[0]}#{found[1]} is not ready: {shown}; answer or fix each item, then add the row again", file=sys.stderr)
            return 2
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Gate a pull request merge on green required checks and every comment answered (requirement 214).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("gate")
    p.add_argument("repo")
    p.add_argument("number", type=int)
    p.add_argument("--side", action="append", default=[])
    p.add_argument("--json", action="store_true")
    sub.add_parser("hook")
    args = parser.parse_args()
    return {"gate": cmd_gate, "hook": cmd_hook}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
