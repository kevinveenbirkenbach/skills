"""Args:
    The pull request diffs of requirement 135, fetched on the host by
    client/github.py with the operator's own gh login: the hub lists the
    wanted refs of its open Match cards at WANTED_ROUTE, and every run reads
    them, checks each with pr_refs.wanted_ref() and asks GitHub through
    `gh api` only for the checked ones.

Returns:
    sync() writes OUTPUT beside github.json, which the hub mounts read-only:
    {version, t, heads, diffs, errors}. heads maps pr_refs.pr_key() to
    {base, sha, t}, the PR's base branch and head as `gh api
    repos/<o>/<r>/pulls/<n>` gave them at t, read again after HEAD_SECONDS;
    diffs maps pr_refs.diff_key() to {files, t}, what `gh api
    repos/<o>/<r>/compare/<base>...<sha>` gave, never fetched again; errors
    maps pr_refs.pr_key() to {error: "gh: <first line>", t}, retried no
    sooner than pr_refs.RETRY_SECONDS after t; issues maps pr_refs.pr_key()
    to {t} for a ref that is a plain issue, never fetched again. Only the
    wanted refs stay.
"""

from __future__ import annotations

import hashlib
import urllib.request
from collections.abc import Callable
from pathlib import Path

import hub_api
import pr_refs

OUTPUT = "diffs.json"
VERSION = 1
WANTED_ROUTE = "/api/github/wanted"
WANTED_SECONDS = 90.0
HEAD_SECONDS = 900
FILES_LIMIT = 300
PATH_LIMIT = 1024
ERROR_TEXT = 240
NOT_FOUND = "HTTP 404"
STATUSES = {"added": "A", "removed": "D", "modified": "M", "renamed": "R", "copied": "A", "changed": "M", "unchanged": "M"}
Gh = Callable[[list[str]], tuple[object, str]]


def wanted(port: int) -> list[object]:
    """Returns:
        The refs the hub on 127.0.0.1:port lists at WANTED_ROUTE, unchecked.
        A busy hub builds its deck for longer than hub_api.SLACK, and
        without the refs no card that names a pull request can be accepted,
        so the call waits WANTED_SECONDS.

    Raises:
        OSError, ValueError or TypeError when the hub does not answer with
        a list of refs.
    """
    data = hub_api.call(urllib.request.Request(f"{hub_api.base_url(port)}{WANTED_ROUTE}", headers=dict(hub_api.GUARD)), WANTED_SECONDS)
    found = data.get("refs")
    if not isinstance(found, list):
        raise TypeError("the hub listed no refs")
    return found


def count(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def file_url(owner: str, repo: str, number: int, path: str) -> str:
    """Returns:
        The file's anchor on the PR's Files tab: GitHub names it diff- and
        the sha256 of the path.
    """
    return f"https://github.com/{owner}/{repo}/pull/{number}/files#diff-{hashlib.sha256(path.encode('utf-8')).hexdigest()}"


def mapped(ref: dict, answer: object) -> list[dict]:
    """Args:
        ref: a pr_refs.wanted_ref().
        answer: the compare answer of GitHub.

    Returns:
        Its first FILES_LIMIT files in the viewer's format {path, status,
        additions, deletions, patch, capped, url}, cut by
        pr_refs.cap() to pr_refs.CARD_LINES patch lines.
    """
    files = answer.get("files") if isinstance(answer, dict) else None
    rows = [
        {
            "path": file["filename"], "status": STATUSES.get(file.get("status"), "M"), "additions": count(file.get("additions")), "deletions": count(file.get("deletions")),
            "patch": file["patch"] if isinstance(file.get("patch"), str) else "", "capped": False, "url": file_url(ref["owner"], ref["repo"], ref["number"], file["filename"]),
        }
        for file in (files[:FILES_LIMIT] if isinstance(files, list) else [])
        if isinstance(file, dict) and isinstance(file.get("filename"), str) and 0 < len(file["filename"]) <= PATH_LIMIT
    ]
    return pr_refs.cap(rows, pr_refs.CARD_LINES)[0]


def well_formed(base: object, sha: object) -> bool:
    """Returns:
        Whether base is a branch name that may go into a compare path and
        sha a full head sha.
    """
    return isinstance(base, str) and bool(pr_refs.BASE.fullmatch(base)) and ".." not in base and isinstance(sha, str) and bool(pr_refs.FULL_SHA.fullmatch(sha))


def head_of(answer: object) -> dict | None:
    """Returns:
        {base, sha} of a pulls answer whose base ref and head sha are
        well_formed(); None for anything else.
    """
    base = answer.get("base") if isinstance(answer, dict) else None
    head = answer.get("head") if isinstance(answer, dict) else None
    ref = base.get("ref") if isinstance(base, dict) else None
    sha = head.get("sha") if isinstance(head, dict) else None
    return {"base": ref, "sha": sha} if well_formed(ref, sha) else None


def fresh(head: object, now: float) -> bool:
    return isinstance(head, dict) and isinstance(head.get("t"), int | float) and now - head["t"] < HEAD_SECONDS and well_formed(head.get("base"), head.get("sha"))


def failed(error: str, now: float) -> dict:
    return {"error": f"gh: {error.removeprefix('gh: ')}"[:ERROR_TEXT], "t": now}


def stored(out: Path, read: Callable[[Path], object]) -> dict:
    data = read(out / OUTPUT)
    data = data if isinstance(data, dict) and data.get("version") == VERSION else {}
    return {name: data[name] if isinstance(data.get(name), dict) else {} for name in ("heads", "diffs", "errors", "issues")}


def plain_issue(run: Gh, ref: dict) -> bool:
    """Returns:
        Whether owner/repo#n is an issue and no pull request: the
        owner/repo#n shorthand names both, and pulls/n answers 404 for an
        issue.
    """
    answer, failure = run(["api", f"repos/{ref['owner']}/{ref['repo']}/issues/{ref['number']}"])
    return not failure and isinstance(answer, dict) and answer.get("number") == ref["number"] and "pull_request" not in answer


def sync(out: Path, raw: list[object], run: Gh, now: float, read: Callable[[Path], object], write: Callable[[Path, dict], None]) -> dict:
    """Args:
        out: the directory github.json goes to.
        raw: the refs the hub lists, each checked by pr_refs.wanted_ref(),
            at most pr_refs.WANTED_LIMIT.
        run: runs `gh <argv>` and returns (parsed JSON, "") or (None, its
            first error line).
        read: reads a JSON file, None when it is missing or broken.
        write: replaces a file with a JSON object.

    Returns:
        The OUTPUT this run wrote.
    """
    before = stored(out, read)
    heads: dict[str, dict] = {}
    diffs: dict[str, dict] = {}
    errors: dict[str, dict] = {}
    issues: dict[str, dict] = {}
    refs = [ref for ref in map(pr_refs.wanted_ref, raw[: pr_refs.WANTED_LIMIT]) if ref is not None]
    for ref in refs:
        pr = pr_refs.pr_key(ref["owner"], ref["repo"], ref["number"])
        if pr in errors:
            continue
        error = before["errors"].get(pr)
        if isinstance(error, dict) and isinstance(error.get("t"), int | float) and now - error["t"] < pr_refs.RETRY_SECONDS:
            errors[pr] = error
            continue
        head = heads.get(pr) or before["heads"].get(pr)
        if pr in issues or isinstance(before["issues"].get(pr), dict):
            issues[pr] = issues.get(pr) or before["issues"][pr]
            continue
        if pr not in heads and not fresh(head, now):
            answer, failure = run(["api", f"repos/{ref['owner']}/{ref['repo']}/pulls/{ref['number']}"])
            found = head_of(answer) if not failure else None
            if found is None and NOT_FOUND in failure and plain_issue(run, ref):
                issues[pr] = {"t": now}
                continue
            if found is None:
                errors[pr] = failed(failure or "unexpected answer to the pull request", now)
                continue
            head = {**found, "t": now}
        heads[pr] = head
        key = pr_refs.diff_key(ref["owner"], ref["repo"], head["base"], ref["sha"] or head["sha"])
        if key in diffs:
            continue
        if isinstance(before["diffs"].get(key), dict):
            diffs[key] = before["diffs"][key]
            continue
        answer, failure = run(["api", f"repos/{ref['owner']}/{ref['repo']}/compare/{head['base']}...{ref['sha'] or head['sha']}"])
        if failure or not isinstance(answer, dict):
            errors[pr] = failed(failure or "unexpected answer to the compare", now)
            continue
        diffs[key] = {"files": mapped(ref, answer), "t": now}
    result = {"version": VERSION, "t": now, "heads": heads, "diffs": diffs, "errors": errors, "issues": issues}
    write(out / OUTPUT, result)
    return result
