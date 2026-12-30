"""Returns:
    declined_words(), what the agent of a commit row reads once the
        operator declines it after its approval expired (requirement 420).
    Declining, the hub's half of that decline.
"""

from __future__ import annotations

import datetime
import time

from .denying import denial_text, denied_what
from .records import linked_status
from .register import OPERATOR
from .signed import signing

DECLINED = "declined by the operator: its approval had expired"
EMPTY = "-"


def declined_words(task: str, lapsed: list[dict], feedback: str) -> str:
    """Args:
        task: the declined operator row.
        lapsed: the approved reviews its verify steps check whose passkey
            proof has expired, at least one.
        feedback: the operator's comment, empty for none.

    Returns:
        The text of the one radio call to the row's agent, with the time the
        first of those approvals expired in UTC.
    """
    named = ", ".join(f"review {review['id']}, tree {review['tree']}" for review in lapsed)
    since = datetime.datetime.fromtimestamp(min(review["proof"]["payload"]["expires"] for review in lapsed), datetime.UTC).isoformat(timespec="seconds")
    return f"declined: {task.removeprefix(OPERATOR)} ({named}), approval expired {since}; feedback: {feedback or EMPTY}"


class Declining:
    def lapsed_approvals(self, row: dict) -> list[dict]:
        """Args:
            row: an operator row.

        Returns:
            The approved reviews its verify steps check whose passkey proof
            has expired; none for a row that checks no such review.
        """
        now = time.time()
        found = [self.reviews.get(review_id) for review_id in signing.verified_reviews(row["command"])]
        return [review for review in found if linked_status(review, now) == "expired"]

    def declinable(self, row: dict) -> bool:
        """Returns:
            Whether the operator may decline row although a job of it waits:
            its approval has expired, so that run would only skip it, and no
            job of it runs, neither in the hub nor in a terminal.
        """
        if not self.lapsed_approvals(row) or row["task"] in self.cli_rows():
            return False
        return not self.jobs.copied(lambda job: job["task"] == row["task"] and job["status"] == "running")

    def end_waiting(self, row: dict) -> bool:
        """Args:
            row: a row the operator declines.

        Returns:
            Whether no job of it is left that waits or runs: the queued jobs
            of a declinable() row end as refused before a runner claims them;
            False while one runs.
        """
        if row["task"] not in self.open_jobs():
            return True
        if not self.declinable(row):
            return False
        ended = {"status": "refused", "output": DECLINED, "finished": time.time(), "dismissed": True}
        waiting = self.jobs.copied(lambda job: job["task"] == row["task"] and job["status"] == "queued")
        return all(self.jobs.transition(job["id"], "queued", ended)[1] for job in waiting)

    def told_words(self, item: dict, who: str, record: dict, late: str) -> str:
        """Args:
            item: a denied batch item with its note.
            who: the requester the denial names.
            record: the item's ledger record; for kind operator its register
                row.
            late: what denied_what() adds for a lapsed ask or decision.

        Returns:
            What the radio tells the agent: declined_words() for a row whose
            approval has expired, else denial_text().
        """
        lapsed = self.lapsed_approvals(record) if item["kind"] == "operator" else []
        if lapsed:
            return declined_words(record["task"], lapsed, item["note"]["reason"])
        return denial_text(denied_what(item["kind"], record, late), self.addressee(who)[0], item["note"]["reason"])
