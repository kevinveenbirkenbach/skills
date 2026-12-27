#!/usr/bin/env python3
"""
Args:
    gate <owner/repo> <number> [--side <login> ...] [--json]: one GraphQL
        query; exit 0 when every check on the head commit is green (a
        skipped one passes only outside the required set), every context the
        base branch requires (refUpdateRule) has reported on the head commit,
        its workflow runs ended well and one passed (unended()),
        mergeStateStatus is CLEAN or HAS_HOOKS, or BLOCKED by nothing but
        LOCK, which spares the operator (held()), every review thread is
        resolved, and every top-level comment and review body by someone
        outside the PR's side has a later comment or review from that side that
        links it (its URL or #anchor) or quotes one of its lines (a "> " line).
        The side is the PR's author plus each --side login. A post whose first
        line starts with AGENT_NOTE answers nothing. A cloud agent's pull
        request names the five skills of cloud_duty.py for its last commit;
        their notes are printed even when green, with --json on stderr. A
        scan the review on this host left to GitHub is judged (scan_duty.py).
        Else
        exit 1, one line per open item: kind, author or check, link, first line.
    hook: the pre-bash entry of hooks.py; refuses an `operator.py add` whose
        --command merges (merge_row.py) while the gate of a pull request it
        merges fails, or without the gated commit in --match-head-commit: the
        operator's login passes every rule, so nothing else binds the row to
        what was read here.

Exit codes:
    0 green; 1 open items; 2 a bad argument or gh failed to answer.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud_duty
import merge_row
import scan_duty

login = cloud_duty.author
GREEN = ("SUCCESS", "NEUTRAL")
QUIET = ("SKIPPED",)
MERGEABLE = ("CLEAN", "HAS_HOOKS")
BLOCKED = "merge blocked -"
NONE_RAN = "run none on {} missing -"
MERGE = ["gh", "pr", "merge"]
ADMIN, PINNED = "--admin", merge_row.PINNED
PR_URL, REPO = merge_row.PR_URL, merge_row.REPO
LOCK = "cloud-agents: main only through a pull request"
HOLDS = ("update", "pull_request")
KEPT = ("creation", "deletion", "non_fast_forward")
AT_PUSH = ("file_path_restriction", "file_extension_restriction", "max_file_path_length", "max_file_size")
# Exception: GitHub turns the last wish on by itself, and it asks for nothing while the approval count is 0.
READ_HERE = ("allowed_merge_methods", "dismiss_stale_reviews_on_push", "dismissal_restriction", "required_review_thread_resolution", "require_extra_approval_for_unattributed_changes")
CLASSIC = ("requiredApprovingReviewCount", "requiresCodeOwnerReviews", "requiresLinearHistory", "requiresSignatures")
ENDED = ("success", "neutral")
TRIED = ("pull_request", "push", "workflow_dispatch")
LATELY = timedelta(days=30)
GH_SECONDS = 30
AGENT_NOTE = "🤖 Agent"
FULL = 100
FIRST_LINE = 120
QUERY = """query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      author { login } headRefName mergeStateStatus mergeable reviewDecision
      state isDraft headRefOid additions deletions changedFiles baseRefName baseRepository { defaultBranchRef { name } } baseRef { refUpdateRule { requiredStatusCheckContexts requiredApprovingReviewCount requiresCodeOwnerReviews requiresLinearHistory requiresSignatures } }
      threadTotal: reviewThreads { totalCount } commentTotal: comments { totalCount } reviewTotal: reviews { totalCount }
      commits(last: 1) { nodes { commit { tree { oid } author { email } signature { isValid wasSignedByGitHub } statusCheckRollup { state contexts(first: 100) { nodes {
        __typename
        ... on CheckRun { name status conclusion detailsUrl isRequired(pullRequestNumber: $number) checkSuite { app { databaseId } } }
        ... on StatusContext { context state targetUrl isRequired(pullRequestNumber: $number) }
      } } } } } }
      reviewThreads(first: 100) { pageInfo { hasNextPage } nodes { id isResolved comments(first: 1) { nodes { author { login } url body } } } }
      comments(first: 100) { nodes { databaseId author { login } editor { login } url body createdAt updatedAt } }
      reviews(first: 100) { nodes { author { login } url body submittedAt } }
    }
  }
}"""


class Unanswered(Exception):
    pass


def first_line(text: str) -> str:
    return next((line.strip() for line in (text or "").splitlines() if line.strip()), "")[:FIRST_LINE]


def complaint(stderr: str, silent: str) -> str:
    """Returns:
        first_line() of stderr, silent when it says nothing.
    """
    said = first_line(stderr)
    return said if said else silent


def answer(argv: list[str]) -> subprocess.CompletedProcess:
    """Raises:
        Unanswered: gh said nothing within GH_SECONDS.
    """
    try:
        return subprocess.run(argv, capture_output=True, text=True, check=False, timeout=GH_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise Unanswered(f"GitHub gave no answer within {GH_SECONDS} s") from error


def ask(query: str, repo: str, number: int) -> dict:
    """Args:
        query: QUERY, or one that asks the same pull request for more.

    Returns:
        The pullRequest object of the answer.
    """
    owner, name = repo.split("/", 1)
    argv = ["gh", "api", "graphql", "-f", f"query={query}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"number={number}"]
    done = answer(argv)
    try:
        pull = json.loads(done.stdout)["data"]["repository"]["pullRequest"]
    except (ValueError, KeyError, TypeError) as error:
        raise Unanswered(complaint(done.stderr, f"no pull request {repo}#{number}")) from error
    if pull is None:
        raise Unanswered(f"no pull request {repo}#{number}")
    return pull


def fetch(repo: str, number: int) -> dict:
    return ask(QUERY, repo, number)


def unread(pull: dict) -> list[str]:
    """Returns:
        One item when the pull request holds more talk than one answer of
        GitHub carries, so some of it was never read.
    """
    if any(pull[name]["totalCount"] > FULL for name in ("threadTotal", "commentTotal", "reviewTotal")):
        return [f"merge full: more than {FULL} threads, comments or reviews, the rest was never read -"]
    return []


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


def failing(pull: dict) -> list[str]:
    needed = {name for name, _, _ in required(pull)}
    return [f"check {name} {state.lower()} {link}" for name, state, link, _ in contexts(pull) if state not in GREEN and (name in needed or state not in QUIET)]


def checks(pull: dict) -> list[str]:
    reported = {name for name, _, _, _ in contexts(pull)}
    missing = [f"check {name} missing -" for name in dict.fromkeys(protected(pull)) if name not in reported]
    state = pull["mergeStateStatus"]
    return [*failing(pull), *missing, *([f"merge {state.lower()} -"] if state not in MERGEABLE else [])]


def rest(path: str) -> dict | list:
    """Args:
        path: a path of GitHub's REST API that only reads.
    """
    done = answer(["gh", "api", path])
    if done.returncode:
        raise Unanswered(f"{path}: {first_line(done.stderr)}")
    return json.loads(done.stdout)


def told(run: dict) -> str:
    return f"run {run['name']} {run['conclusion'] if run['conclusion'] else run['status']} {run['html_url']}"


def tried(runs: list[dict]) -> bool:
    return any(run["conclusion"] == "success" and run["event"] in TRIED for run in runs)


def lately(repo: str) -> bool:
    """Returns:
        Whether pull requests ran workflows there within LATELY.
    """
    since = (datetime.now(UTC) - LATELY).date().isoformat()
    return bool(rest(f"repos/{repo}/actions/runs?event=pull_request&created=%3E%3D{since}&per_page=1")["total_count"])


def unended(repo: str, head: str) -> list[str]:
    """Returns:
        One line per workflow whose newest run for the head commit has not
        ended well, also one that never started or has no job yet and so
        shows no check, and one when no run passed there although the
        repository lately ran workflows for pull requests. A skipped run
        tested nothing, so it hides no older one, and one for another
        event than TRIED did not test the commit.
    """
    answer = rest(f"repos/{repo}/actions/runs?head_sha={head}&per_page={FULL}")
    runs = [run for run in answer["workflow_runs"] if run["conclusion"] != "skipped"]
    newest = {(run["workflow_id"], run["event"]): run for run in reversed(runs)}
    lines = [told(run) for run in newest.values() if run["conclusion"] not in ENDED]
    if answer["total_count"] > FULL:
        lines.append(f"run more than {FULL} on {head[:12]} unread -")
    return lines if tried(runs) or not lately(repo) else [*lines, NONE_RAN.format(head[:12])]


def passed(pull: dict) -> set[tuple[str, int | None]]:
    """Returns:
        (name, number of the app that reported it) of every green check, and
        each name once more with None, for a rule that names no app. A commit
        status does not say which app set it.
    """
    commits = pull["commits"]["nodes"]
    rollup = commits[0]["commit"]["statusCheckRollup"] if commits else None
    nodes = [node for node in (rollup["contexts"]["nodes"] if rollup else []) if node["__typename"] == "CheckRun"]
    named = {(node["name"], node["checkSuite"]["app"]["databaseId"]) for node in nodes if node["conclusion"] in GREEN}
    return named | {(name, None) for name, state, _, _ in contexts(pull) if state in GREEN}


def behind(repo: str, pull: dict) -> bool:
    return bool(rest(f"repos/{repo}/compare/{pull['baseRefName']}...{pull['headRefOid']}?per_page=1")["behind_by"])


def fulfilled(repo: str, rule: dict, pull: dict) -> bool:
    """Returns:
        Whether a rule of the base branch asks a merge for nothing but what
        this gate reads itself or GitHub checked AT_PUSH of the branch; a
        kind or a wish it does not know counts as open.
    """
    asked = rule.get("parameters") or {}
    if rule["type"] == "required_status_checks":
        wanted = {(check["context"], check.get("integration_id")) for check in asked["required_status_checks"]}
        return wanted <= passed(pull) and not (asked["strict_required_status_checks_policy"] and behind(repo, pull))
    if rule["type"] == "pull_request":
        return not any(value for name, value in asked.items() if name not in READ_HERE)
    return rule["type"] in (*KEPT, *AT_PUSH)


def hidden(pull: dict) -> list[str]:
    """Returns:
        What GitHub would say with a state of its own if the lock did not
        answer BLOCKED first.
    """
    commits = pull["commits"]["nodes"]
    rollup = commits[0]["commit"]["statusCheckRollup"] if commits else None
    classic = (pull["baseRef"] or {}).get("refUpdateRule") or {}
    said = {
        f"it is {pull['mergeable'].lower()}": pull["mergeable"] != "MERGEABLE",
        "it is a draft": pull["isDraft"],
        "a review asks for changes": pull["reviewDecision"] == "CHANGES_REQUESTED",
        "not every check is green": bool(rollup) and rollup["state"] != "SUCCESS",
        f"it has more than {FULL} review threads": pull["reviewThreads"]["pageInfo"]["hasNextPage"],
        "the older branch protection asks for more": any(classic.get(name) for name in CLASSIC),
    }
    return [words for words, true in said.items() if true]


def beside(repo: str, pull: dict) -> list[dict] | None:
    """Returns:
        The rules of the base branch beside the ones LOCK holds, None when
        LOCK does not block there.
    """
    locks = {row["id"] for row in rest(f"repos/{repo}/rulesets?includes_parents=true&per_page={FULL}") if row["name"] == LOCK}
    rules = rest(f"repos/{repo}/rules/branches/{pull['baseRefName']}?per_page={FULL}")
    own = [rule for rule in rules if rule["ruleset_id"] in locks and rule["type"] in HOLDS]
    return [rule for rule in rules if rule not in own] if "update" in {rule["type"] for rule in own} else None


def held(repo: str, pull: dict) -> list[str]:
    """Returns:
        One line per reason behind BLOCKED, none when only LOCK blocks,
        which holds for everybody but the operator, who runs the merge: it
        must hold the base branch by a rule that blocks, every other rule
        there must be fulfilled(), and nothing may be hidden() behind it.
    """
    others = beside(repo, pull)
    if others is None:
        return [BLOCKED]
    reasons = [*hidden(pull), *(f"the rule {rule['type']} is open" for rule in others if not fulfilled(repo, rule, pull))]
    return [f"merge blocked: {reason} -" for reason in dict.fromkeys(reasons)]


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


def posts_of(pull: dict) -> list[tuple[str, str, dict]]:
    """Returns:
        (time, kind, node) of every comment and review body, oldest first.
    """
    comments = [(node.get("createdAt") or "", "comment", node) for node in pull["comments"]["nodes"]]
    reviews = [(node.get("submittedAt") or "", "review", node) for node in pull["reviews"]["nodes"]]
    return sorted([*comments, *reviews], key=lambda post: post[0])


def asks(node: dict, side: set[str]) -> bool:
    """Returns:
        Whether somebody outside side wrote text there that is no message of
        the operator to a cloud agent.
    """
    return login(node) not in side and bool(first_line(node.get("body", ""))) and not cloud_duty.message(node)


def open_posts(pull: dict, side: set[str]) -> list[tuple[str, dict]]:
    """Returns:
        (kind, node) of every comment and review body from outside side that
        no later post of that side answers, oldest first.
    """
    posts = posts_of(pull)
    replies = [(at, node.get("body") or "") for at, _, node in posts if login(node) in side and not first_line(node.get("body", "")).startswith(AGENT_NOTE)]
    return [(kind, node) for at, kind, node in posts if asks(node, side) and not any(when > at and answers(body, node) for when, body in replies)]


def unanswered(pull: dict, side: set[str]) -> list[str]:
    return [f"{kind} {login(node)} {node.get('url', '-')} {first_line(node['body'])}" for kind, node in open_posts(pull, side)]


def open_items(pull: dict, sides: list[str]) -> list[str]:
    return [*checks(pull), *threads(pull), *unanswered(pull, {login(pull), *sides}), *cloud_duty.refusals(pull)]


def every_item(repo: str, pull: dict, sides: list[str]) -> list[str]:
    """Returns:
        open_items(), unread() talk and what only more questions to GitHub
        tell: unended() runs, and the reasons behind BLOCKED instead of the
        bare word.
    """
    items = open_items(pull, sides)
    try:
        return [*unread(pull), *scan_duty.owed(repo, pull), *(item for item in items if item != BLOCKED), *unended(repo, pull["headRefOid"]), *(held(repo, pull) if BLOCKED in items else [])]
    except (LookupError, TypeError, ValueError) as error:
        raise Unanswered(f"{repo}: GitHub answered in a shape this gate does not know ({error!r})") from error


def cmd_gate(args: argparse.Namespace) -> int:
    if not REPO.fullmatch(args.repo):
        print(f"merge gate: {args.repo!r} is no owner/repo", file=sys.stderr)
        return 2
    try:
        pull = fetch(args.repo, args.number)
        items, notes = every_item(args.repo, pull, args.side), cloud_duty.notes(pull)
    except Unanswered as error:
        print(f"merge gate: {error}", file=sys.stderr)
        return 2
    print(json.dumps(items, indent=1) if args.json else "\n".join(items or [f"green: {args.repo}#{args.number}"]))
    print("".join(f"{note}\n" for note in notes), end="", file=sys.stderr if args.json else sys.stdout)
    return 1 if items else 0


def refusal(row: str) -> str | None:
    """Args:
        row: the command of an operator row.

    Returns:
        Why it may not be added, None when every merge in it is ready.
    """
    try:
        for merge in merge_row.targets(row):
            pull = fetch(merge.repo, merge.number)
            items = every_item(merge.repo, pull, [])
            if merge.pinned != pull["headRefOid"]:
                items.append(f"the row has to name the commit this gate read: {PINNED} {pull['headRefOid']}")
            if items:
                return f"{merge.repo}#{merge.number} is not ready: {'; '.join(items[:5])}; answer or fix each item, then add the row again"
    except (LookupError, TypeError, AttributeError, ValueError, OSError, Unanswered) as error:
        return str(error) if isinstance(error, (ValueError, Unanswered)) else f"the gate could not read the pull request ({error!r})"
    return None


def cmd_hook(_args: argparse.Namespace) -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    command = ((event.get("tool_input") or {}) if isinstance(event, dict) else {}).get("command")
    if not isinstance(command, str) or not merge_row.suspicious(command):
        return 0
    try:
        rows = merge_row.merge_rows(command)
    except ValueError as error:
        print(f"kvb-git-pr-merge: {error}", file=sys.stderr)
        return 2
    reason = next(filter(None, map(refusal, rows)), None)
    if reason:
        print(f"kvb-git-pr-merge: {reason}", file=sys.stderr)
    return 2 if reason else 0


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
