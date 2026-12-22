from __future__ import annotations

import contextlib
import os
import sys
import traceback
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import NoReturn, TypeVar

Found = TypeVar("Found")
REASON = "queue evaluation failed: "
POSTED = "evaluation_posts"
FAILED = "evaluation_failed"
UNGRANTED = "grant_failed"
FORGET_SECONDS = 86400.0
TEXT_LIMIT = 300
LABEL = "posted the evaluation failure"
UNRANKED = "; positions follow arrival, not the grant order"


def attempted(read: Callable[[], Found]) -> Callable[[], Found]:
    """Args:
        read: what a pass needs and may raise, read before the store lock.

    Returns:
        A callable that gives what read() returned or raises what it
        raised, so the pass under the lock waits for nothing and its own
        failsafe still meets the error.
    """
    try:
        found = read()
    except (Exception, SystemExit) as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; the pass raises it again
        return partial(again, error)
    return lambda: found


def again(error: BaseException) -> NoReturn:
    raise error


def named(error: BaseException) -> str:
    """Returns:
        `<type>: <message>` of error, its type alone without a message.
    """
    text = str(error)
    return f"{type(error).__name__}: {text}" if text else type(error).__name__


def where(error: BaseException, root: Path) -> str:
    """Returns:
        ` at <file below root>:<line>` of the innermost frame error passed
        inside root, the skills tree; "" without one.
    """
    inside = [
        (path, frame.lineno) for frame in traceback.extract_tb(error.__traceback__)
        if (path := Path(os.path.realpath(frame.filename))).is_relative_to(root)
    ]
    return f" at {inside[-1][0].relative_to(root)}:{inside[-1][1]}" if inside else ""


def key_of(error: BaseException, root: Path) -> str:
    """Returns:
        The type of error and where() it was raised, without its message.
    """
    return type(error).__name__ + where(error, root)


def reason(error: BaseException) -> str:
    return REASON + named(error)


def lines(error: BaseException) -> list[str]:
    return "".join(traceback.format_exception(error)).splitlines()


def logged(error: BaseException, seen: set[str], root: Path) -> list[str]:
    """Args:
        error: the exception the evaluation raised.
        seen: the key_of() of every error this hold logged; it gains the key
            of error.
        root: the skills tree (where()).

    Returns:
        lines() of error the first time seen meets its key, [] after.
    """
    key = key_of(error, root)
    if key in seen:
        return []
    seen.add(key)
    return lines(error)


def claims(data: dict, now: float) -> dict[str, float]:
    """Returns:
        The {key_of(): epoch seconds any hold last met it} items POSTED of
        the store data holds that met it within FORGET_SECONDS of now, every
        other item left out.
    """
    stored = data.get(POSTED)
    if not isinstance(stored, dict):
        return {}
    return {key: seen for key, seen in stored.items() if isinstance(seen, int | float) and now - seen < FORGET_SECONDS}


def posted(data: dict, error: BaseException, prefix: str, root: Path, now: float) -> list[tuple[str, list[str]]]:
    """Args:
        data: the queue store under its lock; POSTED keeps the claims()
            across every hold.
        error: the exception the evaluation raised.
        prefix: the queue's prefix of radio texts.
        root: the skills tree (key_of()).
        now: epoch seconds of the pass.

    Returns:
        [(LABEL, the radio.py argv of one security message naming error)]
        while no claim holds its key_of(), [] for a repeat (requirement
        286, decision 2); either way the claim of that key renews to now,
        so it posts again only after FORGET_SECONDS without it or once
        release() dropped it for a failed send.
    """
    key = key_of(error, root)
    held = claims(data, now)
    data[POSTED] = {**held, key: now}
    if key in held:
        return []
    text = f"{prefix}{REASON}{named(error)}"[:TEXT_LIMIT] + where(error, root)
    return [(LABEL, ["send", "security", text + "; waiting holds keep their entries, grant nothing and decide again every poll"])]


def release(data: dict, error: BaseException, root: Path) -> None:
    """Args:
        data: the queue store under its lock.
        error: the exception whose post failed to send; its claim goes, so
            the next poll that meets it posts again.
        root: the skills tree (key_of()).
    """
    stored = data.get(POSTED)
    if isinstance(stored, dict):
        stored.pop(key_of(error, root), None)


def told(error: BaseException, what: str) -> None:
    """Args:
        error: an exception of a running job's supervision or history row;
            stderr gets what and lines() of it, unless stderr itself refuses
            them.
        what: what failed and what the hold does instead.
    """
    with contextlib.suppress(OSError):
        print("\n".join(f"queue: {line}" for line in [what, *lines(error)]), file=sys.stderr, flush=True)


def unranked(entries: list[dict], error: BaseException, steps: dict[str, list[str]]) -> dict[str, str]:
    """Returns:
        {waiting entry id: reason() of error} in arrival order, what `queue.py
        list` shows in place of a pass that raised; steps gets that reason as
        the trace of each.
    """
    shown = reason(error)
    waiting = sorted((e for e in entries if e["status"] == "waiting"), key=lambda e: e["seq"])
    steps.update({e["id"]: [shown] for e in waiting})
    return {e["id"]: shown for e in waiting}


def untimed(entries: list[dict]) -> dict[str, dict]:
    """Returns:
        The timing `queue.py list --json` shows per entry while its timing
        raised: enqueued and granted, no estimate.
    """
    return {e["id"]: {"enqueued": e["enqueued"], "granted": e["granted"], "start_eta_s": None, "run_s": None, "eta_source": None} for e in entries}


def banner(failed: BaseException | None, arrival: bool) -> str:
    """Returns:
        The line `queue.py list` prints above its table while a part of its
        pass raised: reason(), with UNRANKED when arrival, the order having
        fallen back to arrival (unranked()); "" while none did.
    """
    return "" if failed is None else f"{reason(failed)}{UNRANKED if arrival else ''}\n"


def marked(rows: list[dict], failed: BaseException | None, arrival: bool) -> list[dict]:
    """Returns:
        The `queue.py list --json` rows, each with FAILED, banner()'s line,
        while a part of the pass raised; rows themselves while none did.
    """
    return rows if failed is None else [{**row, FAILED: banner(failed, arrival).strip()} for row in rows]
