"""The gh of a cloud session for track.py, wait.py and ci_failures.py.

GitHub refuses GraphQL there, and with it `gh pr`, `gh issue` and `gh repo
view`, and it answers for the repository of the session only. gh() takes the
argv those scripts hand to gh and answers it through `gh api` GETs alone.

Environment:
    CLAUDE_CODE_REMOTE: `true` marks a cloud session; without it no caller
        comes here.
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory the
        kvb-org-organize councilroot.py resolves; its rest/ directory keeps
        each answer with its ETag, so a look without news costs no request of
        the rate limit, and each job log, which never changes again.

Output:
    Notes go to stderr as `rest: <note>`, each once per process: whether a run
    is red, green or still going, since an acked line stays quiet on the next
    commit too; a commit without a run and a run whose jobs were all skipped
    checked nothing.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import importlib.util
import itertools
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from types import ModuleType

COUNCILROOT = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "councilroot.py"
CALL_SECONDS = 540
LOOK_SECONDS = 240
START = time.monotonic()
FULL_PAGE = 100
ESCAPES = "--allow-escape-sequences"
MARK = "](https://claude.ai/code)"
SESSION = "this session"
RED = ("failure", "cancelled", "timed_out")
NAMED = 5
STATUS = re.compile(r"HTTP/[\d.]+ (\d{3})")
ETAG = re.compile(r"^etag:[ \t]*(\S+(?: \S+)*)", re.IGNORECASE | re.MULTILINE)
BLANK = re.compile(r"\r?\n\r?\n")
PER_PAGE = re.compile(r"[?&]per_page=(\d+)")
SIGNED = re.compile(r"(https://[^/\s\"]+)/[^\s\"]*")
ORIGIN = re.compile(r"[/:]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")
LOG = re.compile(r"/actions/jobs/\d+/logs$")
ALERTS = re.compile(r"/(?:code|secret)-scanning/alerts")
HEAD_RUNS = re.compile(r"/actions/runs\?head_sha=(\w+)")
RUN_JOBS = re.compile(r"/actions/runs/(\d+)/jobs")
NOTED: set[str] = set()


class Refused(Exception):
    """Args:
        message: one line saying what GitHub or the session did not answer.
    """


def cloud() -> bool:
    return os.environ.get("CLAUDE_CODE_REMOTE") == "true"


def left() -> float:
    return START + CALL_SECONDS - time.monotonic()


def capped(tool: str, interval: float, timeout: float) -> tuple[float, float]:
    """Returns:
        (interval, timeout) unchanged outside a cloud session; there the
        timeout is cut to what is left of this call's CALL_SECONDS, and one
        above CALL_SECONDS also cuts the interval to LOOK_SECONDS and says so
        in one stderr line of tool.
    """
    if not cloud():
        return interval, timeout
    if timeout <= CALL_SECONDS:
        return interval, min(timeout, left())
    every = min(interval, LOOK_SECONDS)
    print(f"{tool}: a cloud session looks every {every:g} s for {CALL_SECONDS} s at most, not for {timeout:g}; exit 0 means nothing new so far, call again", file=sys.stderr)
    return every, left()


def note(text: str) -> None:
    if text not in NOTED:
        NOTED.add(text)
        print(f"rest: {text}", file=sys.stderr)


@functools.cache
def council() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kvb_rest_councilroot", COUNCILROOT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def kept_file(path: str, jq: str | None) -> Path:
    name = hashlib.sha256(f"{path}\n{jq}".encode()).hexdigest()
    return Path(council().directory(council().root(), "rest")) / f"{name}.json"


def kept(file: Path) -> dict | None:
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def keep(file: Path, etag: str | None, body: str) -> None:
    temp = file.with_name(f".{file.name}.{os.getpid()}")
    temp.touch(mode=0o600)
    temp.write_text(json.dumps({"etag": etag, "body": body}), encoding="utf-8")
    os.replace(temp, file)


def spawn(options: list[str]) -> tuple[int, str, str]:
    """Returns:
        (exit code, stdout, stderr) of `gh api -i` with options; Refused
        once the call's CALL_SECONDS are over or without a gh program.
    """
    over = f"the {CALL_SECONDS} s of one call are over; call again, every answer read so far is kept"
    if left() <= 0:
        raise Refused(over)
    try:
        done = subprocess.run(["gh", "api", "-i", *options], capture_output=True, check=False, timeout=left())
    except subprocess.TimeoutExpired as error:
        raise Refused(over) from error
    except OSError as error:
        raise Refused(f"gh does not run here: {error}") from error
    return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")


def reason(path: str, stderr: str) -> str:
    """Returns:
        The first stderr line of a failed gh call, every URL cut to its host:
        the one of a refused download carries a signature.
    """
    lines = stderr.strip().splitlines()
    line = SIGNED.sub(r"\1/...", lines[0] if lines else "gh api gave no reason")
    return f'not readable, which is not "none": {line}' if ALERTS.search(path) else line


def asked(path: str, jq: str | None, etag: str | None) -> tuple[int, str, str, str]:
    """Returns:
        (exit code, headers, body, stderr) of a GET; a gh too old for the
        flag that keeps a log's escapes is asked again without it.
    """
    options = [path] if jq is None else [path, "--jq", jq]
    if etag:
        options += ["-H", f"If-None-Match: {etag}"]
    code, stdout, stderr = spawn([*options, ESCAPES] if LOG.search(path) else options)
    if code and f"unknown flag: {ESCAPES}" in stderr:
        code, stdout, stderr = spawn(options)
    head, *body = BLANK.split(stdout, maxsplit=1)
    return code, head, "".join(body), stderr


def get(path: str, jq: str | None = None) -> str:
    """Returns:
        The body of a GET, through the jq filter when one is given: the kept
        one while GitHub answers 304, and always for a job log; Refused with
        the reason() of any other failure.
    """
    file = kept_file(path, jq)
    old = kept(file)
    if old and LOG.search(path):
        return old["body"]
    code, head, body, stderr = asked(path, jq, old["etag"] if old else None)
    status = STATUS.match(head)
    if old and status and status[1] == "304":
        return old["body"]
    if code:
        raise Refused(reason(path, stderr))
    etag = ETAG.search(head)
    keep(file, etag[1] if etag else None, body)
    return body


def pages(path: str, jq: str | None) -> list[str]:
    """Returns:
        The body of every page. `gh api --paginate` can stop after the first
        one without a word here, so a page is the last when it holds fewer
        items than asked; jq prints one line per item.
    """
    asked = PER_PAGE.search(path)
    if asked is None:
        path = f"{path}{'&' if '?' in path else '?'}per_page={FULL_PAGE}"
    size, found = int(asked[1]) if asked else FULL_PAGE, []
    for page in itertools.count(1):
        found.append(get(f"{path}&page={page}", jq))
        items = json.loads(found[-1]) if jq is None else found[-1].splitlines()
        if len(items) < size:
            return found


def listing(path: str) -> list[dict]:
    return [item for body in pages(path, None) for item in json.loads(body)]


def git(*argv: str) -> str:
    try:
        return subprocess.run(["git", *argv], capture_output=True, text=True, check=False).stdout.strip()
    except OSError:
        return ""


def origin() -> str:
    found = ORIGIN.search(git("remote", "get-url", "origin"))
    if found is None:
        raise Refused("no repository named and no origin remote here: run this inside the session's checkout")
    return found[1]


def whose(repo: str | None, branch: str | None) -> str:
    """Args:
        repo: owner/repo of the red commit, None when its fork is gone.
        branch: the branch it is the head of.

    Returns:
        What this session may do about it: only the branch checked out here
        is its own.
    """
    here, home = git("branch", "--show-current"), ORIGIN.search(git("remote", "get-url", "origin"))
    if here and home and repo and (repo.lower(), branch) == (home[1].lower(), here):
        return f"yours: {branch} is the branch of this session"
    return f"not yours: {branch or 'gone'} in {repo or 'a deleted fork'}, this session is on {here or 'no branch'}; name what is red, never touch it"


def pull(repo: str, number: str) -> dict:
    """Returns:
        {state, author, repo, branch} of the pull request.
    """
    found = json.loads(get(f"/repos/{repo}/pulls/{number}"))
    head = found["head"]
    return {"state": found["state"].upper(), "author": found["user"]["login"], "repo": (head["repo"] or {}).get("full_name"), "branch": head["ref"]}


def announce(args: argparse.Namespace) -> None:
    """Args:
        args: what track.py's add was called with; a run, pull request or
            branch gets one stderr line with whose() it is.
    """
    if not cloud() or args.kind not in ("run", "pr", "branch", "comments"):
        return
    try:
        if args.kind == "run":
            meta = json.loads(get(f"/repos/{args.repo}/actions/runs/{args.ref}"))
            repo, branch = (meta.get("head_repository") or {}).get("full_name"), meta["head_branch"]
        elif args.kind == "branch":
            repo, branch = args.repo, args.branch
        else:
            found = pull(args.repo, args.ref)
            repo, branch = found["repo"], found["branch"]
        note(whose(repo, branch))
    except Refused as error:
        note(str(error))


def singles(args: argparse.Namespace) -> list[argparse.Namespace]:
    """Returns:
        args, in a cloud session one per kind of alert, so the kind GitHub
        refuses never hides what the other one holds.
    """
    if not cloud() or args.kind != "alerts" or not (args.codeql and args.secrets):
        return [args]
    return [argparse.Namespace(**{**vars(args), other: False}) for other in ("secrets", "codeql")]


def issues(argv: list[str]) -> str:
    repo = argv[argv.index("--repo") + 1]
    labels = ",".join(value for flag, value in itertools.pairwise(argv) if flag == "--label")
    path = f"/repos/{repo}/issues?state=open" + (f"&labels={urllib.parse.quote(labels)}" if labels else "")
    return json.dumps([{"number": item["number"], "title": item["title"]} for item in listing(path) if "pull_request" not in item])


def comments(argv: list[str]) -> str:
    """Returns:
        The answer to track.py's COMMENTS query. The agent and the owner
        write under one login, so on the session's own pull request the
        author is SESSION and only a comment with the MARK of its footer is
        by it. A thread is named by its last comment: a new one makes it news
        again.
    """
    fields = dict(value.split("=", 1) for flag, value in itertools.pairwise(argv) if flag in ("-f", "-F"))
    repo, number = f"{fields['owner']}/{fields['name']}", fields["number"]
    found = pull(repo, number)
    own = whose(found["repo"], found["branch"]).startswith("yours")

    def node(item: dict) -> dict:
        login = (item["user"] or {}).get("login")
        by_agent = own and login == found["author"] and MARK in item["body"]
        return {"id": f"comment-{item['id']}", "author": {"login": SESSION if by_agent else login}, "body": item["body"]}

    threads = json.loads(get(f"/repos/{repo}/pulls/{number}/ccr/review_threads"))
    notes = {item["id"]: node(item) for item in listing(f"/repos/{repo}/pulls/{number}/comments")}
    talk = [node(item) for item in listing(f"/repos/{repo}/issues/{number}/comments")]
    nodes = [
        {"id": f"thread-{item['comment_ids'][-1]}", "isResolved": item["resolved"], "path": item["path"], "line": item["line"],
         "comments": {"nodes": [notes[ident] for ident in item["comment_ids"] if ident in notes]}}
        for item in threads
    ]
    answer = {"state": found["state"], "author": {"login": SESSION if own else found["author"]}, "reviewThreads": {"nodes": nodes}, "comments": {"nodes": talk}}
    return json.dumps({"data": {"repository": {"pullRequest": answer}}})


def verdict(jobs: list[dict]) -> str:
    """Args:
        jobs: {name, status, conclusion} of every job of one run.
    """
    red = [job["name"] for job in jobs if job["conclusion"] in RED]
    going = sum(job["status"] != "completed" for job in jobs)
    if red:
        return f"is red: {len(red)} of {len(jobs)} jobs failed: {', '.join(red[:NAMED])}{' ...' if len(red) > NAMED else ''}"
    if going:
        return f"is not done: {going} of {len(jobs)} jobs still go"
    if all(job["conclusion"] == "skipped" for job in jobs):
        return "ran no job: nothing was checked, not green (skipped for a draft, not started yet, or a broken workflow file)"
    return f"is green: {sum(job['conclusion'] == 'success' for job in jobs)} of {len(jobs)} jobs passed, none failed"


def judge(path: str, text: str) -> None:
    """Args:
        path: a GET just answered; the runs of a commit get a note when there
            is none, the jobs of a run get its verdict().
        text: its answer, one JSON object per line.
    """
    commit, run = HEAD_RUNS.search(path), RUN_JOBS.search(path)
    if commit and not text.strip():
        note(f"no Actions run for commit {commit[1][:10]}: nothing was checked, not green ([skip ci], or not started yet)")
    if run:
        note(f"run {run[1]} {verdict([json.loads(line) for line in text.splitlines()])}")


def rest(argv: list[str]) -> str:
    path = next(item for item in argv if item.startswith("/repos/"))
    jq = argv[argv.index("--jq") + 1] if "--jq" in argv else None
    text = "".join(pages(path, jq)) if "--paginate" in argv else get(path, jq)
    judge(path, text)
    return text


def gh(argv: list[str]) -> tuple[int, str, str]:
    """Args:
        argv: a call of track.py or ci_failures.py as they hand it to gh.

    Returns:
        (exit code, stdout, stderr) as gh gives them; 1 with one line for
        what GitHub refuses here.
    """
    known = {("repo", "view"): lambda _: origin(), ("issue", "list"): issues, ("api", "graphql"): comments}
    answer = known.get(tuple(argv[:2]), rest if argv[0] == "api" else None)
    if answer is None:
        return 1, "", f"gh {' '.join(argv[:2])} has no answer in a cloud session; ask through gh api"
    try:
        return 0, answer(argv), ""
    except Refused as error:
        return 1, "", str(error)
