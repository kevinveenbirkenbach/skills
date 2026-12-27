"""Returns:
    CANCEL_ROUTE, CANCEL_SIGN_ROUTE, CANCEL_ACTIONS: the page's signed
        ⏹ Cancel row of a running operator command (requirement 280).
    CANCEL_KIND: the kind of the item the passkey signs for it.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field

from .errors import Conflict, Missing, ToolError, Unsigned
from .fields import decode, expect
from .fields import field as id_field

CANCEL_ROUTE = "/api/jobs/cancel"
CANCEL_SIGN_ROUTE = "/api/jobs/cancel/sign"
CANCEL_ACTIONS = {CANCEL_ROUTE: "cancel_job", CANCEL_SIGN_ROUTE: "sign_cancel"}
CANCEL_KIND = "job-cancel"


@dataclass
class JobCancels:
    """
    Args:
        wanted: the ids of the jobs the operator cancelled, each held until
            the runner's next report of that job takes it.
    """

    wanted: set[str] = field(default_factory=set)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def put(self, job_id: str) -> None:
        with self.lock:
            self.wanted.add(job_id)

    def take(self, job_id: str) -> bool:
        with self.lock:
            found = job_id in self.wanted
            self.wanted.discard(job_id)
            return found


def cancel_item(job_id: str) -> dict:
    """Returns:
        The item the passkey signs to cancel exactly that job, so a proof
        never carries over to another job.
    """
    return {"kind": CANCEL_KIND, "job": job_id}


class JobCancelling:
    def cancellable(self, payload: dict) -> str:
        """Returns:
            The job id of a page body, once that job is a running operator
            command.

        Raises:
            Missing for an unknown job, Conflict for a job that does not run
            or is no operator command.
        """
        job_id = id_field(payload, "id")
        record = self.jobs.get(job_id)
        if record is None:
            raise Missing(job_id)
        if record["status"] != "running" or record.get("kind"):
            raise Conflict({"id": job_id, "status": record["status"]})
        return job_id

    def sign_cancel(self, body: bytes) -> dict:
        """Args:
            body: {"id"}: the running job.

        Returns:
            challenge_for() over cancel_item() of exactly that job.
        """
        payload = decode(body)
        expect(payload, ("id",))
        return self.challenge_for([cancel_item(self.cancellable(payload))])

    def cancel_job(self, body: bytes) -> dict:
        """Args:
            body: {"id", "proof"} from the page: the job and the passkey
                proof over cancel_item() of exactly that job; a missing proof
                counts as none.

        Returns:
            {"id", "cancel": true} once the cancel waits for the runner's
            next report of that job, which then stops its process group;
            Conflict as cancellable() says; Unsigned (403) for no proof or
            one no pinned key signed for that job, which stores nothing.
        """
        payload = {"proof": None, **decode(body)}
        expect(payload, ("id", "proof"))
        job_id = self.cancellable(payload)
        try:
            self.operator_proven(payload["proof"], cancel_item(job_id))
        except ToolError as error:
            raise Unsigned(str(error)) from None
        self.job_cancels.put(job_id)
        self.log.add({"kind": "approval", "title": f"Cancel row: {job_id}", "text": job_id, "ref": {"kind": CANCEL_KIND, "id": job_id, "verb": "cancel"}})
        return {"id": job_id, "cancel": True}
