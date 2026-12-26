"""Returns:
    The thermal range table of requirement 411: per queue step its starts,
    seconds and time share and the starts each metric caused, read as counter
    differences over the range's sample rows; per fan stage its starts and
    time share, counted from the rows.
"""

from __future__ import annotations

import itertools

COUNTS = "thermal_counts"
FAN = "fan_stage"


def numeric(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def grown(values: list[float]) -> float:
    """Returns:
        How far a cumulative counter grew over values; a value below its
        predecessor is a reset, so the counter restarts from zero there.
    """
    return sum(now - before if now >= before else now for before, now in itertools.pairwise(values))


def counted(rows: list[dict], path: tuple[str, ...]) -> float:
    """Args:
        rows: sample rows in time order.
        path: the keys below thermal_counts, such as ("starts", "hold").

    Returns:
        grown() of the counter at path over the rows that carry counters; a
        row whose counters lack path counts it as 0, since the queue adds a
        key only at its first start.
    """
    values = []
    for row in rows:
        found: object = row.get(COUNTS)
        if not isinstance(found, dict):
            continue
        for key in path:
            found = found.get(key) if isinstance(found, dict) else None
        values.append(float(found) if numeric(found) else 0.0)
    return grown(values)


def names(rows: list[dict], *path: str) -> list[str]:
    """Returns:
        The sorted keys the dicts at path below thermal_counts hold in any
        of the rows.
    """
    found: set[str] = set()
    for row in rows:
        table: object = row.get(COUNTS)
        for key in path:
            table = table.get(key) if isinstance(table, dict) else None
        found.update(table if isinstance(table, dict) else ())
    return sorted(found)


def share(seconds: float, span: float) -> float | None:
    return round(seconds / span, 4) if span > 0 else None


def steps(rows: list[dict], span: float) -> dict:
    """Returns:
        {step: {"starts", "seconds", "share", "by": {metric: starts}}} over
        the rows.
    """
    table = {}
    for step in sorted({*names(rows, "starts"), *names(rows, "seconds")}):
        seconds = counted(rows, ("seconds", step))
        by = {metric: counted(rows, ("by", step, metric)) for metric in names(rows, "by", step)}
        table[step] = {"starts": counted(rows, ("starts", step)), "seconds": seconds, "share": share(seconds, span), "by": by}
    return table


def fan(rows: list[dict], span: float) -> dict:
    """Returns:
        {stage: {"starts", "share"}}: how often the rows changed into each
        fan stage and the share of the range each row's stage held until the
        next row.
    """
    staged = [(row["t"], str(row[FAN])) for row in rows if numeric(row.get("t")) and row.get(FAN) is not None]
    table: dict = {}
    for index, (t, stage) in enumerate(staged):
        entry = table.setdefault(stage, {"starts": 0, "seconds": 0.0})
        entry["starts"] += int(index > 0 and staged[index - 1][1] != stage)
        entry["seconds"] += staged[index + 1][0] - t if index + 1 < len(staged) else 0.0
    return {stage: {"starts": entry["starts"], "share": share(entry["seconds"], span)} for stage, entry in table.items()}


def summary(rows: list[dict]) -> dict:
    """Args:
        rows: the range's sample rows in time order.

    Returns:
        {"span", "steps", "fan"}: the seconds between the first and last
        timed row, steps() and fan() over them.
    """
    times = [row["t"] for row in rows if numeric(row.get("t"))]
    span = times[-1] - times[0] if times else 0.0
    return {"span": span, "steps": steps(rows, span), "fan": fan(rows, span)}
