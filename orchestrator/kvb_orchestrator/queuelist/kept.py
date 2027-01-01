"""The rows of `queue.py list --json` the hub read last, kept while a later run gives none."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ORDER_AGAIN = 15


@dataclass
class KeptRows:
    """Args:
        script: the queue.py that listed the rows; another one keeps none.
        jobs: the rows of the last run that listed any, None before it.
        read: when that run started.
        tried: when the last run started.
        failed: whether the last run gave no rows.
    """

    script: Path | None = None
    jobs: list[dict] | None = None
    read: float = 0.0
    tried: float = 0.0
    failed: bool = False

    def take(self, script: Path, jobs: list[dict] | None, now: float) -> None:
        """Args:
            script: the queue.py that ran.
            jobs: what its run listed, None when it gave no rows.
            now: the epoch seconds the run is stamped with.
        """
        self.tried, self.failed = now, jobs is None
        if jobs is not None or script != self.script:
            self.script, self.jobs, self.read = script, jobs, now

    def due(self, now: float, window: float) -> bool:
        """Args:
            now: epoch seconds.
            window: how many seconds rows are fresh.

        Returns:
            Whether the next run is due: window after one that listed rows,
            ORDER_AGAIN after one that gave none.
        """
        return now - self.tried >= (ORDER_AGAIN if self.failed else window)

    def of(self, live: frozenset[str]) -> list[dict] | None:
        """Args:
            live: live_ids() of the queue entries the hub reads.

        Returns:
            The rows; after a run that gave none, those whose job is still
            live, None without any.
        """
        if not self.failed or self.jobs is None:
            return self.jobs
        return [job for job in self.jobs if job["id"] in live] or None

    def since(self) -> float | None:
        """Returns:
            When the rows were read, once a later run gave none; None while
            they are the newest, or without any.
        """
        return self.read if self.failed and self.jobs is not None else None

    def shown(self, jobs: list[dict] | None) -> dict[str, float]:
        """Args:
            jobs: the rows the state shows, as of() gives them.

        Returns:
            {"queue_kept": since()} while older rows are shown, else {}.
        """
        since = self.since()
        return {"queue_kept": since} if since is not None and jobs else {}
