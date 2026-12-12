"""The memory cap of one queue.py hold: --max-gb on the resident bytes of the job's process tree.

queue.py's supervise() measures the tree every poll (tree_memory()) and asks
Cap.over(); the first poll past the cap ends the tree through queue.py stop()
and the hold exits CAPPED_EXIT. The history row carries CAPPED and the run's
peak, so learning books at least that RAM for the next run of the command.
"""

from __future__ import annotations

GB = 1024**3
CAPPED = "capped"
CAPPED_EXIT = 137


def problem(max_gb: float | None) -> str | None:
    """Returns:
        Why --max-gb is refused (not above 0), None for a fitting value or
        none.
    """
    return None if max_gb is None or max_gb > 0 else "--max-gb must be more than 0"


class Cap:
    """Args:
        max_gb: the most resident GB (GiB, as review_lenses.LENS_MEMORY_GB
            counts them) the job's process tree may hold; None caps nothing.
    """

    def __init__(self, max_gb: float | None) -> None:
        self.max_gb = max_gb
        self.limit = None if max_gb is None else int(max_gb * GB)
        self.hit: dict | None = None

    def over(self, held: int) -> bool:
        """Args:
            held: the tree's resident bytes at this poll.

        Returns:
            True the first time held passes the cap, which records hit
            ({max_gb, rss}); False without a cap, below it and after a hit.
        """
        if self.limit is None or self.hit is not None or held <= self.limit:
            return False
        self.hit = {"max_gb": self.max_gb, "rss": held}
        return True

    def reason(self) -> str | None:
        """Returns:
            The line hold prints, puts in the entry's reason and appends to
            the job log once the cap ended the job; None before a hit.
        """
        if self.hit is None:
            return None
        return f"capped: the job's process tree held {self.hit['rss'] / GB:.1f} GB resident, over --max-gb {self.max_gb:g}; hold ended it"
