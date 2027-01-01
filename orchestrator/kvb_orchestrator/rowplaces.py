"""Returns:
    The approved rows that wait for a free place of the runner
    (requirement 469): how many and since when (RowPlaces.places()), and the
    refusal of each whose approval ran out before a place came free
    (RowPlaces.refuse_lapsed()), so its card is back while the places are
    still taken.

Attributes:
    LAPSE_SECONDS: how often lapses() looks for such an approval.
"""

from __future__ import annotations

import re
import sys
import threading
import time

from .errors import ToolError
from .fields import decode, expect
from .jobs import OWNER_TOLD, UNTOLD
from .running import QUEUED
from .signed import signing

LAPSE_SECONDS = 5.0
JOB = re.compile(r"[0-9a-f]{16}")
WAITING_KEYS = ("waiting",)


def lapsed(job: dict, now: float) -> bool:
    """Returns:
        Whether job is a queued operator command whose approval the runner
        would refuse now, as verifier.check() finds it expired; a row a
        standing rule approved never lapses here.
    """
    payload = (job.get("proof") or {}).get("payload") or {}
    return job["status"] == QUEUED and not job.get("kind") and payload.get("kind") == "approve" and payload["expires"] <= now


class RowPlaces:
    def record_places(self, body: bytes) -> dict:
        """Args:
            body: {"waiting"}: the ids of the queued rows the runner left
                where they are, as every place it has is taken.
        """
        payload = decode(body)
        expect(payload, WAITING_KEYS)
        waiting = payload["waiting"]
        if not isinstance(waiting, list) or not all(isinstance(job, str) and JOB.fullmatch(job) for job in waiting):
            raise ToolError("waiting must list job ids")
        self.runner_seen.left(frozenset(waiting))
        return {"waiting": len(self.runner_seen.waiting)}

    def places(self) -> dict:
        """Returns:
            {"count", "since"}: how many approved rows still wait for a place
            of the runner and when the first of them was approved, None
            without one.
        """
        waiting = self.runner_seen.waiting
        since = [job["created_ts"] for job in self.jobs.copied(lambda job: job["id"] in waiting and job["status"] == QUEUED)]
        return {"count": len(since), "since": min(since, default=None)}

    def refuse_lapsed(self, now: float) -> None:
        for job in self.jobs.copied(lambda job: lapsed(job, now)):
            self.shown_anew(job["task"])
            refused, changed = self.jobs.transition(job["id"], QUEUED, {**UNTOLD, "output": f"refused: {signing.EXPIRED}", "finished": now})
            if changed:
                self.ended(refused, False)


def lapses(hub: RowPlaces, stop: threading.Event) -> threading.Thread:
    """Args:
        hub: the hub whose queued rows are looked at.
        stop: ends the thread once set.

    Returns:
        The started daemon thread that runs refuse_lapsed() every
        LAPSE_SECONDS and prints a failed pass; a job it left with OWNER_TOLD
        false is told at the next start (tell_refused()).
    """

    def run() -> None:
        while not stop.wait(LAPSE_SECONDS):
            try:
                hub.refuse_lapsed(time.time())
            except (OSError, ValueError, KeyError) as error:
                print(f"lapsed approvals: {type(error).__name__}: {error}; restart the hub, only its start tells what stayed {OWNER_TOLD} false", file=sys.stderr, flush=True)

    thread = threading.Thread(target=run, name="lapsed approvals", daemon=True)
    thread.start()
    return thread
