"""Args:
    The `gh api` calls of the signed GitHub actions of requirement 126,
    which github_actions.py runs: which argv lists may run, which of them an
    item needs, and what gh's answers say. Nothing here runs gh.

Returns:
    plan() (the writes of one item), allowed() (the allow-list every argv
    passes before it runs), finished() (what a card says once the writes of
    an item passed), first_line() (the line of gh's output a card shows),
    documents() and run_pages() (the answer of a paginated read) and
    unfinished() (why one check run is not green).
"""

from __future__ import annotations

import json
import re
import urllib.parse

ERROR_TEXT = 300
REPO = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9._-]{1,100}"
NUMBER = r"[1-9][0-9]{0,9}"
SHA = r"[0-9a-f]{40}"
LABEL = r"(?!\.+\Z)[A-Za-z0-9%._~-]{1,200}"
CHECK_RUNS = re.compile(rf"repos/{REPO}/commits/{SHA}/check-runs\?per_page=100")
ENDPOINTS = (
    ("GET", re.compile(rf"repos/{REPO}")),
    ("GET", re.compile(rf"repos/{REPO}/pulls/{NUMBER}")),
    ("GET", re.compile(rf"repos/{REPO}/(?:commits/{SHA}/status|compare/{SHA}\.\.\.{SHA})")),
    ("POST", re.compile(rf"repos/{REPO}/pulls/{NUMBER}/reviews")),
    ("POST", re.compile(rf"repos/{REPO}/issues/{NUMBER}/comments")),
    ("PATCH", re.compile(rf"repos/{REPO}/(?:pulls|issues)/{NUMBER}")),
    ("PUT", re.compile(rf"repos/{REPO}/pulls/{NUMBER}/merge")),
    ("POST", re.compile(rf"repos/{REPO}/issues/{NUMBER}/labels")),
    ("DELETE", re.compile(rf"repos/{REPO}/issues/{NUMBER}/labels/{LABEL}")),
)
GREEN_CONCLUSIONS = ("success", "neutral", "skipped")
EVENTS = {"approve": "APPROVE", "request_changes": "REQUEST_CHANGES"}
STATES = {"close": "closed", "reopen": "open"}
DONE = {"approve": "approved", "request_changes": "requested changes on", "comment": "commented on", "merge": "merged", "close": "closed", "reopen": "reopened", "label_add": "labelled", "label_remove": "unlabelled"}


def listed(method: str, endpoint: str, rest: list[str]) -> bool:
    """Returns:
        Whether (method, endpoint) is one of ENDPOINTS and rest, the words
        after the endpoint, is what method takes: --input - for a write,
        nothing for GET and DELETE.
    """
    shaped = rest == (["--input", "-"] if method in ("POST", "PATCH", "PUT") else [])
    return shaped and any(method == known and pattern.fullmatch(endpoint) for known, pattern in ENDPOINTS)


def allowed(argv: list[str]) -> bool:
    """Returns:
        True for exactly `api <endpoint>` (a read), `api --paginate
        <check-runs endpoint>` or `api --method <M> <endpoint> [--input -]`
        where (M, endpoint) is one of ENDPOINTS, a write with --input - and
        DELETE without; every other argv is refused.
    """
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv) or argv[:1] != ["api"]:
        return False
    if len(argv) == 3 and argv[1] == "--paginate":
        return bool(CHECK_RUNS.fullmatch(argv[2]))
    if len(argv) == 2:
        return listed("GET", argv[1], [])
    return len(argv) >= 4 and argv[1] == "--method" and listed(argv[2], argv[3], argv[4:])


def review_comment(comment: dict) -> dict:
    where = {"line": comment["line"], "side": "RIGHT"} if comment["line"] else {"subject_type": "file"}
    return {"path": comment["path"], "body": comment["body"], **where}


def label_segment(label: str) -> str:
    # quote() keeps "." and "..", which a path resolver would collapse into another endpoint.
    quoted = urllib.parse.quote(label, safe="")
    return quoted.replace(".", "%2E") if set(label) == {"."} else quoted


def plan(item: dict, method: str) -> list[tuple[list[str], dict | None]]:
    """Args:
        item: a signing.github_checked() item.
        method: the merge method a merge uses (merge_method()), else "".

    Returns:
        The writes of the item in order, each (argv, document): argv a gh
        api call allowed() accepts, the document its JSON stdin or None.
    """
    repo, number, action = item["repo"], item["number"], item["action"]
    issue = f"repos/{repo}/issues/{number}"
    if action in EVENTS:
        document = {"commit_id": item["head"], "event": EVENTS[action], **({"body": item["body"]} if item["body"] else {}), "comments": [review_comment(comment) for comment in item["comments"]]}
        return [(["api", "--method", "POST", f"repos/{repo}/pulls/{number}/reviews", "--input", "-"], document)]
    if action == "comment":
        return [(["api", "--method", "POST", f"{issue}/comments", "--input", "-"], {"body": item["body"]})]
    if action in STATES:
        place = "pulls" if item["target"] == "pr" else "issues"
        return [(["api", "--method", "PATCH", f"repos/{repo}/{place}/{number}", "--input", "-"], {"state": STATES[action]})]
    if action == "merge":
        return [(["api", "--method", "PUT", f"repos/{repo}/pulls/{number}/merge", "--input", "-"], {"sha": item["head"], "merge_method": method})]
    if action == "label_add":
        return [(["api", "--method", "POST", f"{issue}/labels", "--input", "-"], {"labels": item["labels"]})]
    return [(["api", "--method", "DELETE", f"{issue}/labels/{label_segment(label)}"], None) for label in item["labels"]]


def finished(item: dict) -> str:
    return f"{DONE[item['action']]} {item['repo']}#{item['number']}"


def first_line(text: str) -> str:
    return next((line.strip()[:ERROR_TEXT] for line in text.splitlines() if line.strip()), "")


def documents(text: str) -> list[object] | None:
    """Returns:
        The JSON documents `gh api --paginate` printed one after another,
        one per page; None when the text is no such sequence.
    """
    decoder, found, index = json.JSONDecoder(), [], 0
    try:
        while index < len(text):
            if text[index].isspace():
                index += 1
                continue
            value, index = decoder.raw_decode(text, index)
            found.append(value)
    except (ValueError, RecursionError):
        return None
    return found


def run_pages(answer: object) -> list[dict]:
    """Args:
        answer: a check-runs read as call() parsed it, one page or the list
            of its documents().

    Returns:
        Its pages, each with its check_runs list; [] when the answer is
        anything else.
    """
    pages = [answer] if isinstance(answer, dict) else answer
    whole = isinstance(pages, list) and all(isinstance(page, dict) and isinstance(page.get("check_runs"), list) for page in pages)
    return pages if whole else []


def unfinished(run: object) -> str:
    """Returns:
        Why one check run keeps its commit from green: its name with its
        conclusion or status; "" once it is completed with one of
        GREEN_CONCLUSIONS.
    """
    if not isinstance(run, dict):
        return "? unreadable"
    if run.get("status") == "completed" and run.get("conclusion") in GREEN_CONCLUSIONS:
        return ""
    return f"{str(run.get('name'))[:80]} {run.get('conclusion') or run.get('status')}"
