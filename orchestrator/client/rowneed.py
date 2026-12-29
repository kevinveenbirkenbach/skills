from __future__ import annotations

NEED = "need_gb"
SIGNED = "need"
LIMIT = 999_999


def stated(row: dict) -> int | None:
    """Args:
        row: a register row, or the job the hub made of it.

    Returns:
        The disk in GB operator.py add --need-gb stated for it (requirement
        476), None without one and for all but a whole number up to LIMIT.
    """
    need = row.get(NEED)
    return need if type(need) is int and 0 <= need <= LIMIT else None


def bound(item: dict, row: dict) -> dict:
    """Args:
        item: signing.operator_item() of row.
        row: as stated() takes it.

    Returns:
        item with the stated need as the text its card shows, item itself for
        a row that states none.
    """
    need = stated(row)
    return item if need is None else {**item, SIGNED: f"{need} GB"}


def flags(job: dict) -> list[str] | None:
    """Returns:
        What the hold of the job takes for its stated need, [] without one;
        None for a need stated() does not take.
    """
    if job.get(NEED) is None:
        return []
    need = stated(job)
    return None if need is None else [f"--{NEED.replace('_', '-')}={need}"]
