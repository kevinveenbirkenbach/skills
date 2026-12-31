from __future__ import annotations

import json
import secrets
import time
from collections.abc import Iterator

import review_lenses
import review_scope
import review_store

SECTION = "runs"
KEPT_SECONDS = 7 * 24 * 3600
QUEUE_STORE = "queue.json"
WAITING, RUNNING, CLEAN, FINDINGS, SKIPPED = "waiting", "running", "clean", "findings", "skipped"


def lens_row(name: str, waiting: set[str], skipped: dict[str, str], left: set[str]) -> dict:
    """Args:
        waiting: the lenses that have a job in this run.
        skipped: per lens that cannot run the reason.
        left: the lenses with a finding nobody accepted.

    Returns:
        The lens as the run starts with it: one the memory answers already
        says clean or findings right away.
    """
    row = {"name": name, "started": None, "ended": None}
    if name in waiting:
        return {**row, "state": WAITING}
    if name in skipped:
        return {**row, "state": SKIPPED, "reason": skipped[name]}
    return {**row, "state": FINDINGS if name in left else CLEAN}


def announced(found: dict, jobs: list[review_lenses.Job], skipped: dict[str, str], held: list[str]) -> list[str]:
    """Args:
        found: review.py's state() of the change.
        held: the hold command of the run, its held argv last.

    Returns:
        held with --run <id> behind the held argv: the queue entry names the
        run by it, so the hub finds the record this writes from the first
        poll on, while the run still waits. A record nobody wrote for
        KEPT_SECONDS is dropped.
    """
    run, scope, now = secrets.token_hex(8), found["scope"], time.time()
    waiting, left = {lens.name for lens, _ in jobs}, {entry["lens"] for entry in found["findings"]}
    record = {
        "repo": str(found["repo"]), "target": scope.spec, "base": scope.base, "head": scope.head,
        "tree": review_scope.tree_of(found["repo"], scope.head) if scope.head else None,
        "files": review_scope.counted(list(found["files"])), "tier": found["tier"], "occasion": found["occasion"], "announced": now,
        "job": None, "agent": None, "session": None, "repository": None,
        "lenses": [lens_row(item["lens"].name, waiting, skipped, left) for item in found["lenses"] if item["lens"].script],
    }
    with review_store.opened() as connection:
        review_store.dropped(connection, SECTION, now - KEPT_SECONDS)
        review_store.written(connection, SECTION, [(run, record, None)])
    return [*held, "--run", run]


def changed(run: str, fields: dict, lens: str = "", state: dict | None = None) -> None:
    """Args:
        run: the id --run names, "" for a run without a queue, which has no
            record.
        fields: what changes on the record itself.
        lens: the lens that changes, "" for none.
        state: what changes on that lens.
    """
    if not run:
        return
    with review_store.opened() as connection:
        held = review_store.fetched(connection, SECTION, [run]).get(run)
        if held is None:
            return
        rows = [{**row, **(state or {})} if row["name"] == lens else row for row in held["value"]["lenses"]]
        review_store.written(connection, SECTION, [(run, {**held["value"], **fields, "lenses": rows}, None)])


def owner(job: str | None) -> dict:
    """Args:
        job: the queue job this process runs in (review_lenses.held_job()).

    Returns:
        The job with the agent, session and repository its queue entry
        names, which the record keeps, since the entry is gone once the run
        ended; {} for a job the queue does not list.
    """
    try:
        data = json.loads(review_store.councilroot().root().joinpath(QUEUE_STORE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    entry = next((row for row in data["entries"] if row["id"] == job), None)
    return {} if entry is None else {"job": job, "agent": entry["name"], "session": entry["session"], "repository": entry["repository"]}


def running(run: str, jobs: list[review_lenses.Job]) -> Iterator[review_lenses.Job]:
    """Returns:
        The jobs, each lens marked running right before its first one
        starts; the next one is only taken once the last one ended.
    """
    begun = set()
    if run:
        changed(run, owner(review_lenses.held_job()))
    for lens, argv in jobs:
        if lens.name not in begun:
            begun.add(lens.name)
            changed(run, {}, lens.name, {"state": RUNNING, "started": time.time()})
        yield lens, argv


def ended(run: str, lens: str, report: dict, left: list[dict]) -> None:
    """Args:
        report: the lens's outcome as review_run.recorded() reports it; one
            that skipped, failed or was capped left the change unreviewed
            and counts as skipped, with its reason.
        left: its findings nobody accepted.
    """
    state = SKIPPED if report["status"] != "ran" else FINDINGS if left else CLEAN
    changed(run, {}, lens, {"state": state, "ended": time.time(), "reason": report.get("reason", "")})
