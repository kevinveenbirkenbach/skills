from __future__ import annotations

import json
import statistics
from pathlib import Path

from kvbq_common import (
    DURATIONS,
    HISTORIES,
    LEARNED,
    REVIEW_KIND,
    ROWS,
    history,
    memcap,
)
from kvbq_settings import caps
from kvbq_signatures import key_of


def marks(paths: tuple[Path, ...]) -> tuple[tuple[int, int, int] | None, ...]:
    found = []
    for path in paths:
        try:
            info = path.stat()
        except OSError:
            found.append(None)
        else:
            found.append((info.st_ino, info.st_mtime_ns, info.st_size))
    return tuple(found)


def history_rows() -> list[dict]:
    """Returns:
        history.read over HISTORIES, read once per process while both files
        keep their inode, mtime and size, for learned(), durations_of() and
        cmd_learned() alike.
    """
    key = json.dumps(marks(HISTORIES))
    if key not in ROWS:
        ROWS.clear()
        ROWS[key] = history.read(unshadowed(HISTORIES))
    return ROWS[key]


def unshadowed(paths: tuple[Path, ...]) -> tuple[Path, ...]:
    """Args:
        paths: history files, the first one of each id winning in
            history.read().

    Returns:
        paths without each file whose bytes end on a line break and open the
        bytes of an earlier one, as the KEPT mirror of a fully mirrored
        history does: every line of it is a line of that earlier file, so
        history.read() takes no row from it; a file that cannot be read
        stays for history.read() to judge.
    """
    kept, seen = [], []
    for path in paths:
        try:
            data = path.read_bytes()
        except OSError:
            kept.append(path)
            continue
        if data[-1:] in (b"", b"\n") and any(earlier.startswith(data) for earlier in seen):
            continue
        kept.append(path)
        seen.append(data)
    return tuple(kept)


def learnable(rows: list[dict]) -> list[dict]:
    """Returns:
        rows without the tree-only runs lacking their tree's RAM share
        (memcap.untreed()), what learned() teaches history.learn().
    """
    return [row for row in rows if not memcap.untreed(row)]


def learned(cfg: dict, now: float) -> tuple[dict[str, dict], dict[str, dict]]:
    """Returns:
        history.learn over HISTORIES, its signatures joined by
        subkinded(), computed once per process while both files keep their
        inode, mtime and size and cfg its learning keys; a row that leaves
        the window meanwhile counts until the next change.
    """
    key = json.dumps([marks(HISTORIES), cfg.get("light_kinds"), cfg.get(history.RAM_CAP), cfg.get("load_limits"), cfg.get(history.WINDOW_KEY)], sort_keys=True)
    if key not in LEARNED:
        LEARNED.clear()
        rows = learnable(history_rows())
        signatures, kinds = history.learn(rows, now, cfg)
        LEARNED[key] = {**signatures, **subkinded(rows, now, cfg)}, kinds
    return LEARNED[key]


def subkinded(rows: list[dict], now: float, cfg: dict) -> dict[tuple[str, str], dict]:
    """Args:
        rows: the learnable history rows.
        now: epoch seconds.
        cfg: the config, as history.learn() takes it.

    Returns:
        {(subkind, signature): stats} of history.learn() over the review
        rows naming a history.SUBKIND (`review/<size bucket>`), each counted
        under its subkind as its kind, so a review learns its footprint and
        margin from the runs of its own subkind only (requirement 417).
    """
    named = [{**row, "kind": row[history.SUBKIND]} for row in rows if row["kind"] == REVIEW_KIND and row.get(history.SUBKIND)]
    return {key: stats for key, stats in history.learn(named, now, cfg)[0].items() if key[0] != history.ANY_KIND}


def durations_of(now: float) -> dict:
    """Returns:
        history.durations over HISTORIES, computed once per process while
        both files keep their inode, mtime and size, as learned() does.
    """
    key = json.dumps(marks(HISTORIES))
    if key not in DURATIONS:
        DURATIONS.clear()
        DURATIONS[key] = history.durations(history_rows(), now)
    return DURATIONS[key]


def run_spread(found: dict, entry: dict) -> dict[str, int]:
    """Args:
        found: durations_of().
        entry: a queue entry.

    Returns:
        {p85_s, p95_s}: the 85th and 95th percentile run seconds of an
        active entry's kind once history.MIN_RUNS of its runs exist, the
        marks the clock ring fills to and turns amber and red past
        (requirement 316); {} else.
    """
    runs = found.get(history.ETA_KIND, {}).get(entry["kind"], []) if entry["status"] == "active" else []
    if len(runs) < history.MIN_RUNS:
        return {}
    cuts = statistics.quantiles(runs, n=20, method="inclusive")
    return {"p85_s": round(cuts[16] * 60), "p95_s": round(cuts[18] * 60)}


def timing_of(entries: list[dict], order: list[str], found: dict, now: float) -> dict[str, dict]:
    """Time each entry for the hub's cards (requirement 248, decision 6).

    Args:
      entries: the queue entries.
      order: the waiting entry ids in list order.
      found: durations_of().
      now: epoch seconds.

    Returns:
      {entry id: {enqueued, granted (None while waiting), start_eta_s (the
      seconds until a waiting entry is expected to start, history.eta_by()
      over the running entries and those listed before it with the ETA
      step-down; None while running or when one of them has no estimate),
      run_s (the expected run seconds of history.expected(), or None) and
      eta_source (its source, or None)}}.
    """
    keys = {e["id"]: key_of(e) for e in entries}

    def minutes(key: tuple[str, tuple[str, ...]]) -> float | None:
        return history.expected(found, *key)[0]

    running = [(keys[e["id"]], e["granted"]) for e in entries if e["status"] == "active"]
    starts: dict[str, float | None] = {}
    for at, entry_id in enumerate(order):
        start = history.eta_by(minutes, running, [keys[i] for i in order[:at]], now)
        starts[entry_id] = None if start is None else round(start * 60)
    timed = {}
    for e in entries:
        run, source = history.expected(found, *keys[e["id"]])
        timed[e["id"]] = {"enqueued": e["enqueued"], "granted": e["granted"], "start_eta_s": starts.get(e["id"]),
                          "run_s": None if run is None else round(run * 60), "eta_source": source}
    return timed


def limits(cfg: dict, kinds: dict[str, dict], entries: list[dict]) -> dict[str, tuple[int, str]]:
    return history.slot_limits(kinds, caps(cfg), {*cfg["slot_need_gb"], *(e["kind"] for e in entries)})
