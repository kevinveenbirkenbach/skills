"""What merge_routine.py reads from GitHub, each call an argument list (requirement 433)."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Iterator
from typing import NamedTuple

import merge_gate as gate
from routine_text import squeezed

MORE = (
    ("author { login }", "author { __typename login }"),
    ("id isResolved comments(first: 1)", "id isResolved comments(first: 50)"),
    ("state isDraft", "title body authorAssociation isCrossRepository reviewDecision latestOpinionatedReviews(first: 50) { nodes { state } } state isDraft"),
)
JOB = re.compile(r"https://github\.com/[^/]+/[^/]+/actions/runs/([0-9]+)/job/([0-9]+)")
CHECKS = ".check_runs[] | {name, status, conclusion, url: .details_url, id, node: .node_id, notes: .output.annotations_count}"
NOTES = "query($ids: [ID!]!) { nodes(ids: $ids) { ... on CheckRun { databaseId annotations(first: 50) { nodes { message } } } } }"
BATCH = 50
STATUSES = ".statuses[] | {name: .context, state}"
FILES = '.[] | {{path: .filename, before: .previous_filename, moded: ((.filename + "\n" + (.patch // "")) | test({moded}))}}'
TREE = ".tree[] | {path}"
RUNS = ".workflow_runs[] | {id, status, head_sha, head_branch}"
ISSUES = '.[] | select(.pull_request == null and ((.body // "") | startswith("<!-- merge-routine:"))) | {number, url: .html_url, body, who: .author_association, type: .user.type}'
ALERT = "{level: .rule.security_severity_level, severity: .rule.severity}"
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z\s?")
LONGEST = 4000
GONE = ("HTTP 404", "HTTP 410")
QUIET = ("neutral", "skipped")
STATES = {"success": "passed", "pending": "running", "expected": "running"}


class Gone(gate.Unanswered):
    pass


def widened(query: str) -> str:
    """Returns:
        The query with what MORE asks on top.

    Raises:
        ValueError: the query no longer holds a part MORE replaces.
    """
    for part, wider in MORE:
        if part not in query:
            raise ValueError(f"the gate no longer asks for {part!r}, so the routine would miss what it adds there")
        query = query.replace(part, wider)
    return query


QUERY = widened(gate.QUERY)


class Check(NamedTuple):
    """Args:
        name: the check as GitHub shows it.
        state: passed, quiet (skipped or neutral), running, cancelled or red.
        job: its Actions job, 0 for a check of another app.
        run: the Actions run of the job, 0 without one.
        id: the check run, 0 for a commit status.
        notes: how many annotations it carries.
        node: the check run's node id, "" for a commit status.
    """

    name: str
    state: str
    job: int
    run: int
    id: int
    notes: int
    node: str

    @property
    def key(self) -> str:
        return squeezed(self.name)


def out(*argv: str) -> str:
    done = subprocess.run(["gh", *argv], capture_output=True, text=True, errors="replace", check=False)
    if done.returncode:
        line = gate.complaint(done.stderr, f"gh {argv[0]} exit {done.returncode}")
        raise (Gone if any(code in done.stderr for code in GONE) else gate.Unanswered)(line)
    return done.stdout


def rows(path: str, select: str) -> list[dict]:
    return [json.loads(line) for line in out("api", "--paginate", path, "--jq", select).splitlines() if line.strip()]


def fetch(repo: str, number: int) -> dict:
    return gate.ask(QUERY, repo, number)


def open_pulls(repo: str) -> list[int]:
    return sorted(int(item["number"]) for item in rows(f"repos/{repo}/pulls?state=open&per_page=100", ".[] | {number}"))


def files_of(repo: str, number: int, moded: str) -> list[dict]:
    """Args:
        moded: regex on the path and the changed lines of a file; a row says
            whether it matched, so no patch is kept.
    """
    return rows(f"repos/{repo}/pulls/{number}/files?per_page=100", FILES.format(moded=json.dumps(moded)))


def tree(repo: str, head: str, folder: str) -> list[str]:
    """Returns:
        Every path below folder in the commit, [] when the commit has no such
        folder.
    """
    try:
        return [item["path"] for item in rows(f"repos/{repo}/git/trees/{head}:{folder}?recursive=1", TREE)]
    except Gone:
        return []


def content(repo: str, head: str, path: str) -> str:
    """Returns:
        The file in the commit, "" when the commit does not hold it.
    """
    try:
        return out("api", "-H", "Accept: application/vnd.github.raw+json", f"repos/{repo}/contents/{path}?ref={head}")
    except Gone:
        return ""


def check_of(item: dict) -> Check:
    found = JOB.fullmatch(item["url"] or "")
    run, job = (int(found[1]), int(found[2])) if found else (0, 0)
    conclusion, notes = item["conclusion"], 0 if item["notes"] is None else int(item["notes"])
    if item["status"] != "completed":
        state = "running"
    else:
        state = "passed" if conclusion == "success" else "quiet" if conclusion in QUIET else "cancelled" if conclusion == "cancelled" else "red"
    return Check(item["name"], state, job, run, int(item["id"]), notes, item["node"])


def status_of(item: dict) -> Check:
    """Returns:
        The commit status as a check; every state GitHub adds counts as red.
    """
    state = "red"
    if item["state"] in STATES:
        state = STATES[item["state"]]
    return Check(item["name"], state, 0, 0, 0, 0, "")


def checks_of(repo: str, head: str) -> list[Check]:
    """Returns:
        Every check run and commit status of the commit, the oldest first, so
        two looks at one commit read the same logs in the same order.
    """
    runs = [check_of(item) for item in rows(f"repos/{repo}/commits/{head}/check-runs?per_page=100", CHECKS)]
    statuses = [status_of(item) for item in rows(f"repos/{repo}/commits/{head}/status?per_page=100", STATUSES)]
    return [*sorted(runs, key=lambda check: check.id), *statuses]


def annotations(checks: list[Check]) -> dict[int, list[str]]:
    """Returns:
        {check run: its messages}, BATCH check runs per call: a cancelled
        matrix leaves dozens.
    """
    asked, found = [check for check in checks if check.notes], {check.id: [] for check in checks}
    for start in range(0, len(asked), BATCH):
        ids = [word for check in asked[start:start + BATCH] for word in ("-f", f"ids[]={check.node}")]
        for node in json.loads(out("api", "graphql", "-f", f"query={NOTES}", *ids))["data"]["nodes"]:
            found[node["databaseId"]] = [each["message"] or "" for each in node["annotations"]["nodes"]]
    return found


def failed_steps(repo: str, check: Check) -> int:
    return int(out("api", f"repos/{repo}/actions/jobs/{check.job}", "--jq", '[.steps[]? | select(.conclusion == "failure")] | length'))


def alert(repo: str, number: int) -> str:
    """Returns:
        How bad the code scanning alert is, in GitHub's own word: its
        security severity, else its rule's severity.
    """
    found = json.loads(out("api", f"repos/{repo}/code-scanning/alerts/{number}", "--jq", ALERT))
    return found["level"] or found["severity"] or ""


def spoken(raw: Iterator[str]) -> Iterator[str]:
    """Returns:
        The log's lines, at most LONGEST characters each so no line stalls a
        pattern, without time stamp and colour, and without the
        command and environment a step echoes between `##[group]Run` and
        `##[endgroup]`: there the text of a command would prove itself.
    """
    echo = False
    for item in raw:
        line = STAMP.sub("", ANSI.sub("", item.lstrip("\ufeff")[:LONGEST])).rstrip()
        if line.startswith("##[group]Run "):
            echo = True
        elif line.startswith("##[endgroup]"):
            echo = False
        elif not echo:
            yield line


def log_lines(repo: str, job: int) -> Iterator[str]:
    """Returns:
        spoken() of the job's log as it streams in; Gone for a log GitHub no
        longer holds. Whoever stops early ends the download.
    """
    argv = ["gh", "api", "--allow-escape-sequences", f"repos/{repo}/actions/jobs/{job}/logs"]
    with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        try:
            yield from spoken(raw.decode("utf-8", "replace") for raw in process.stdout)
            error = process.stderr.read().decode("utf-8", "replace")
            if process.wait():
                raise (Gone if any(code in error for code in GONE) else gate.Unanswered)(gate.complaint(error, f"no log of job {job}"))
        finally:
            process.kill()


def cancel_runs(repo: str, head: str, base: str) -> tuple[list[int], list[str]]:
    """Returns:
        The unfinished Actions runs of exactly this commit that were asked to
        stop, never one of the target branch, and an error per run that
        refused.
    """
    stopped, errors = [], []
    for run in rows(f"repos/{repo}/actions/runs?head_sha={head}&per_page=100", RUNS):
        if run["status"] == "completed" or run["head_sha"] != head or run["head_branch"] == base:
            continue
        try:
            out("run", "cancel", str(int(run["id"])), "--repo", repo)
            stopped.append(int(run["id"]))
        except gate.Unanswered as error:
            errors.append(f"run {run['id']} goes on: {error}")
    return stopped, errors
