from __future__ import annotations

from queue_fake import FAKE_QUEUE, install, queue_jobs, waiting_rows

__all__ = ["FAKE_QUEUE", "WAITING", "install", "queue_jobs", "started_rows", "waiting_rows"]
WAITING = "q-2"


def started_rows() -> list[dict]:
    """Returns:
        waiting_rows() after the override of WAITING was granted: it runs.
    """
    return [{**row, "status": "active", "position": "run", "override": True, "reason": "granted on its last poll"} if row["id"] == WAITING else row for row in waiting_rows()]
