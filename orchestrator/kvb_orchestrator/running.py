from __future__ import annotations

import os
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path

from .records import epoch, read_json
from .tasks import TEXT_SHOWN

RUNNER_JOBS = "runner-jobs"
RUNNERS_SHOWN = 32
RUNNING = "running"
QUEUED = "queued"
RUNNER_STALE = 60


@dataclass
class RunnerSeen:
    """Args:
        at: epoch seconds of the runner's latest poll of /api/runner/jobs,
            the hub's start until the first poll.
        harnesses: the harness names the runner last reported installed
            (203), none until it reports.
        waiting: the ids of the queued rows it last left where they are, as
            every place it has was taken (469).
        moves: how often waiting changed.
    """

    at: float = field(default_factory=time.time)
    harnesses: list[str] = field(default_factory=list)
    waiting: frozenset[str] = frozenset()
    moves: int = 0

    def left(self, waiting: frozenset[str]) -> None:
        if waiting != self.waiting:
            self.waiting, self.moves = waiting, self.moves + 1


def runner_down(jobs: list[dict], seen: float, now: float) -> bool:
    """Returns:
        Whether a job waits queued while the runner has not polled for
        longer than RUNNER_STALE seconds.
    """
    return now - seen > RUNNER_STALE and any(job.get("status") == QUEUED for job in jobs)


def running_jobs(directory: Path, jobs: list[dict]) -> list[dict]:
    """Args:
        directory: runner-jobs/ in the hub state dir, which client/runner.py
            keeps one marker per running job in (requirement 279).
        jobs: the hub's job records.

    Returns:
        running_job() of each of the first RUNNERS_SHOWN markers by name,
        earliest start first; none while the directory is missing, a link
        or unreadable.
    """
    try:
        if not stat.S_ISDIR(os.lstat(directory).st_mode):
            return []
        paths = sorted(directory.glob("*.json"))[:RUNNERS_SHOWN]
    except OSError:
        return []
    found = [job for job in (running_job(path, jobs) for path in paths) if job is not None]
    return sorted(found, key=lambda job: job["started"])


def running_job(path: Path, jobs: list[dict]) -> dict | None:
    """Args:
        path: a marker of runner-jobs/ in the hub state dir, {pid, job,
            task, started}, which client/runner.py keeps while it runs that
            job.
        jobs: the hub's job records.

    Returns:
        {job, task, started, command} of the job the marker names, started
        in epoch seconds and command that job's command, empty when the
        hub holds no record of it; None when the marker is missing, a link,
        malformed, or names a job the hub records as no longer running.
    """
    data = read_json(path)
    if not isinstance(data, dict):
        return None
    job, task, started = data.get("job"), data.get("task"), epoch(data.get("started"))
    if not (isinstance(job, str) and job and isinstance(task, str) and task and started is not None):
        return None
    record = next((row for row in jobs if row.get("id") == job), None)
    if record is not None and record.get("status") != RUNNING:
        return None
    command = record.get("command") if record is not None else ""
    return {"job": job[:TEXT_SHOWN], "task": task[:TEXT_SHOWN], "started": started, "command": command[:TEXT_SHOWN] if isinstance(command, str) else ""}
