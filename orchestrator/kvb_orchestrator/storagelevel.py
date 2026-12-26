"""Returns:
    SOURCES: the host readings the recycle button judges (requirement 274).
    BANDS: the limits.json levels a source is judged against, in order.
    LOOKS: the button's looks: neutral below upper, relevant from upper to
        stop, danger from stop on.
    READING_AGE: the most seconds the newest sample may lie from now; an
        older one counts as no reading.
"""

from __future__ import annotations

import math
from pathlib import Path

from .records import epoch, parse_line
from .speechgate import TAIL, tail_lines

SOURCES = ("disk", "ram", "swap")
BANDS = ("upper", "stop", "mayday")
LOOKS = ("neutral", "relevant", "danger")
READING_AGE = 600
CALM = {"level": "neutral", "red": 0.0, "source": None, "value": None, "band": None, "limit": None}


def share(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) and 0 <= value <= 100 else None


def disk_share(disks: object) -> float | None:
    """Args:
        disks: a sample's disks, each {mount, used, total} in bytes.

    Returns:
        The used percent of the fullest disk; None without one readable disk.
    """
    found = []
    for disk in disks if isinstance(disks, list) else []:
        used, total = (disk.get("used"), disk.get("total")) if isinstance(disk, dict) else (None, None)
        if all(isinstance(value, int | float) and not isinstance(value, bool) for value in (used, total)) and total > 0:
            found.append(share(100 * used / total))
    return max((value for value in found if value is not None), default=None)


def readings(row: dict | None) -> dict[str, float | None]:
    """Args:
        row: one samples.jsonl row of the host sampler, None without one.

    Returns:
        {disk, ram, swap}: each a percent from 0 to 100, None where the row
        carries no reading.
    """
    if not isinstance(row, dict):
        return dict.fromkeys(SOURCES)
    return {"disk": disk_share(row.get("disks")), "ram": share(row.get("ram")), "swap": share(row.get("swap"))}


def latest_readings(path: Path, now: float) -> dict[str, float | None]:
    """Args:
        path: samples.jsonl of the host sampler.
        now: the current time in epoch seconds.

    Returns:
        readings() of the newest timed row when it lies at most READING_AGE
        seconds from now, else readings() of none.
    """
    for row in map(parse_line, reversed(tail_lines(path, TAIL))):
        t = None if row is None else epoch(row.get("t"))
        if t is not None:
            return readings(row if abs(now - t) <= READING_AGE else None)
    return readings(None)


def stage(value: float, band: dict[str, float]) -> tuple[int, float]:
    """Returns:
        (stage, fraction): 0 below upper, 1 from upper to stop, 2 from stop to
        mayday, 3 at mayday and above; fraction is the share of the way
        through that stage, 1 at mayday.
    """
    edges = [0.0, *(band[name] for name in BANDS)]
    if value >= edges[3]:
        return 3, 1.0
    index = max(position for position in range(3) if value >= edges[position])
    low, high = edges[index], edges[index + 1]
    return index, (value - low) / (high - low) if high > low else 0.0


def storage_level(found: dict[str, float | None], bands: dict | None) -> dict:
    """Args:
        found: readings(): {disk, ram, swap} in percent, None where missing.
        bands: limits.json with every level as its percent (limits.py
            resolved()), None without limits.json; a source whose upper,
            stop or mayday is not a percent counts as unjudged.

    Returns:
        {level, red, source, value, band, limit} of the worst source: level
        one of LOOKS, red the share from orange to red (0 below stop, the way
        from stop to mayday, 1 at mayday), source the deciding metric, value
        its percent, band the highest level it reached (upper below that) and
        limit that level's percent. A missing source or band counts as below
        upper; with none judged CALM.
    """
    worst, decided = None, None
    for source in SOURCES:
        value, band = found.get(source), (bands or {}).get(source)
        levels = {name: share(band.get(name)) for name in BANDS} if isinstance(band, dict) else {}
        if value is None or None in levels.values() or len(levels) < len(BANDS):
            continue
        rank = stage(value, levels)
        if worst is None or rank > worst:
            worst, decided = rank, (source, value, levels)
    if worst is None:
        return dict(CALM)
    (index, fraction), (source, value, levels) = worst, decided
    band = BANDS[max(index - 1, 0)]
    red = 0.0 if index < 2 else round(min(1.0, fraction), 3)
    return {"level": LOOKS[min(index, 2)], "red": red, "source": source, "value": round(value, 1), "band": band, "limit": round(levels[band], 1)}
