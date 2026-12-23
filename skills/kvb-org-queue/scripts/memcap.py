"""The memory limits of queue.py holds.

Cap: --max-gb on the resident bytes of one job's process tree. queue.py's
supervise() measures the tree every poll (tree_memory()) and asks
Cap.over(); the first poll past the cap ends the tree through queue.py stop()
and the hold exits CAPPED_EXIT. The history row carries CAPPED and the run's
peak, so learning books at least that RAM for the next run of the command.

breach: which bound of the stop memory limits a watch.memory() sample
reaches, for the reason a held job shows (requirement 337).

untreed, starved: whether a history row lacks its tree's own RAM share or
was stopped by the floor before its peak; learning leaves both out.
"""

from __future__ import annotations

import math

GB = 1024**3
CAPPED = "capped"
CAPPED_EXIT = 137
TREE_ONLY = ("review",)
TREE_RAM = "tree_ram"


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
        floor: the MemAvailable percent of the host's RAM under which the
            job is stopped (requirement 337, decision 3); None for no floor.
    """

    def __init__(self, max_gb: float | None, floor: float | None) -> None:
        self.max_gb = max_gb
        self.floor = floor
        self.limit = None if max_gb is None else int(max_gb * GB)
        self.hit: dict | None = None
        self.peak = 0

    def over(self, held: int) -> bool:
        """Args:
            held: the tree's resident bytes at this poll.

        Returns:
            True the first time held passes the cap, which records hit
            ({max_gb, rss}); False without a cap, below it and after a hit.
        """
        self.peak = max(self.peak, held)
        if self.limit is None or self.hit is not None or held <= self.limit:
            return False
        self.hit = {"max_gb": self.max_gb, "rss": held}
        return True

    def starved(self, available: float | None) -> bool:
        """Args:
            available: MemAvailable in percent of the host's RAM at this
                poll, None unmeasured.

        Returns:
            True the first time available falls under the floor, which
            records hit ({floor, available, rss}, rss the tree's peak
            over() saw); False without a floor, a measure, or after a hit.
        """
        if self.floor is None or available is None or self.hit is not None or available >= self.floor:
            return False
        self.hit = {"floor": self.floor, "available": round(available, 1), "rss": self.peak}
        return True

    def reason(self) -> str | None:
        """Returns:
            The line hold prints, puts in the entry's reason and appends to
            the job log once the cap ended the job; None before a hit.
        """
        if self.hit is None:
            return None
        if "floor" in self.hit:
            return (f"capped: MemAvailable fell to {self.hit['available']:g} %, under the floor {self.hit['floor']:g} %; "
                    f"the job's process tree held {self.hit['rss'] / GB:.1f} GB resident at its peak; hold ended it")
        return f"capped: the job's process tree held {self.hit['rss'] / GB:.1f} GB resident, over --max-gb {self.max_gb:g}; hold ended it"


def breach(sample: dict[str, float | None], bound: dict[str, float], pressures: tuple[str, ...]) -> str | None:
    """Args:
        sample: watch.memory().
        bound: memory_limits.stop of the config.
        pressures: the sample keys bound from above (watch.PRESSURES["stop"],
            psi_some added under the limits file).

    Returns:
        The first bound the sample reaches, as `<key> <value> under|reaches
        the stop limit <bound>`, else None.
    """
    under = [key for key in ("available", "swap_free") if sample[key] is not None and sample[key] < bound[key]]
    over = [key for key in (*pressures, "container_swap_gb") if sample[key] is not None and sample[key] >= bound[key]]
    key = next(iter(under or over), None)
    if key is None:
        return None
    return f"{key} {sample[key]:.1f} {'under' if key in under else 'reaches'} the stop limit {bound[key]:g}"


def untreed(row: dict) -> bool:
    """Args:
        row: a history row.

    Returns:
        Whether row is a TREE_ONLY run without a finite TREE_RAM: its
        host-wide rise holds what other jobs took (requirement 337,
        decision 4). Deploy and Docker rows keep today's learning, their
        RAM sits in dockerd.
    """
    own = row.get(TREE_RAM)
    measured = isinstance(own, int | float) and not isinstance(own, bool) and math.isfinite(own)
    return row.get("kind") in TREE_ONLY and not measured


def starved(row: dict) -> bool:
    """Args:
        row: a history row.

    Returns:
        Whether the floor ended the run (Cap.starved()): the host was short
        of RAM and the job stopped before its peak, so what it took until
        then would book the next run too small (requirement 428).
    """
    hit = row.get(CAPPED)
    return isinstance(hit, dict) and "floor" in hit
