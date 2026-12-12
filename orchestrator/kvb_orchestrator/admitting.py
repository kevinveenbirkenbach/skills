"""Returns:
    The hub side of requirement 284: the rootless runner asks for a queue
    slot per Docker job (runner_admit()); the operator's runner, which holds
    `queue.py hold --kind docker` for it in the operator's council, lists
    and takes the asked ones (admission_list(), admission_hold()), beats
    while the hold waits and runs, tells the grant (admission_beat()) and
    the hold's end (admission_end()); a running Docker job without a live
    grant is told to stop (admission_stop()).
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field

from .errors import Conflict, Missing, ToolError
from .fields import PATH, bounded, decode, expect
from .signed import signing

KIND = "docker"
ADMISSIONS_ROUTE = "/api/runner/admissions"
ADMISSION_ROUTE = re.compile(r"/api/runner/admissions/([0-9a-f]{16})/(hold|beat|end)")
ASKED = "asked"
HELD = "held"
GRANTED = "granted"
ENDED = "ended"
LEASE = 30.0
REASON_LIMIT = 500
SESSION = "Operator"
CANCELLED = "cancelled by the operator's signed ⏹ Cancel row in the hub"
EXPIRED = f"its queue hold expired: the hub runner holding it sent no beat for {LEASE:g} s"
UNHELD = "the hub holds no queue slot for it: the hub restarted or never granted one"
UNGRANTED = "it runs without the grant of its queue hold"
JOB_ENDED = "the Docker job ended"


@dataclass
class Admissions:
    """Args:
        held: per Docker job id its admission: state (ASKED, HELD, GRANTED
            or ENDED), task, session, workdir, beat (epoch seconds of the
            last beat of the hold) and, once ENDED, reason.
    """

    held: dict[str, dict] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def drop(self, job_id: str) -> None:
        with self.lock:
            self.held.pop(job_id, None)


def docker_job(record: dict) -> bool:
    return not record.get("kind") and signing.docker_row(record.get("command"))


def ended(entry: dict, reason: str) -> None:
    if entry["state"] != ENDED:
        entry.update(state=ENDED, reason=reason)


def expire(entry: dict, now: float) -> None:
    if entry["state"] in (HELD, GRANTED) and now - entry["beat"] > LEASE:
        ended(entry, EXPIRED)


def shown(entry: dict) -> dict:
    return {"state": entry["state"], **({"reason": entry["reason"]} if entry["state"] == ENDED else {})}


def described(job_id: str, entry: dict) -> dict:
    return {"id": job_id, "kind": KIND, **{key: entry[key] for key in ("task", "session", "workdir")}}


class Admitting:
    def running_docker(self, job_id: str) -> dict:
        record = self.jobs.get(job_id)
        if record is None:
            raise Missing(job_id)
        if record["status"] != "running" or not docker_job(record):
            raise Conflict({"id": job_id, "status": record["status"]})
        return record

    def runner_admit(self, job_id: str, body: bytes) -> dict:
        """Args:
            body: {"workdir"}: the absolute path the hold runs in, the job's
                worktree or repository.

        Returns:
            {"state"} of the job's admission, made ASKED on the first ask,
            with "reason" once ENDED: the operator's ⏹ Cancel row, the hold's
            end or its expiry (LEASE seconds without a beat). Missing for an
            unknown job, Conflict for one that does not run or is no Docker
            job.
        """
        payload = decode(body)
        expect(payload, ("workdir",))
        workdir = payload["workdir"]
        if not isinstance(workdir, str) or not PATH.fullmatch(workdir):
            raise ToolError("workdir must be an absolute path")
        record = self.running_docker(job_id)
        now = time.time()
        self.runner_seen.at = now
        cancelled = self.job_cancels.take(job_id)
        with self.docker_admissions.lock:
            entry = self.docker_admissions.held.setdefault(job_id, {"state": ASKED, "task": record["task"], "session": record.get("session") or SESSION, "workdir": workdir, "beat": now})
            if cancelled:
                ended(entry, CANCELLED)
            expire(entry, now)
            return shown(entry)

    def admission_list(self) -> dict:
        """Returns:
            {"admissions": [{id, kind, task, session, workdir}]}: every
            ASKED admission of a Docker job that still runs, for the
            operator's runner to hold; one whose job ended is dropped.
        """
        with self.docker_admissions.lock:
            for job_id in list(self.docker_admissions.held):
                record = self.jobs.get(job_id)
                if record is None or record["status"] != "running":
                    del self.docker_admissions.held[job_id]
            return {"admissions": [described(job_id, entry) for job_id, entry in self.docker_admissions.held.items() if entry["state"] == ASKED]}

    def admission_hold(self, job_id: str) -> dict:
        """Returns:
            described() of the admission, now HELD by the operator's runner;
            Missing for none, Conflict for one another call took.
        """
        with self.docker_admissions.lock:
            entry = self.docker_admissions.held.get(job_id)
            if entry is None:
                raise Missing(job_id)
            if entry["state"] != ASKED:
                raise Conflict({"id": job_id, "state": entry["state"]})
            entry.update(state=HELD, beat=time.time())
            return described(job_id, entry)

    def admission_beat(self, job_id: str, body: bytes) -> dict:
        """Args:
            body: {"granted"}: whether queue.py granted the hold.

        Returns:
            {"end": true, "reason"} once the admission ENDED, its job ended
            or the hold expired, on which the operator's runner ends the
            hold; else {"end": false, "state"}, GRANTED once a beat told the
            grant. Missing for no admission.
        """
        payload = decode(body)
        expect(payload, ("granted",))
        if not isinstance(payload["granted"], bool):
            raise ToolError("granted must be true or false")
        record, now = self.jobs.get(job_id), time.time()
        with self.docker_admissions.lock:
            entry = self.docker_admissions.held.get(job_id)
            if entry is None:
                raise Missing(job_id)
            if record is None or record["status"] != "running":
                ended(entry, JOB_ENDED)
            expire(entry, now)
            if entry["state"] == ENDED:
                return {"end": True, "reason": entry["reason"]}
            entry["beat"] = now
            if payload["granted"] and entry["state"] == HELD:
                entry.update(state=GRANTED, granted=now)
            return {"end": False, "state": entry["state"]}

    def admission_end(self, job_id: str, body: bytes) -> dict:
        """Args:
            body: {"reason"}: why the hold ended, its exit and last line.

        Returns:
            {"state": ENDED}; the rootless runner then starts no container
            or stops the one it runs, naming the reason. Missing for no
            admission.
        """
        payload = decode(body)
        expect(payload, ("reason",))
        reason = bounded(payload, "reason", REASON_LIMIT)
        with self.docker_admissions.lock:
            entry = self.docker_admissions.held.get(job_id)
            if entry is None:
                raise Missing(job_id)
            ended(entry, f"its queue hold ended {'while it ran' if entry['state'] == GRANTED else 'without a grant'}: {reason}")
            return {"state": ENDED}

    def admission_stop(self, record: dict) -> str | None:
        """Args:
            record: the hub record of a running job the runner reports on.

        Returns:
            Why a running Docker job must stop now: its admission is gone
            (UNHELD), ENDED or expired, or not GRANTED (UNGRANTED); None for
            a granted one and for every other job.
        """
        if not docker_job(record):
            return None
        with self.docker_admissions.lock:
            entry = self.docker_admissions.held.get(record["id"])
            if entry is None:
                return UNHELD
            expire(entry, time.time())
            if entry["state"] == ENDED:
                return entry["reason"]
            return None if entry["state"] == GRANTED else UNGRANTED
