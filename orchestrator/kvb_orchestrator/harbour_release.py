from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path

from .errors import ToolError
from .github import GITHUB_FILE, GITHUB_URL
from .jobs import CLI_FIELD
from .machine import bands_of
from .records import epoch, iso_epoch, read_json
from .register import OPERATOR, REGISTER, read_register, status_of
from .tree import Tree, inside

FRESH_SECONDS = 1800
CI_STATES = ("green", "red", "pending")
GITHUB_HOST = GITHUB_URL.split("//", 1)[1]
RELEASE = re.compile(r"\bpkgmgr\s+release\b")
GATES = ("gate", "test")
DEPLOYS = ("deploy",)
BOT = "dependabot"
APP = "app/"
CLOSED = ("closed", "merged")
DONE = "done"
RUNNING = "running"
RAN = (RUNNING, DONE)


def homes(repo: dict) -> list[str]:
    """Args:
        repo: one repository of the pkgmgr tree.

    Returns:
        Its checkout and every worktree of its branches and detached heads.
    """
    trees = [tree for branch in repo.get("branches", []) for tree in branch.get("worktrees", [])] + list(repo.get("detached", []))
    return [path for path in [repo.get("path"), *(tree.get("path") for tree in trees)] if isinstance(path, str) and path]


def mine(path: object, places: list[str]) -> bool:
    return isinstance(path, str) and any(inside(path, place) for place in places)


def trusted(data: object, now: float) -> bool:
    """Returns:
        Whether a GITHUB_FILE sample counts: its last full sample t lies at
        most FRESH_SECONDS back and its last run, when later than t, recorded
        no error and skipped nothing.
    """
    stamp = epoch(data.get("t")) if isinstance(data, dict) else None
    checked = epoch(data.get("checked")) if isinstance(data, dict) else None
    failed = checked is not None and stamp is not None and checked > stamp and bool(data.get("error") or data.get("skipped"))
    return stamp is not None and stamp >= now - FRESH_SECONDS and not failed


def answered(folder: Path, now: float) -> dict[str, dict]:
    """Args:
        folder: the kept directory the host GitHub sampler writes
            GITHUB_FILE into; its ci maps owner/name to the default branch's
            facts {state, ts, tags, merged}.
        now: the moment, seconds.

    Returns:
        Those facts by owner/name in lower case of a trusted() sample; empty
        otherwise, which leaves every repository unknown.
    """
    data = read_json(folder / GITHUB_FILE)
    rows = data.get("ci") if trusted(data, now) else None
    return {name.lower(): row for name, row in rows.items() if isinstance(name, str) and isinstance(row, dict)} if isinstance(rows, dict) else {}


def bots(folder: Path, now: float) -> dict[str, int] | None:
    """Args:
        folder: as for answered(); its prs list the sampled pull requests,
            each with repo owner/name, author and state.
        now: the moment, seconds.

    Returns:
        How many pull requests by an author whose login, without an APP
        prefix, starts with BOT stay open, by owner/name in lower case, of a trusted() sample; None
        otherwise, which leaves every supply barge unknown.
    """
    data = read_json(folder / GITHUB_FILE)
    if not trusted(data, now):
        return None
    rows = data.get("prs") if isinstance(data.get("prs"), list) else []
    found: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("repo"), str) or not str(row.get("author", "")).lower().removeprefix(APP).startswith(BOT):
            continue
        if str(row.get("state", "")).lower() not in CLOSED:
            found[row["repo"].lower()] = found.get(row["repo"].lower(), 0) + 1
    return found


def facts_of(name: str, rows: dict[str, dict]) -> dict | None:
    """Returns:
        answered()'s facts of a tree repository named
        github.com/<owner>/<name>; None for another host or one the sampler
        did not report.
    """
    lowered = name.lower()
    return rows.get(lowered.removeprefix(GITHUB_HOST)) if lowered.startswith(GITHUB_HOST) else None


def ci_of(entry: dict) -> dict | None:
    """Returns:
        {state, ts} of a repository's facts whose state is one of CI_STATES
        and whose ts is an epoch time; None while its CI is unknown.
    """
    ts = epoch(entry.get("ts"))
    return {"state": entry["state"], "ts": ts} if entry.get("state") in CI_STATES and ts is not None else None


def history_of(entry: object) -> dict | None:
    """Args:
        entry: one repository's facts of answered().

    Returns:
        {tags, merged}: tags [[seconds, version]], merged [seconds]; None for
        facts that lack either or hold a malformed one.
    """
    tags = entry.get("tags") if isinstance(entry, dict) else None
    merged = entry.get("merged") if isinstance(entry, dict) else None
    if not isinstance(tags, list) or not isinstance(merged, list) or any(epoch(ts) is None for ts in merged):
        return None
    if not all(isinstance(tag, list) and len(tag) == 2 and epoch(tag[0]) is not None and isinstance(tag[1], str) for tag in tags):
        return None
    return {"tags": [[epoch(stamp), version] for stamp, version in tags], "merged": [epoch(ts) for ts in merged]}


def first_starts(jobs: list[dict]) -> dict[str, float]:
    """Returns:
        The earliest start of each task's runner jobs whose status is one of
        RAN: still running, or ended with exit 0.
    """
    found: dict[str, float] = {}
    for job in jobs:
        task = job.get("task") if isinstance(job, dict) and job.get("status") in RAN else None
        when = epoch(job.get("started")) if isinstance(task, str) else None
        if when is not None:
            found[task] = min(when, found.get(task, when))
    return found


def ran_at(task: str, row: dict, started: dict[str, float]) -> float | None:
    """Returns:
        When an operator row's run began that is running or ended with exit
        0: the start of its run mark while the mark says running, else the
        first_starts() of its task, else its last update once it is done;
        None for a row that never ran or whose runs failed.
    """
    mark = row.get(CLI_FIELD)
    if isinstance(mark, dict) and mark.get("state") == RUNNING and (when := iso_epoch(mark.get("started"))) is not None:
        return when
    return started.get(task, iso_epoch(row.get("updated")) if status_of(row) == DONE else None)


def changelog_of(register: dict[str, dict], places: list[str], started: dict[str, float]) -> list[float]:
    """Args:
        register: the register's task rows.
        places: the repository's homes().
        started: first_starts() of the runner jobs.

    Returns:
        ran_at() of every operator row running pkgmgr release, which writes
        the changelog, in the repository's homes; a row that never ran
        raises no masts, one that ran raises them until the tag.
    """
    rows = [(task, row) for task, row in register.items() if task.startswith(OPERATOR) and RELEASE.search(str(row.get("title", ""))) and mine(row.get("workdir"), places)]
    return sorted(when for task, row in rows if (when := ran_at(task, row, started)) is not None)


Run = tuple[int, str, float, bool]


def prefixes(path: str) -> set[str]:
    return {path, *(path[:at] for at, char in enumerate(path) if char == "/")}


def ended(history: list[dict]) -> list[tuple[set[str], list[Run]]]:
    """Returns:
        Per workdir of the queue history its prefixes(), the folders
        inside() finds it in, and its runs that ended, each (row index,
        kind, end, ok); ok for exit 0.
    """
    found: dict[str, list[Run]] = {}
    for at, row in enumerate(history):
        workdir, when = row.get("workdir"), epoch(row.get("end"))
        if isinstance(workdir, str) and when is not None:
            found.setdefault(workdir, []).append((at, str(row.get("kind", "")), when, row.get("exit") == 0))
    return [(prefixes(workdir), rows) for workdir, rows in found.items()]


def runs(ran: list[Run], kinds: tuple[str, ...]) -> list[list]:
    """Args:
        ran: a repository's runs of ended().

    Returns:
        [end, ok] of each run of a kind starting with one of kinds, by end,
        in history order on equal ends.
    """
    return [[when, ok] for _, kind, when, ok in sorted(ran, key=lambda run: (run[2], run[0])) if kind.startswith(kinds)]


def release_of(repo: dict, entry: object, register: dict[str, dict], history: list[tuple[set[str], list[Run]]], started: dict[str, float], barge: int | None) -> dict | None:
    """Args:
        repo: one repository of the pkgmgr tree.
        entry: its facts_of(), None when the sampler did not answer for it.
        register: the register's task rows.
        history: ended() of the queue history rows.
        started: first_starts() of the runner jobs.
        barge: its open Dependabot pull requests of bots(), None unknown.

    Returns:
        {merged, changelog, gates, deploys, ci, tags, dependabot}: merged and
        tags of the facts, changelog of changelog_of(), gates and deploys
        runs() of the queue's gate and test runs and of its deploy runs in
        the repository's worktrees, ci of ci_of(), dependabot barge; None
        while history_of() gives none.
    """
    read = history_of(entry)
    if read is None:
        return None
    places = homes(repo)
    folders = {place.rstrip("/") for place in places}
    ran = [run for paths, rows in history if not paths.isdisjoint(folders) for run in rows]
    return {"merged": read["merged"], "changelog": changelog_of(register, places, started), "gates": runs(ran, GATES), "deploys": runs(ran, DEPLOYS),
            "ci": ci_of(entry), "tags": read["tags"], "dependabot": barge}


def releases(tree: Tree, council: Path, history: list[dict], jobs: list[dict], github: Path) -> dict:
    """Args:
        tree: the hub's pkgmgr tree, whose repositories have slipways.
        council: the council directory, whose register holds the operator
            rows.
        history: the queue history rows.
        jobs: the runner jobs, whose starts tell which operator rows ran.
        github: the kept directory of the host GitHub sampler (answered()).

    Returns:
        release_of() of every repository of the tree by its tree name, None
        for a repository whose state is unknown: on another host than
        GitHub, not answered by the sampler, malformed or failing to read.
    """
    now = time.time()
    rows = answered(github, now)
    barges = bots(github, now)
    register = read_register(council / REGISTER)
    started = first_starts(jobs)
    ran = ended(history)
    found = {}
    for repo in tree.get().get("repos", []):
        name = repo.get("name") if isinstance(repo, dict) else None
        if not isinstance(name, str) or not name:
            continue
        barge = None if barges is None else barges.get(name.lower().removeprefix(GITHUB_HOST), 0)
        try:
            found[name] = release_of(repo, facts_of(name, rows), register, ran, started, barge)
        except Exception:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; one unreadable release shows as unknown, the others still load
            found[name] = None
    return found


def cpu_band(gate: dict, limits: Callable[[], dict]) -> dict:
    """Args:
        gate: the speech gate's state, whose cpu is the newest fresh CPU
            sample, None without one.
        limits: returns limits_view(), whose limits hold the CPU band in
            force.

    Returns:
        {cpu, upper}: the CPU percent and the upper edge of the CPU band
        (bands_of()), each None when unknown; the Harbour throttles itself
        while cpu lies above upper.
    """
    try:
        bands = bands_of(limits()["limits"])
    except ToolError:
        bands = None
    cpu = gate.get("cpu")
    return {"cpu": cpu if isinstance(cpu, int | float) and not isinstance(cpu, bool) else None, "upper": bands["cpu"]["upper"] if bands else None}
