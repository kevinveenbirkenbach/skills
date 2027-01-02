"""The warning for a job that waits too long (requirement 380): waiting moves
no job, so the operator hears of it and may pin it with `queue.py jump`.

Args:
    policy.warn_minutes of the watch config: how long a job may wait.
"""

from __future__ import annotations

NAME = "warn_minutes"
KEY = "waits_past_minutes"


def starved(entry: dict, competing: list[str], minutes: int, now: float) -> bool:
    """Args:
        entry: an entry of the queue.
        competing: the ids the last pass ranked; an entry set aside by
            `queue.py park`, one that waits for another task and one whose
            holder polls no more are not among them.
        minutes: policy.warn_minutes.
        now: epoch seconds.

    Returns:
        Whether it waits longer than that, and no jump pins it yet.
    """
    return entry["id"] in competing and "jump" not in entry and now - entry["enqueued"] > minutes * 60
