"""Args:
    The host actor of the signed GitHub actions of requirement 126, which
    client/runner.py runs as the operator with the operator's own gh login:
    the hub relays one passkey-signed batch of signing.github_item()s of one
    card and holds no token; this module turns it into an allow-listed list
    of `gh api` argv lists, each run without a shell, its JSON document on
    stdin, so no body text ever reaches a shell or an argument. Merge, close
    and request changes also wait for the operator's click on a desktop
    notification of the host (decision 7).

Returns:
    batch() (one card's items), plan() (the writes of one item), allowed()
    (the allow-list every argv passes before it runs), source_problem() (the
    host file's owners and the sampled items), notifier() (the host
    confirmation), act() (confirmation, preconditions, then the writes in
    order, never retried; the approve of an approve + merge batch first on
    its own) and audit() (one append-only line per item, the
    log bounded with one rotation).
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import subprocess
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path

import github_sources
import signing
import verifier

GH_SECONDS = 60
SAFE_PATH = "/usr/bin:/bin"
GH_ENV = {"GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"}
ERROR_TEXT = 300
TITLE_TEXT = 120
BATCH_LIMIT = 20
AUDIT_LIMIT = 1 << 20
REPO = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9._-]{1,100}"
NUMBER = r"[1-9][0-9]{0,9}"
SHA = r"[0-9a-f]{40}"
LABEL = r"(?!\.+\Z)[A-Za-z0-9%._~-]{1,200}"
CHECK_RUNS = re.compile(rf"repos/{REPO}/commits/{SHA}/check-runs\?per_page=100")
ENDPOINTS = (
    ("GET", re.compile(rf"repos/{REPO}")),
    ("GET", re.compile(rf"repos/{REPO}/pulls/{NUMBER}")),
    ("GET", re.compile(rf"repos/{REPO}/commits/{SHA}/status")),
    ("POST", re.compile(rf"repos/{REPO}/pulls/{NUMBER}/reviews")),
    ("POST", re.compile(rf"repos/{REPO}/issues/{NUMBER}/comments")),
    ("PATCH", re.compile(rf"repos/{REPO}/(?:pulls|issues)/{NUMBER}")),
    ("PUT", re.compile(rf"repos/{REPO}/pulls/{NUMBER}/merge")),
    ("POST", re.compile(rf"repos/{REPO}/issues/{NUMBER}/labels")),
    ("DELETE", re.compile(rf"repos/{REPO}/issues/{NUMBER}/labels/{LABEL}")),
)
GREEN_CONCLUSIONS = ("success", "neutral", "skipped")
MERGE_METHODS = (("allow_merge_commit", "merge"), ("allow_squash_merge", "squash"), ("allow_rebase_merge", "rebase"))
EVENTS = {"approve": "APPROVE", "request_changes": "REQUEST_CHANGES"}
STATES = {"close": "closed", "reopen": "open"}
DONE = {"approve": "approved", "request_changes": "requested changes on", "comment": "commented on", "merge": "merged", "close": "closed", "reopen": "reopened", "label_add": "labelled", "label_remove": "unlabelled"}
WORDS = {"merge": "Merge", "close": "Close", "request_changes": "Request changes on"}
DESTRUCTIVE = tuple(WORDS)
APPROVE_MERGE = ["approve", "merge"]
ON_HOST = "refused on host"
NO_NOTIFIER = f"{ON_HOST}: this host has no desktop notifier (notify-send with --wait and --action, and a session bus), so merge, close and request changes stay refused; nothing was sent"
NOTIFY_SUMMARY = "Orchestrator: allow this GitHub write?"

Gh = Callable[[list[str], str | None], tuple[int, str, str]]
Confirm = Callable[[str], tuple[bool, str]]


def gh_runner(binary: Path) -> Gh:
    """Args:
        binary: the gh executable the runner was started with (--gh).

    Returns:
        A call of gh with one argv list and an optional stdin text, from /,
        without a shell, with PATH SAFE_PATH, the operator's HOME, whose gh
        config holds the login, and GH_ENV; its (code, stdout, stderr),
        code 124 after GH_SECONDS.
    """

    def run(argv: list[str], stdin: str | None) -> tuple[int, str, str]:
        env = {"PATH": SAFE_PATH, "HOME": str(Path.home()), **GH_ENV}
        try:
            done = subprocess.run([str(binary), *argv], input=stdin, capture_output=True, text=True, timeout=GH_SECONDS, check=False, cwd="/", env=env, start_new_session=True)
        except subprocess.TimeoutExpired:
            return 124, "", f"gh did not answer within {GH_SECONDS} s"
        except OSError as error:
            return 127, "", f"gh could not start: {error}"
        return done.returncode, done.stdout, done.stderr

    return run


def session_bus() -> dict[str, str]:
    """Returns:
        DBUS_SESSION_BUS_ADDRESS and XDG_RUNTIME_DIR of the runner's user
        session: the environment's, which the systemd user manager sets,
        else /run/user/<uid>/bus when that socket exists; {} without one.
    """
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.geteuid()}"
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS") or (f"unix:path={runtime}/bus" if os.path.exists(f"{runtime}/bus") else "")
    return {"DBUS_SESSION_BUS_ADDRESS": address, "XDG_RUNTIME_DIR": runtime} if address else {}


def notifier(binary: Path | None, seconds: int) -> Confirm:
    """Args:
        binary: notify-send (--notify), None when the runner has none.
        seconds: how long the notification waits for a click.

    Returns:
        A confirmation of one text: `notify-send --wait` with an Allow and a
        Deny action, which prints the clicked action id; (True, "") only for
        allow, else (False, why): Deny, no click within seconds (the call is
        killed then), a failed notifier, or NO_NOTIFIER when there is no
        notify-send or no session bus, so a host without one fails closed.
    """

    def confirm(text: str) -> tuple[bool, str]:
        bus = session_bus()
        if binary is None or not os.access(binary, os.X_OK) or not bus:
            return False, NO_NOTIFIER
        argv = [str(binary), "--app-name=Orchestrator", "--urgency=critical", f"--expire-time={seconds * 1000}", "--wait", "--action=allow=Allow", "--action=deny=Deny", NOTIFY_SUMMARY, text]
        try:
            done = subprocess.run(argv, capture_output=True, text=True, timeout=seconds, check=False, cwd="/", env={"PATH": SAFE_PATH, "HOME": str(Path.home()), **bus}, start_new_session=True)
        except subprocess.TimeoutExpired:
            return False, f"{ON_HOST}: no click within {seconds} s; nothing was sent"
        except OSError as error:
            return False, f"{ON_HOST}: the notifier could not start: {error}; nothing was sent"
        answer = done.stdout.strip()
        if done.returncode == 0 and answer == "allow":
            return True, ""
        if done.returncode != 0:
            return False, f"{ON_HOST}: the notifier failed: {first_line(done.stderr) or f'exit {done.returncode}'}; nothing was sent"
        return False, f"{ON_HOST}: {'denied' if answer == 'deny' else f'no click within {seconds} s'}; nothing was sent"

    return confirm


def shown(text: str) -> str:
    return html.escape("".join("?" if signing.unseen(char) or 0xD800 <= ord(char) <= 0xDFFF else char for char in text)[:TITLE_TEXT], quote=False)


def confirm_text(items: list[dict], title: str) -> str:
    """Returns:
        What the notification shows: per destructive item the exact action,
        repo#number and, for a PR, the signed head (short), then the title,
        each text without control or bidi characters and markup-escaped.
    """
    lines = [f"{WORDS[item['action']]} {item['repo']}#{item['number']}" + (f" at {item['head'][:12]}" if item["head"] else "") for item in items if item["action"] in DESTRUCTIVE]
    return "\n".join([*lines, f'"{shown(title)}"'])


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
        method, endpoint, rest = "GET", argv[1], []
    elif len(argv) >= 4 and argv[1] == "--method":
        method, endpoint, rest = argv[2], argv[3], argv[4:]
    else:
        return False
    shaped = rest == (["--input", "-"] if method in ("POST", "PATCH", "PUT") else [])
    return shaped and any(method == known and pattern.fullmatch(endpoint) for known, pattern in ENDPOINTS)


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


def call(gh: Gh, argv: list[str], document: dict | None) -> tuple[int, object, str]:
    """Returns:
        (code, parsed stdout or None, error line) of one gh call; an argv
        allowed() refuses never runs and answers code 126.
    """
    if not allowed(argv):
        return 126, None, f"refused: {' '.join(argv[:4])[:ERROR_TEXT]} is no allow-listed gh api call"
    code, out, err = gh(argv, None if document is None else json.dumps(document))
    try:
        parsed = json.loads(out) if out.strip() else None
    except (ValueError, RecursionError):
        parsed = documents(out) if argv[1] == "--paginate" else None
    return code, parsed, "" if code == 0 else first_line(err) or first_line(out) or f"gh exited {code}"


def read(gh: Gh, endpoint: str) -> dict:
    """Raises:
        signing.Refused with gh's error line when the read fails or answers
        no object.
    """
    code, parsed, error = call(gh, ["api", endpoint], None)
    if code != 0 or not isinstance(parsed, dict):
        raise signing.Refused(f"refused: {endpoint} could not be read: {error or 'no object'}")
    return parsed


def head_of(gh: Gh, item: dict) -> tuple[str, object]:
    pull = read(gh, f"repos/{item['repo']}/pulls/{item['number']}")
    head = pull.get("head") if isinstance(pull.get("head"), dict) else {}
    return str(pull.get("state")), head.get("sha")


def head_problem(gh: Gh, item: dict) -> str:
    """Returns:
        Why a PR action of GITHUB_HEADED must not run: the PR is not open,
        or its head moved since the card showed item["head"]; "" otherwise.
    """
    state, sha = head_of(gh, item)
    if state != "open":
        return f"refused: {item['repo']}#{item['number']} is {state}, not open"
    if sha != item["head"]:
        return f"refused: the PR head moved from {item['head'][:12]} to {str(sha)[:12]} since the card showed it; nothing was sent"
    return ""


def check_runs(gh: Gh, repo: str, sha: str) -> list[dict]:
    """Returns:
        Every check run of sha, all pages of `gh api --paginate`.

    Raises:
        signing.Refused when a page is unreadable, holds no check_runs list,
        or the runs read differ from the first page's total_count.
    """
    endpoint = f"repos/{repo}/commits/{sha}/check-runs?per_page=100"
    code, pages, error = call(gh, ["api", "--paginate", endpoint], None)
    pages = [pages] if isinstance(pages, dict) else pages
    if code != 0 or not isinstance(pages, list) or not pages or not all(isinstance(page, dict) and isinstance(page.get("check_runs"), list) for page in pages):
        raise signing.Refused(f"refused: the check runs of {sha[:12]} could not be read: {error or 'no check_runs list'}; nothing was sent")
    runs = [run for page in pages for run in page["check_runs"]]
    total = pages[0].get("total_count")
    if isinstance(total, bool) or not isinstance(total, int) or total != len(runs):
        raise signing.Refused(f"refused: read {len(runs)} check runs of {sha[:12]}, GitHub counts {total}; nothing was sent")
    return runs


def red_checks(gh: Gh, repo: str, sha: str) -> list[str]:
    """Returns:
        What keeps sha from green: every check run that is not completed
        with a GREEN_CONCLUSIONS conclusion (queued, in progress, no
        conclusion, failed), named with its conclusion or status, and
        "status <state>" unless the combined commit status is success or
        pending without any status; [] only when everything is green.
    """
    runs = check_runs(gh, repo, sha)
    red = [f"{str(run.get('name'))[:80] if isinstance(run, dict) else '?'} {(run.get('conclusion') or run.get('status')) if isinstance(run, dict) else 'unreadable'}" for run in runs
           if not (isinstance(run, dict) and run.get("status") == "completed" and run.get("conclusion") in GREEN_CONCLUSIONS)]
    status = read(gh, f"repos/{repo}/commits/{sha}/status")
    state, count = status.get("state"), status.get("total_count")
    quiet = state == "pending" and count == 0 and not isinstance(count, bool)
    return [*red, *([] if state == "success" or quiet else [f"status {state}"])]


def merge_method(gh: Gh, repo: str) -> str:
    """Returns:
        The repository's merge method: the first of MERGE_METHODS it
        allows, merge commit before squash before rebase.

    Raises:
        signing.Refused when it allows none.
    """
    found = read(gh, f"repos/{repo}")
    method = next((method for key, method in MERGE_METHODS if found.get(key) is True), "")
    if not method:
        raise signing.Refused(f"refused: {repo} allows no merge method")
    return method


def batch(raw: object) -> list[dict]:
    """Args:
        raw: the job's items as the hub relayed them.

    Returns:
        1 to BATCH_LIMIT distinct signing.github_checked() items of one card:
        one repo, number and target.

    Raises:
        signing.Refused for any other list.
    """
    if not isinstance(raw, list) or not 1 <= len(raw) <= BATCH_LIMIT:
        raise signing.Refused(f"a GitHub job holds 1 to {BATCH_LIMIT} items of one card")
    items = [signing.github_checked(entry) for entry in raw]
    if len({(item["repo"].lower(), item["number"], item["target"]) for item in items}) != 1:
        raise signing.Refused("a GitHub job holds the items of one card only: one repository, number and target")
    if len({signing.item_hash(item) for item in items}) != len(items):
        raise signing.Refused("a GitHub job holds distinct items")
    return items


def precondition(gh: Gh, item: dict) -> tuple[str, str]:
    """Returns:
        (problem, merge method): why the item must not run (the PR head
        moved, the PR is closed, a merge whose checks are not all green),
        "" otherwise, and the merge method of a merge, else "".
    """
    problem = head_problem(gh, item) if item["action"] in signing.GITHUB_HEADED else ""
    if problem or item["action"] != "merge":
        return problem, ""
    red = red_checks(gh, item["repo"], item["head"])
    if red:
        return f"refused: merge waits until every check is green: {', '.join(red)[:ERROR_TEXT]}; nothing was sent", ""
    return "", merge_method(gh, item["repo"])


def reviewed_note(gh: Gh, item: dict) -> str:
    """Returns:
        For a posted review, what a re-read of the PR shows: "" while its
        head is still the signed one, else that the head moved meanwhile
        and GitHub keeps the review on the signed commit.
    """
    try:
        _, sha = head_of(gh, item)
    except signing.Refused as error:
        return f"; the head could not be re-read after the review: {error}"
    if sha == item["head"]:
        return ""
    return f"; the PR head moved to {str(sha)[:12]} while the review was posted: GitHub keeps the review on {item['head'][:12]}, not on the new head"


def refused(output: str) -> dict:
    return {"output": output, "code": None, "refused": True, "done": 0}


def act(items: list[dict], gh: Gh, confirm: Confirm, title: str) -> dict:
    """Args:
        items: a batch() of one card whose signature the runner verified.
        gh: the gh call.
        confirm: the host confirmation of notifier() or a stand-in.
        title: the sampled title of the card's PR or issue.

    Returns:
        act_together() of the batch; an APPROVE_MERGE batch (requirement 134)
        runs its approve first on its own, then its merge with the merge's
        host confirmation and preconditions, so a refused or failed merge
        leaves the approve done and an approve that fails sends no merge.
    """
    if [item["action"] for item in items] != APPROVE_MERGE:
        return act_together(items, gh, confirm, title)
    first = act_together(items[:1], gh, confirm, title)
    if first["code"] != 0:
        return first
    rest = act_together(items[1:], gh, confirm, title)
    merge = rest["output"] if rest["code"] == 0 else f"merge {rest['output']}"
    return {**rest, "output": f"{first['output']}; {merge}", "done": first["done"] + rest["done"]}


def act_together(items: list[dict], gh: Gh, confirm: Confirm, title: str) -> dict:
    """Args:
        items: a batch() of one card whose signature the runner verified.
        gh: the gh call.
        confirm: the host confirmation of notifier() or a stand-in.
        title: the sampled title of the card's PR or issue.

    Returns:
        {"output", "code", "refused", "done"} for the hub: refused with the
        reason and code None when the host confirmation of a DESTRUCTIVE
        item is not given, or a precondition of any item fails, and then
        nothing is sent; else the writes run item after item, in the signed
        order, and stop at the first that fails, with its code and gh's
        error line after what was done; code 0 once every write passed.
        done counts the items whose writes all passed. A failed write is
        never retried, the writes after it never run.
    """
    if any(item["action"] in DESTRUCTIVE for item in items):
        given, why = confirm(confirm_text(items, title))
        if not given:
            return refused(why or f"{ON_HOST}: not confirmed; nothing was sent")
    methods = []
    try:
        for item in items:
            problem, method = precondition(gh, item)
            if problem:
                return refused(problem)
            methods.append(method)
    except signing.Refused as error:
        return refused(str(error))
    lines: list[str] = []
    try:
        for done, (item, method) in enumerate(zip(items, methods, strict=True)):
            for argv, document in plan(item, method):
                code, _, error = call(gh, argv, document)
                if code != 0:
                    return {"output": "; ".join([*lines, f"failed: {DONE[item['action']]} {item['repo']}#{item['number']}: {error}" if lines else f"failed: {error}"]), "code": code, "refused": False, "done": done}
            note = reviewed_note(gh, item) if item["action"] in EVENTS else ""
            lines.append(f"{DONE[item['action']]} {item['repo']}#{item['number']}{note}")
    except Exception as error:  # noqa: BLE001
        return {"output": "; ".join([*lines, f"failed on host after the writes before it: {type(error).__name__}: {error}"])[:ERROR_TEXT * 4], "code": 1, "refused": False, "done": len(lines)}
    return {"output": "; ".join(lines), "code": 0, "refused": False, "done": len(items)}


def sample(path: Path) -> dict:
    """Returns:
        The host sampler's github.json as an object.

    Raises:
        signing.Refused when it is missing, not a regular file or no JSON
        object.
    """
    try:
        data = json.loads(verifier.read_regular(path, None))
    except (OSError, ValueError, RecursionError) as error:
        raise signing.Refused(f"the GitHub sample {path} is unreadable: {error}") from error
    if not isinstance(data, dict):
        raise signing.Refused(f"the GitHub sample {path} is no object")
    return data


def sampled_rows(found: dict) -> list[dict]:
    return [row for name in ("prs", "issues") for row in (found.get(name) if isinstance(found.get(name), list) else []) if isinstance(row, dict)]


def title_of(found: dict, item: dict) -> str:
    row = next((row for row in sampled_rows(found) if str(row.get("repo")).lower() == item["repo"].lower() and row.get("number") == item["number"]), {})
    return row.get("title") if isinstance(row.get("title"), str) else "(no sampled title)"


def source_problem(item: dict, config: dict, found: dict) -> str | None:
    """Args:
        item: a checked github item.
        config: the host file (github_owners.host_config()), which the hub
            cannot write: its owners and scope.
        found: the host sampler's github.json in the kept directory, which
            the hub mounts read-only; the sampler fills it from the host
            file, so its rows narrow the scope to sampled items.

    Returns:
        Why the item's repository is outside the configured sources: no
        sampled PR or issue lives in it; for scope owners its owner is none
        of the host file's owners; for scope owned it is neither one of
        them nor administered by the operator by its sampled rows; None
        otherwise, so scope all acts on every sampled repository and GitHub
        refuses what the operator's role does not permit. The sample's own
        owners and scope are never consulted.
    """
    owner = item["repo"].split("/", 1)[0].lower()
    rows = [row for row in sampled_rows(found) if str(row.get("repo")).lower() == item["repo"].lower()]
    if not rows:
        return f"{item['repo']} holds no item of the configured sources"
    scope = config.get(github_sources.SCOPE) or github_sources.SCOPES[0]
    owned = owner in {name.lower() for name in config["owners"]}
    if scope == "owners" and not owned:
        return f"{item['repo']} belongs to none of the configured owners"
    if scope == "owned" and not owned and not any(row.get("permission") == "ADMIN" for row in rows):
        return f"{item['repo']} is neither owned by a configured owner nor administered by the operator"
    return None


def rotated(path: Path) -> None:
    """Moves the audit log to <name>.1, replacing an older one, once it
    holds AUDIT_LIMIT bytes, so it keeps at most twice that.
    """
    try:
        size = os.stat(path, follow_symlinks=False).st_size
    except FileNotFoundError:
        return
    if size >= AUDIT_LIMIT:
        os.replace(path, path.with_name(f"{path.name}.1"))


def audit(path: Path, job: str, items: list[dict], result: dict) -> None:
    """Args:
        path: the append-only audit log beside the runner's replay store,
            outside the hub's reach.
        job: the hub job id.
        items: the signed batch.
        result: act()'s result.

    Appends one JSON line per item {ts, job, action, repo, number, head,
    body_sha256, comments, labels, outcome, code, why}: outcome done for the
    items act() finished, the result's outcome for the next one and skipped
    for the rest; opened with O_APPEND and never rewritten, rotated() first,
    the body itself stays out of the log, a text GitHub would not take is
    written backslash-escaped.
    """
    outcome = "refused" if result["refused"] else "done" if result["code"] == 0 else "failed"
    done = result.get("done", 0)
    rows = []
    for index, item in enumerate(items):
        state = "done" if index < done else outcome if index == done else "skipped"
        rows.append({
            "ts": time.time(), "job": job, "action": item.get("action"), "repo": item.get("repo"), "number": item.get("number"), "head": item.get("head"),
            "body_sha256": hashlib.sha256(str(item.get("body", "")).encode("utf-8", "backslashreplace")).hexdigest(), "comments": len(item.get("comments") or []), "labels": item.get("labels"),
            "outcome": state, "code": result["code"] if state == outcome else 0 if state == "done" else None, "why": first_line(result["output"]),
        })
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    rotated(path)
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8", errors="backslashreplace") as handle:
        handle.write("".join(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n" for row in rows))
