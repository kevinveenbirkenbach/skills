from __future__ import annotations

from types import ModuleType


def summary(radio: ModuleType, rows: list[dict]) -> list[str]:
    """Args:
        radio: radio.py.
        rows: rows of its store.

    Returns:
        One line per class and sender, a principal's after MARK: the count
        and the newest row's time and text, receipts without; radio first.
    """
    untrusted, classes = radio.untrusted, (*radio.RADIO, *radio.MAIL)
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        if radio.kind(row) != "receipt":
            groups.setdefault((radio.kind(row), f"{radio.sibling('acl').mark(row)}{untrusted.name(row.get('from'))}"), []).append(row)
    lines = []
    for (cls, peer), group in sorted(groups.items(), key=lambda item: (classes.index(item[0][0]), item[0][1])):
        last = max(group, key=lambda row: row["ts"])
        lines.append(untrusted.brief(f"{cls.upper()} {peer}: {len(group)}, last {untrusted.clock(last['ts'])}: {untrusted.text(last.get('text'))}", radio.BRIEF))
    return lines
