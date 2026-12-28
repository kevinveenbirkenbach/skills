from __future__ import annotations

import contextlib
import json
import statistics
import time
from collections.abc import Callable
from pathlib import Path

from kvbq_common import (
    CODE,
    DURATIONS,
    HISTORIES,
    LEARNED,
    LESSON,
    LESSON_LOCK,
    LESSON_WAIT,
    POLL_SECONDS,
    REVIEW_KIND,
    ROWS,
    history,
    memcap,
    nofollow,
    shortlane,
    watch,
)
from kvbq_settings import caps
from kvbq_signatures import key_of

Maps = tuple[dict[tuple[str, str], dict], dict[str, dict]]
Lesson = tuple[str, str]


def mark() -> str:
    """Returns:
        The inode, mtime and size of the council's history as JSON, null
        without one: what was learned from the HISTORIES holds until it
        changes. The kept copy behind it gets each row later and brings no
        run of its own, so it outdates nothing.
    """
    try:
        info = HISTORIES[0].stat()
    except OSError:
        return json.dumps(None)
    return json.dumps([info.st_ino, info.st_mtime_ns, info.st_size])


def history_rows() -> list[dict]:
    """Returns:
        history.read over HISTORIES, read once per process while mark()
        stands, for taught(), durations_of() and cmd_learned() alike.
    """
    key = mark()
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
        (memcap.untreed()) and the runs the RAM floor cut short
        (memcap.starved()), what taught() gives history.learn().
    """
    return [row for row in rows if not memcap.untreed(row) and not memcap.starved(row)]


def learned(cfg: dict, now: float, patience: float) -> Maps:
    """Args:
        cfg: the config; the queue's CODE and the learning keys of cfg bind
            what is learned.
        now: epoch seconds.
        patience: seconds the maps may lag behind the newest runs: 0 for
            none, LESSON_LAG for a waiting hold, which so never reads the
            whole history itself while the job that just ended still learns
            it (teach()), math.inf for what one more run hardly changes.

    Returns:
        bookable() of taught(), learned once per council (shared()) while
        mark() stands; a row that leaves the window meanwhile counts until
        the next change. A pass calls it before it takes the store lock,
        never under it.
    """
    bound = json.dumps([CODE, cfg.get("light_kinds"), cfg.get(history.RAM_CAP), cfg.get("load_limits"), cfg.get(history.WINDOW_KEY)], sort_keys=True)
    lesson = bound, mark()
    if lesson not in LEARNED:
        found, maps = shared(lesson, lambda: bookable(*taught(cfg, now)), patience)
        LEARNED.clear()
        LEARNED[found] = maps
        return maps
    return LEARNED[lesson]


def taught(cfg: dict, now: float) -> Maps:
    """Returns:
        history.learn over the learnable() rows of HISTORIES, its signatures
        joined by subkinded() and marked by shortened(): every command, for
        `history` and `learned`, which only show what was learned and write
        nothing.
    """
    rows = learnable(history_rows())
    signatures, kinds = history.learn(rows, now, cfg)
    return shortened({**signatures, **subkinded(rows, now, cfg)}, now), kinds


def shortened(signatures: dict[tuple[str, str], dict], now: float) -> dict[tuple[str, str], dict]:
    """Args:
        signatures: the signature map of history.learn().
        now: epoch seconds.

    Returns:
        signatures with shortlane.SMALL, the shortlane.proven_ids() of its
        rows of the last history.WINDOW_SECONDS, on each that has one; every
        row judged, also those learnable() leaves out, but none that ends
        more than one poll ahead: a clock set back would keep it the newest,
        while a run that ended as this pass began still counts.
    """
    recent = [row for row in history_rows() if -POLL_SECONDS <= now - row["end"] <= history.WINDOW_SECONDS]
    short = {key: names for key, rows in history.grouped(recent, history.SIGNATURE_KEY).items() if (names := shortlane.proven_ids(rows))}
    return {key: {**stats, shortlane.SMALL: short[key]} if key in short else stats for key, stats in signatures.items()}


def bookable(signatures: dict[tuple[str, str], dict], kinds: dict[str, dict]) -> Maps:
    """Returns:
        Both maps, signatures without each command that ran fewer than
        history.MIN_RUNS times over every kind, a shortlane.SMALL one kept:
        history.own() and wider() read none of them, and most commands run
        once.
    """
    counts = {command: stats["runs"] for (kind, command), stats in signatures.items() if kind == history.ANY_KIND}
    return {key: stats for key, stats in signatures.items() if counts[key[1]] >= history.MIN_RUNS or shortlane.SMALL in stats}, kinds


def shared(lesson: Lesson, learn: Callable[[], Maps], patience: float) -> tuple[Lesson, Maps]:
    """Args:
        lesson: (the code and config, the history) the maps come from.
        learn: learns the maps anew.
        patience: as learned() takes it.

    Returns:
        recalled() of lesson, else lesson and learn() of the one process
        that holds LESSON_LOCK, kept in LESSON for every other one; a
        process that gets no lock within LESSON_WAIT seconds, or a council
        root that takes no file, learns on its own.
    """
    if (kept := recalled(lesson, patience)) is not None:
        return kept
    with contextlib.suppress(OSError), nofollow.locked(watch.ROOT, LESSON_LOCK, 0o600, LESSON_WAIT):
        if (kept := recalled(lesson, patience)) is None:
            kept = lesson, learn()
            signatures, kinds = kept[1]
            maps = {"signatures": [[*name, stats] for name, stats in signatures.items()], "kinds": kinds}
            nofollow.replace(watch.ROOT, LESSON, "\n".join([*lesson, json.dumps(maps)]), 0o600)
    return (lesson, learn()) if kept is None else kept


def recalled(lesson: Lesson, patience: float) -> tuple[Lesson, Maps] | None:
    """Args:
        lesson: (the code and config, the history) the maps shall come from.
        patience: seconds after it was written in which a LESSON from an
            older history still counts.

    Returns:
        (the lesson LESSON keeps, its maps), None while it comes from
        another code or config, comes from an older history and is not
        younger than patience (one dated in the future never is), is
        missing or holds no such maps.
    """
    try:
        bound, seen, body = nofollow.read_text(watch.ROOT, LESSON).split("\n", 2)
        if bound != lesson[0] or (seen != lesson[1] and not 0 <= time.time() - LESSON.stat().st_mtime < patience):
            return None
        maps = json.loads(body)
        return (bound, seen), ({(kind, command): stats for kind, command, stats in maps["signatures"]}, maps["kinds"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def forget() -> None:
    """Drops what was learned, here and in LESSON, so the next pass learns anew."""
    LEARNED.clear()
    with contextlib.suppress(OSError):
        LESSON.unlink()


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
        mark() stands.
    """
    key = mark()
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
