"""One look at a watched repository: what is open and who is told (requirement 466)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

PAUSE = 540
ANSWER_SECONDS = 60
HOURS = 30
FULL = 100
SHOWN = 12
TITLES = {
    "main": "RED ON THE DEFAULT BRANCH",
    "hotfix": "HOTFIX NEEDS YOU",
    "comment": "OPEN COMMENT",
    "report": "FAILURE REPORT",
    "red": "RED JOB ON A PULL REQUEST",
    "conflict": "CONFLICT WITH THE DEFAULT BRANCH",
    "issue": "NEW ISSUE",
}
KINDS = [*TITLES]
URGENT = ("main", "hotfix")
ASKED = ("thread ", "comment ")
HOTFIX, BLOCKED, FAILURE = "🚑 hotfix", "🚧 blocked", "💥 ci-failure"
FOUND_BY_TOOL = "vulnerability"
TRUSTED = ("OWNER", "MEMBER", "COLLABORATOR")
PERSON, ROBOT = "User", "Bot"
GHOST = "ghost"
PUSH, BY_HAND = "push", "workflow_dispatch"
GREEN, FAILED = "success", ("failure", "timed_out", "startup_failure")
OVER = ("done", "stopped")
HELPER = "subagent"
FOREIGN = re.compile(r"[^A-Za-z0-9._/:#-]+")
WORD_LIMIT = 90
PULLS = """query($owner: String!, $name: String!) { viewer { login } repository(owner: $owner, name: $name) { defaultBranchRef { name }
pullRequests(states: OPEN, first: 100, orderBy: {field: CREATED_AT, direction: DESC}) { totalCount nodes {
number isDraft mergeable headRefOid headRefName isCrossRepository authorAssociation author { __typename login } labels(first: 20) { nodes { name } }
comments(last: 30) { nodes { id author { __typename login } } }
reviewThreads(last: 100) { nodes { id isResolved path line comments(last: 1) { nodes { author { __typename login } } } } } } } } }"""
RUNS = ".workflow_runs[] | {id, workflow_id, name, event, status, conclusion, run_attempt, head_branch, head_sha, home: .head_repository.full_name}"
RED = '.jobs[] | select(.conclusion == "failure" or .conclusion == "timed_out") | [.id, .name] | @tsv'
ISSUES = ".[] | {number, title, labels, user, pull_request} | with_entries(select(.value != null))"


class Silent(Exception):
    pass


def github(*words: str) -> list[str]:
    """Exception: a stranger may write a sign that str.splitlines() takes
    for the end of a line, so only the line feed ends one here.

    Returns:
        The lines gh printed.

    Raises:
        Silent: gh gave no answer; its first line says why.
    """
    try:
        done = subprocess.run(["gh", "api", *words], capture_output=True, text=True, check=False, timeout=ANSWER_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise Silent(f"no answer within {ANSWER_SECONDS} s") from error
    if done.returncode:
        raise Silent(done.stderr.strip().partition("\n")[0][:FULL].encode("ascii", "backslashreplace").decode())
    return [line for line in done.stdout.split("\n") if line]


def word(text: str) -> str:
    """Returns:
        The end of what a stranger wrote as one word, so that it stands in a
        message as a name and never as a line of its own.
    """
    return FOREIGN.sub("_", text).strip("_")[-WORD_LIMIT:]


def item(kind: str, text: str, pull: dict | None = None) -> dict:
    """Args:
        text: own words and word() of foreign ones.
        pull: the pull request the finding belongs to, whose number and
            branch decide who is told; without one the repository's owner is.
    """
    return {"kind": kind, "text": text, "number": pull["number"] if pull else None, "branch": pull["headRefName"] if pull else None}


def labels_of(entry: dict) -> set[str]:
    return {label["name"] for label in entry["labels"]["nodes"]}


def login(entry: dict) -> str:
    return entry["author"]["login"] if entry["author"] else GHOST


def waits(pull: dict) -> bool:
    return not pull["isDraft"] and BLOCKED not in labels_of(pull)


def ours(pull: dict, lines: dict) -> bool:
    """Args:
        lines: the line per pull request number that tend.py owner set.

    Returns:
        Whether somebody with a right to write or a robot opened it, or a line
        took it. A branch in the repository itself needs that right.
    """
    author = pull["author"]
    trusted = not pull["isCrossRepository"] or pull["authorAssociation"] in TRUSTED or (author is not None and author["__typename"] == ROBOT)
    return trusted or str(pull["number"]) in lines


def of_threads(pull: dict, me: str) -> Iterator[tuple[str, str]]:
    """Returns:
        Key and text of each open thread somebody else than me wrote in last.
    """
    for thread in pull["reviewThreads"]["nodes"]:
        writers = [login(comment) for comment in thread["comments"]["nodes"]]
        if not thread["isResolved"] and writers not in ([], [me]):
            place = f"{thread['path']}:{thread['line']}" if thread["line"] else thread["path"]
            yield f"thread {thread['id']}", word(place)


def of_comments(pull: dict, me: str) -> Iterator[tuple[str, str]]:
    """Returns:
        Key and text of each comment of a person after the last one of me.
    """
    talk = pull["comments"]["nodes"]
    answered = max((at for at, comment in enumerate(talk) if login(comment) == me), default=-1)
    for comment in talk[answered + 1 :]:
        if comment["author"] and comment["author"]["__typename"] == PERSON:
            yield f"comment {comment['id']}", "below the text"


def of_talk(pull: dict, me: str) -> dict:
    """Args:
        me: the login the lines write with.
    """
    kind = "hotfix" if HOTFIX in labels_of(pull) else "comment"
    return {key: item(kind, f"#{pull['number']} {text}", pull) for key, text in (*of_threads(pull, me), *of_comments(pull, me))}


def of_pull(pull: dict, me: str) -> dict:
    urgent = " (hotfix)" if HOTFIX in labels_of(pull) else ""
    conflict = {f"conflict {pull['number']}": item("conflict", f"#{pull['number']}{urgent}", pull)} if pull["mergeable"] == "CONFLICTING" else {}
    return {**of_talk(pull, me), **conflict}


def began(run: dict) -> bool:
    """Returns:
        Whether the run says something: it runs, it ended green or red, or it
        is a second try, which takes the place of the first while it waits.
    """
    return run["status"] == "in_progress" or run["conclusion"] in (GREEN, *FAILED) or (run["status"] != "completed" and run["run_attempt"] > 1)


def newest(runs: list[dict], heads: dict, default: str) -> tuple[list[dict], list[dict]]:
    """Args:
        runs: newest first.
        heads: the open pull request of each head commit.
        default: the default branch.

    Returns:
        Per workflow the newest run that a push started on the default
        branch, and per workflow and event the newest one on each head, by
        the repository the head lies in, as anybody may start a green one of
        the same commit from a fork. Runs started by hand count as the same
        only with the same name, which holds what they test.
    """
    landed, last = {}, {}
    for run in filter(began, reversed(runs)):
        if run["event"] == PUSH and run["head_branch"] == default:
            landed[run["workflow_id"]] = run
        elif run["head_sha"] in heads:
            last[run["head_sha"], run["home"], run["workflow_id"], run["event"], run["name"] if run["event"] == BY_HAND else None] = run
    return [*landed.values()], [*last.values()]


def of_runs(runs: list[dict], pulls: list[dict], default: str) -> list[tuple[dict, dict]]:
    """Args:
        runs: newest first.
        default: the default branch.

    Returns:
        (run, what a red job of it is) of every run of newest() that is not
        green.
    """
    heads = {pull["headRefOid"]: pull for pull in pulls}
    landed, last = newest(runs, heads, default)
    picked = [(run, item("main", word(default))) for run in landed]
    for run in last:
        pull = heads[run["head_sha"]]
        picked.append((run, item("hotfix" if HOTFIX in labels_of(pull) else "red", f"#{pull['number']}", pull)))
    return [(run, about) for run, about in picked if run["conclusion"] != GREEN]


def red_jobs(repo: str, run: dict, about: dict) -> dict:
    """Returns:
        By key each red job of the run, or the run itself when it is red
        without one, as GitHub could not start it.
    """
    rows = [line.split("\t", 1) for line in github("--paginate", f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100", "--jq", RED)]
    if not rows and run["conclusion"] in FAILED:
        return {f"run {run['id']}": {**about, "text": f"{about['text']} run {run['id']} is red without a red job"}}
    return {f"job {job}": {**about, "text": f"{about['text']} job {job} {word(name.rpartition('/')[2])}"} for job, name in rows}


def of_issues(issues: list[dict]) -> dict:
    """Args:
        issues: the open issues as the REST API lists them, pull requests too.

    Returns:
        By key each report of a failed run, whose title is told only when a
        robot wrote it, and each other issue by its number alone.
    """
    found = {}
    for issue in issues:
        names, number = {label["name"] for label in issue["labels"]}, f"#{issue['number']}"
        if "pull_request" in issue or any(FOUND_BY_TOOL in name for name in names):
            continue
        report = FAILURE in names
        told = report and issue["user"] is not None and issue["user"]["type"] == ROBOT
        found[f"issue {issue['number']}"] = item("report" if report else "issue", f"{number} {word(issue['title'].rpartition(': ')[2])}" if told else number)
    return found


def answers(repo: str) -> tuple[dict, list[dict], list[dict]]:
    """Returns:
        What GitHub says of the open pull requests, the runs of the last
        HOURS, newest first, and the open issues.

    Raises:
        Silent: one of the questions got no answer.
    """
    owner, name = repo.split("/", 1)
    since = (datetime.now(UTC) - timedelta(hours=HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with ThreadPoolExecutor(3) as pool:
        pulls = pool.submit(github, "graphql", "-f", f"query={PULLS}", "-f", f"owner={owner}", "-f", f"name={name}")
        runs = pool.submit(github, "--paginate", f"repos/{repo}/actions/runs?per_page=100&created=%3E%3D{since}", "--jq", RUNS)
        issues = pool.submit(github, "--paginate", f"repos/{repo}/issues?state=open&per_page=100", "--jq", ISSUES)
        return json.loads("".join(pulls.result()))["data"], [json.loads(line) for line in runs.result()], [{"user": None, **json.loads(line)} for line in issues.result()]


def of_jobs(repo: str, wanted: list[tuple[dict, dict]]) -> dict:
    """Args:
        wanted: what of_runs() picked.
    """
    with ThreadPoolExecutor(4) as pool:
        return {key: job for jobs in pool.map(lambda pair: red_jobs(repo, *pair), wanted) for key, job in jobs.items()}


def of_strangers(pulls: list[dict], lines: dict) -> dict:
    return {f"pull {pull['number']}": item("issue", f"#{pull['number']} is a pull request of a stranger") for pull in pulls if not ours(pull, lines)}


def collect(repo: str, lines: dict) -> tuple[dict, set[str]]:
    """Args:
        lines: the line per pull request number that tend.py owner set.

    Returns:
        Everything open in the repository by key, and the keys nobody knows
        yet, as GitHub still works out whether there is a conflict.

    Raises:
        Silent: one of the questions got no answer, so nothing may count as gone.
    """
    answer, runs, issues = answers(repo)
    held = answer["repository"]
    if held["pullRequests"]["totalCount"] > FULL:
        print(f"tend: {repo} watch: {held['pullRequests']['totalCount']} pull requests are open, only the newest {FULL} are looked at", file=sys.stderr)
    asked = [pull for pull in held["pullRequests"]["nodes"] if waits(pull)]
    nodes = [pull for pull in asked if ours(pull, lines)]
    found = {**of_issues(issues), **of_strangers(asked, lines)}
    for pull in nodes:
        found.update(of_pull(pull, answer["viewer"]["login"]))
    found.update(of_jobs(repo, of_runs(runs, nodes, held["defaultBranchRef"]["name"])))
    return found, {f"conflict {pull['number']}" for pull in nodes if pull["mergeable"] == "UNKNOWN"}


def joined(old: dict, found: dict, unsure: set[str], now: float) -> dict:
    """Args:
        unsure: the keys nobody knows now, which stay as they were.

    Returns:
        What is open now, each with its first sight, whether it was told and
        its line then, None for a new one; what is gone falls out.
    """
    new = {"first": now, "told": False, "line": None}
    kept = {key: old[key] for key in unsure if key in old}
    return {key: {**new, **{name: old[key][name] for name in new if key in old}, **entry} for key, entry in {**kept, **found}.items()}


def ranked(items: dict) -> list[dict]:
    return sorted(items.values(), key=lambda entry: (KINDS.index(entry["kind"]), entry["first"], entry["text"]))


def named(place: str, repo: str) -> bool:
    return f"/{repo}/".lower() in f"/{place.removesuffix('.git')}/".replace(":", "/").lower()


def remotes(folder: str) -> list[str]:
    done = subprocess.run(["git", "-C", folder, "config", "--get-regexp", r"^remote\..*\.url$"], capture_output=True, text=True, check=False)
    return [line.partition(" ")[2] for line in done.stdout.splitlines()]


def works_on(row: dict, repo: str, branch: str | None) -> bool:
    """Args:
        row: a row of the task register; the repository it names decides,
            else its folder, by its path or by a remote of the clone there.
    """
    if branch is None or row.get("branch") != branch or row.get("status") in OVER:
        return False
    if row.get("repo") or not row.get("workdir"):
        return named(row.get("repo") or "", repo)
    return named(row["workdir"], repo) or any(named(url, repo) for url in remotes(row["workdir"]))


def line_of(found: dict, repo: str, entry: dict, register: dict) -> str:
    """Args:
        entry: the repository's row of the registry with owner and lines.
        register: the task register.

    Returns:
        Who is told: the set line, else the worker of an open task on this
        branch who is no helper, else the owner of the repository.
    """
    if str(found["number"]) in entry["lines"]:
        return entry["lines"][str(found["number"])]["to"]
    workers = [row["worker"] for row in register.values() if row.get("worker") and works_on(row, repo, found["branch"])]
    return next((worker for worker in workers if not worker.startswith(HELPER)), entry["owner"])


def sentences(repo: str, mine: list[dict]) -> Iterator[str]:
    """Args:
        mine: what is new for one line, the most urgent first.
    """
    shown = mine[:SHOWN]
    for kind in KINDS:
        texts = [entry["text"] for entry in shown if entry["kind"] == kind]
        if texts:
            yield f"{TITLES[kind]}: {', '.join(texts)}."
    if len(mine) > SHOWN:
        yield f"And {len(mine) - SHOWN} more, see tend.py open {repo}."
    if any(entry["number"] for entry in shown):
        yield f"Not yours: tend.py owner {repo} NUMBER --to LINE."


def messages(repo: str, items: dict, clock: str) -> list[tuple[str, bool, str]]:
    """Args:
        items: what is open, each with the line it is told to.

    Returns:
        (line, urgent, text), one per line with something new, the most
        urgent first in the text.
    """
    fresh = ranked({key: entry for key, entry in items.items() if not entry["told"]})
    out = []
    for line in dict.fromkeys(entry["line"] for entry in fresh):
        mine = [entry for entry in fresh if entry["line"] == line]
        out.append((line, mine[0]["kind"] in URGENT, " ".join([f"WATCH {repo} {clock} UTC, new for {line}, first things first.", *sentences(repo, mine)])))
    return out


def told(key: str, found: dict, state: dict, lines: dict) -> bool:
    """Args:
        found: the item as joined() made it.
        state: what the last look left, {} before the first one.
        lines: the line per pull request number that tend.py owner set, with
            the time it did.

    Returns:
        Whether the item counts as told: it went out, or it stood there at
        the first look and nobody waits for an answer to it, a conflict
        too that GitHub names only later. Given to a line since the last look
        it goes out once more.
    """
    given = lines.get(str(found["number"]))
    if state and given and given["at"] > state["at"]:
        return False
    stood = not state or (found["line"] is None and key in state["unsure"])
    return found["told"] or (stood and not key.startswith(ASKED))


def look(repo: str, entry: dict, state: dict, register: dict, now: float) -> dict:
    """Args:
        entry: the repository's row of the registry with owner and lines.
        state: what the last look left, {} before the first one.

    Returns:
        The new state, whose items not told yet are for deliver().
    """
    found, unsure = collect(repo, entry["lines"])
    items = joined(state["items"] if state else {}, found, unsure, now)
    for key, one in items.items():
        one.update(told=told(key, one, state, entry["lines"]), line=line_of(one, repo, entry, register))
    return {"at": now, "items": items, "unsure": sorted(unsure & set(state["unsure"]) if state else unsure)}


def deliver(repo: str, owner: str, state: dict, send: Callable[[str, bool, str], bool]) -> None:
    """Args:
        state: what look() returned; what went out counts as told in it. A
            message that did not reach its line goes to the owner; one nobody
            got is new again next time.
        send: tells a line and returns whether it reached one that lives.
    """
    for line, urgent, text in messages(repo, state["items"], datetime.fromtimestamp(state["at"], UTC).strftime("%H:%M")):
        if not send(line, urgent, text) and (line == owner or not send(owner, urgent, text)):
            print(f"tend: {repo} watch: no session of {line} or {owner} took the news, the next look sends it again", file=sys.stderr)
            continue
        for one in state["items"].values():
            one["told"] = one["told"] or one["line"] == line


def listing(items: dict, now: float) -> str:
    return "\n".join(f"{TITLES[entry['kind']]}\t{(now - entry['first']) / 3600:.1f} h\t{entry['line']}\t{entry['text']}" for entry in ranked(items))
