"""Args:
    The check runs of requirement 387, asked on the host by client/github.py
    with the operator's own gh login: the hub lists the branches of its open
    Match cards at WANTED_ROUTE, github_diffs.sync() the heads of the pull
    requests they name, and every run asks GitHub through `gh api` only for
    the ones that pass branch() or github_diffs.well_formed().

Returns:
    sync() writes OUTPUT beside github.json, which the hub mounts read-only:
    {version, t, checks}. checks maps pr_refs.check_key() to {open, t,
    error}: open whether one of the head's newest RUNS_LIMIT check runs was
    queued or in progress at t, asked again after CHECK_SECONDS; error the
    first line of gh for a head GitHub did not answer, open false then,
    asked again after pr_refs.RETRY_SECONDS. A head GitHub does not hold,
    such as a branch nobody pushed, has no check run. A rate limit ends the
    run and leaves the other heads as they were. Only the wanted heads stay.
"""

from __future__ import annotations

import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import hub_api
import pr_refs
from github_diffs import WANTED_SECONDS, Gh, failed

OUTPUT = "checks.json"
VERSION = 1
WANTED_ROUTE = "/api/github/heads"
CHECK_SECONDS = 240
RUNS_LIMIT = 100
OPEN = ("queued", "in_progress")
NO_COMMIT = "HTTP 422"
RATE_LIMIT = "rate limit"


def wanted(port: int) -> list[object]:
    """Returns:
        The branches the hub on 127.0.0.1:port lists at WANTED_ROUTE,
        unchecked.

    Raises:
        OSError, ValueError or TypeError when the hub does not answer with
        a list of heads.
    """
    data = hub_api.call(urllib.request.Request(f"{hub_api.base_url(port)}{WANTED_ROUTE}", headers=dict(hub_api.GUARD)), WANTED_SECONDS)
    found = data.get("heads")
    if not isinstance(found, list):
        raise TypeError("the hub listed no heads")
    return found


def branch(raw: object) -> tuple[str, str] | None:
    """Args:
        raw: one head the hub lists: {repo: "owner/repo", branch}.

    Returns:
        ("owner/repo", "heads/<branch>") when both may go into a gh api
        path, None for anything else, which is never asked.
    """
    if not isinstance(raw, dict) or set(raw) != {"repo", "branch"} or not isinstance(raw["repo"], str) or not isinstance(raw["branch"], str):
        return None
    slug = pr_refs.SLUG.fullmatch(raw["repo"])
    if slug is None or not pr_refs.fetchable(slug[1], slug[2]) or not pr_refs.BASE.fullmatch(raw["branch"]) or ".." in raw["branch"]:
        return None
    return raw["repo"], f"heads/{raw['branch']}"


def pull_heads(heads: dict[str, dict]) -> list[tuple[str, str]]:
    """Args:
        heads: the heads github_diffs.sync() wrote, by pr_refs.pr_key().

    Returns:
        ("owner/repo", head sha) of each.
    """
    return [(key.rpartition("#")[0], head["sha"]) for key, head in heads.items()]


def runs_open(answer: object) -> bool | None:
    """Returns:
        Whether one check run of a check-runs answer is OPEN, None for any
        other answer.
    """
    runs = answer.get("check_runs") if isinstance(answer, dict) else None
    if not isinstance(runs, list):
        return None
    return any(isinstance(run, dict) and run.get("status") in OPEN for run in runs)


def asked(run: Gh, slug: str, ref: str, now: float) -> dict:
    """Args:
        run: runs `gh <argv>`, as github_diffs.sync() takes it.
        slug: "owner/repo".
        ref: a head sha or "heads/<branch>".
        now: the epoch of this run.

    Returns:
        {open, t, error} of the head's check runs.
    """
    answer, failure = run(["api", f"repos/{slug}/commits/{urllib.parse.quote(ref, safe='')}/check-runs?per_page={RUNS_LIMIT}"])
    if NO_COMMIT in failure:
        return {"open": False, "t": now, "error": ""}
    if failure:
        return {"open": False, **failed(failure, now)}
    found = runs_open(answer)
    if found is None:
        return {"open": False, **failed("unexpected answer to the check runs", now)}
    return {"open": found, "t": now, "error": ""}


def fresh(entry: object, now: float) -> bool:
    """Returns:
        Whether a stored check needs no new request yet.
    """
    if not isinstance(entry, dict) or not isinstance(entry.get("t"), int | float):
        return False
    return 0 <= now - entry["t"] < (pr_refs.RETRY_SECONDS if entry.get("error") else CHECK_SECONDS)


class Files(NamedTuple):
    """Args:
        read: reads a JSON file, None when it is missing or broken.
        write: replaces a file with a JSON object.
    """

    read: Callable[[Path], object]
    write: Callable[[Path, dict], None]


def sync(out: Path, heads: list[tuple[str, str]], run: Gh, now: float, files: Files) -> dict:
    """Args:
        out: the directory github.json goes to.
        heads: ("owner/repo", ref) of each wanted head, branch() or
            pull_heads(); the first pr_refs.WANTED_LIMIT are asked.
        run: runs `gh <argv>`, as github_diffs.sync() takes it.
        now: the epoch of this run.
        files: how a file is read and written.

    Returns:
        The OUTPUT this run wrote.
    """
    data = files.read(out / OUTPUT)
    held = data.get("checks") if isinstance(data, dict) and data.get("version") == VERSION else None
    held = held if isinstance(held, dict) else {}
    checks: dict[str, dict] = {}
    limited = False
    for slug, ref in dict.fromkeys(heads[: pr_refs.WANTED_LIMIT]):
        key = pr_refs.check_key(slug, ref)
        if key in checks:
            continue
        if limited or fresh(held.get(key), now):
            checks.update({key: held[key]} if key in held else {})
            continue
        checks[key] = asked(run, slug, ref, now)
        limited = RATE_LIMIT in checks[key]["error"].lower()
    result = {"version": VERSION, "t": now, "checks": checks}
    files.write(out / OUTPUT, result)
    return result
