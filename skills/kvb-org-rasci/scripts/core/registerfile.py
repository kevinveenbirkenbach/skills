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


def refs(entry: dict) -> list[str]:
    return [artifact["ref"] for artifact in entry.get("artifacts", [])]


def record(entry: dict, added: list[str], dropped: list[str], now: str) -> None:
    """Args:
        entry: a register row; its artifacts lose dropped and gain each of
            added it does not have, stamped now.
    """
    kept = [artifact for artifact in entry.pop("artifacts", []) if artifact["ref"] not in dropped]
    known = {artifact["ref"] for artifact in kept}
    kept += [{"ref": ref, "added": now} for ref in dict.fromkeys(added) if ref not in known]
    if kept:
        entry["artifacts"] = kept


def running(entry: dict) -> str:
    """Returns:
        Where and since when the command of an operator row runs, "" when it
        does not; climark.py of kvb-org-operator sets and drops that mark.
    """
    mark = entry.get("cli")
    if not isinstance(mark, dict) or mark.get("state") != "running":
        return ""
    return f"runs in {'the hub' if mark.get('source') == 'gui' else 'a terminal'} since {mark.get('started')}"


def shown(entry: dict) -> str:
    """Returns:
        The status of a row, with what running() says behind it.
    """
    return ", ".join(filter(None, (entry["status"], running(entry))))


def without(rows: dict[str, dict], gone: Container[str | None]) -> dict[str, dict]:
    return {task: row for task, row in rows.items() if task not in gone}
