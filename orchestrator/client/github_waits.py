"""Args:
    The rows of the hub that wait for GitHub (requirement 474): a running
    queue job of a row whose newest line is prompts.WAITS and the address of
    an Actions run or of a pull request on github.com. client/github.py
    counts their jobs on the host with the operator's own gh login on each
    of its runs, however many browsers show them.

Returns:
    waiting() names the waiting rows, place() the address of a line; sync()
    writes OUTPUT beside github.json, which the hub mounts read-only:
    {version, t, places, errors}. places maps an address to {t, green,
    running, red}, its jobs at t; while GitHub gives no answer they stay
    with their t and errors maps the address to gh's first error line. Only
    the addresses a row waits for now stay. A sync asks GitHub at most
    CALLS_LIMIT times; what it did not get to keeps its old numbers.
"""

from __future__ import annotations

import os
import re
import stat
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import checkruns
import plainlog
import prompts

OUTPUT = "waits.json"
VERSION = 1
SINCE = "user.kvb.waits"
LINE_KEPT = 4096
TEXT_LIMIT = 300
PLACES_LIMIT = 20
PAGE = 100
PAGES_LIMIT = 5
CALLS_LIMIT = 40
UNEXPECTED = "unexpected answer"
WORDS = {checkruns.PASSED: "green", checkruns.WAITING: "running", checkruns.FAILED: "red"}
IDLE = "IDLE"
IDLE_ENDS = ("SKIPPED", "NEUTRAL")
SHA = re.compile(r"[0-9a-f]{40}")
PLACE = re.compile(
    r"(?P<url>https://github\.com/(?P<slug>[A-Za-z0-9][A-Za-z0-9-]{0,38}/(?!\.{1,2}/)[A-Za-z0-9._-]{1,100})"
    r"/(?:actions/runs/(?P<run>[1-9][0-9]{0,18})|pull/(?P<pull>[1-9][0-9]{0,8})))(?:[/?#]\S*)?"
)
Gh = Callable[[list[str]], tuple[object, str]]


def place(line: str) -> dict | None:
    """Args:
        line: what a row says it waits for.

    Returns:
        {url, slug, run, pull} of its first address when that is an Actions
        run or a pull request on github.com, url without what follows the
        number, run or pull None; None for any other line.
    """
    found = PLACE.fullmatch(prompts.url_of(line) or "")
    return found.groupdict() if found else None


def said(fd: int) -> dict | None:
    """Args:
        fd: an open job log.

    Returns:
        {text, spot, since} while its newest line that is not blank says
        that the command waits: what for, its place(), and the epoch second
        it began by the queue's SINCE xattr, None without one that lies in
        the past; None for any other line.
    """
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        return None
    data = os.pread(fd, LINE_KEPT, max(0, info.st_size - LINE_KEPT)).decode("utf-8", errors="replace")
    newest = next((line for line in reversed(re.split(r"[\r\n]+", data)) if line.strip()), "")
    if not newest.startswith(prompts.WAITS):
        return None
    try:
        since = int(os.getxattr(fd, SINCE))
    except (OSError, ValueError):
        since = None
    words = newest.removeprefix(prompts.WAITS).strip()
    return {"text": words[:TEXT_LIMIT], "spot": place(words), "since": since if since is not None and 0 < since <= time.time() else None}


def logged(entry: object) -> bool:
    """Returns:
        Whether an entry of queue.json is a running job of a row of the hub
        that names its log.
    """
    return (isinstance(entry, dict) and entry.get("status") == "active" and entry.get("row") is True and isinstance(entry.get("id"), str)
            and isinstance(entry.get("log"), str) and plainlog.LOG_NAME.fullmatch(entry["log"]) is not None)


def waiting(queue: object, opened: Callable[[str], int]) -> dict[str, dict]:
    """Args:
        queue: the council's queue.json.
        opened: a read descriptor of the job log of a plainlog.LOG_NAME, OSError
            without one.

    Returns:
        said() per id of the running jobs of the hub's rows that wait.
    """
    entries = queue.get("entries") if isinstance(queue, dict) else None
    found = {}
    for entry in filter(logged, entries if isinstance(entries, list) else []):
        try:
            fd = opened(entry["log"])
        except OSError:
            continue
        try:
            words = said(fd)
        finally:
            os.close(fd)
        if words is not None:
            found[entry["id"]] = words
    return found


def paged(path: str, key: str, run: Gh) -> tuple[list[dict], str]:
    """Args:
        path: a REST list that names its total_count.
        key: the field its rows stand under.
        run: gh_rest() of client/github.py.

    Returns:
        (every row, ""), else ([], why they are not known).
    """
    rows: list[dict] = []
    for page in range(1, PAGES_LIMIT + 1):
        answer, failure = run(["api", f"{path}?per_page={PAGE}&page={page}"])
        found = answer.get(key) if isinstance(answer, dict) else None
        if failure:
            return [], failure
        if not isinstance(found, list) or not isinstance(answer.get("total_count"), int):
            return [], UNEXPECTED
        rows += [row for row in found if isinstance(row, dict)]
        if len(rows) >= answer["total_count"]:
            return rows, ""
    return [], f"more than {PAGE * PAGES_LIMIT} jobs"


def state_of(job: dict) -> str:
    """Returns:
        IDLE for one that ended without a run or a verdict, else
        checkruns.context_state().
    """
    if str(job.get("conclusion")).upper() in IDLE_ENDS:
        return IDLE
    return checkruns.context_state({"__typename": checkruns.CHECK_RUN, **{key: str(job.get(key) or "").upper() for key in ("status", "conclusion")}})


def pull_states(base: str, pull: str, run: Gh) -> tuple[list[str], str]:
    """Args:
        base: the REST path of the repository.
        pull: the number of a pull request in it.
        run: gh_rest() of client/github.py.

    Returns:
        (the state of every check and status of its newest commit, ""), else
        ([], why they are not known).
    """
    answer, failure = run(["api", f"{base}/pulls/{pull}"])
    head = answer.get("head") if isinstance(answer, dict) else None
    sha = head.get("sha") if isinstance(head, dict) else None
    if failure:
        return [], failure
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        return [], UNEXPECTED
    checks, failure = paged(f"{base}/commits/{sha}/check-runs", "check_runs", run)
    if failure:
        return [], failure
    statuses, failure = paged(f"{base}/commits/{sha}/status", "statuses", run)
    if failure:
        return [], failure
    return [*map(state_of, checks), *(checkruns.state_of(str(row.get("state")).upper()) for row in statuses)], ""


def tallied(spot: dict, run: Gh) -> tuple[Counter | None, str]:
    """Args:
        spot: place() of an address.
        run: gh_rest() of client/github.py.

    Returns:
        (how many hold each state, IDLE one of them, ""): the jobs of the
        run's last attempt, or the checks and statuses of the pull request's
        newest commit; (None, why) when GitHub does not tell all of them.
    """
    base = f"repos/{spot['slug']}"
    if spot["run"]:
        jobs, failure = paged(f"{base}/actions/runs/{spot['run']}/jobs", "jobs", run)
        states = [state_of(job) for job in jobs]
    else:
        states, failure = pull_states(base, spot["pull"], run)
    if failure:
        return None, failure
    return Counter(states), ""


def counted(spot: dict, run: Gh) -> tuple[dict[str, int] | None, str]:
    """Args:
        spot, run: as tallied() takes them.

    Returns:
        ({green, running, red}, ""), what is IDLE holds nobody up and counts
        as green; (None, why) as tallied().
    """
    found, failure = tallied(spot, run)
    if found is None:
        return None, failure
    return {word: found[state] + (found[IDLE] if state == checkruns.PASSED else 0) for state, word in WORDS.items()}, ""


def number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def stored(raw: object) -> dict[str, dict]:
    """Args:
        raw: OUTPUT as read, any shape.

    Returns:
        Its places, {address: {t, green, running, red}}, the well-formed ones.
    """
    places = raw.get("places") if isinstance(raw, dict) and raw.get("version") == VERSION else None
    keys = ("t", *WORDS.values())
    return {url: {key: row[key] for key in keys} for url, row in places.items() if isinstance(row, dict) and all(number(row.get(key)) for key in keys)} if isinstance(places, dict) else {}


class Sync(NamedTuple):
    """Args:
        out: the directory github.json goes to.
        council: the council root.
        run: runs `gh <argv>` and returns (parsed JSON, "") or (None, its
            first error line).
        now: epoch seconds.
        read: reads a JSON file, None when it is missing or broken.
        write: replaces a file with a JSON object.
    """

    out: Path
    council: Path
    run: Gh
    now: float
    read: Callable[[Path], object]
    write: Callable[[Path, dict], None]


def sync(given: Sync) -> dict:
    """Returns:
        The OUTPUT this run wrote: each address once, at most PLACES_LIMIT.
    """
    calls = 0

    def asked(argv: list[str]) -> tuple[object, str]:
        nonlocal calls
        calls += 1
        return given.run(argv) if calls <= CALLS_LIMIT else (None, f"more than {CALLS_LIMIT} requests in one sync")

    before = stored(given.read(given.out / OUTPUT))
    rows = waiting(given.read(given.council / "queue.json"), lambda name: plainlog.open_log(given.council, name))
    spots = {row["spot"]["url"]: row["spot"] for row in rows.values() if row["spot"] is not None}
    places, errors = {}, {}
    for url, spot in list(spots.items())[:PLACES_LIMIT]:
        counts, failure = counted(spot, asked)
        if counts is not None:
            places[url] = {"t": int(given.now), **counts}
            continue
        errors[url] = failure[:TEXT_LIMIT]
        if url in before:
            places[url] = before[url]
    result = {"version": VERSION, "t": int(given.now), "places": places, "errors": errors}
    given.write(given.out / OUTPUT, result)
    return result
