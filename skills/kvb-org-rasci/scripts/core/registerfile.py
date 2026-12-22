from __future__ import annotations

import json
from collections.abc import Container


def stamped(tasks: dict[str, dict], before: dict[str, str], now: str) -> bool:
    """Returns:
        Whether a row of tasks differs from its sorted JSON dump in before,
        every such row stamped updated at now.
    """
    changed = [row for task, row in tasks.items() if before.get(task) != json.dumps(row, sort_keys=True)]
    for row in changed:
        row["updated"] = now
    return bool(changed)


def without(rows: dict[str, dict], gone: Container[str | None]) -> dict[str, dict]:
    return {task: row for task, row in rows.items() if task not in gone}
