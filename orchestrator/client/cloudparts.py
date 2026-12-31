"""What the host's timer does for the cloud agents after their list is written."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import time
from collections.abc import Callable, Iterable, Iterator
from functools import partial
from pathlib import Path
from typing import NamedTuple

import cloudpart_answers
import cloudpart_calls
import cloudpart_full
import cloudpart_keep
import cloudpart_merged
import cloudpart_packages
import cloudpart_rules
import cloudpart_shelf
import cloudpart_store
import cloudpart_waiting
from postbox import turn as postbox_turn

LIST = "cloud-agents.json"
LOCK = "cloud-parts.lock"
VERSION = 1
PACKAGES = "cloud-packages.json"
PARTS = {
    "cloud-rules.json": cloudpart_rules.run, PACKAGES: cloudpart_packages.run, "cloud-full.json": cloudpart_full.run,
    cloudpart_store.STORE: cloudpart_store.run, cloudpart_shelf.SHELF: cloudpart_shelf.run, cloudpart_merged.FILE: cloudpart_merged.run,
    cloudpart_answers.FILE: cloudpart_answers.run, cloudpart_keep.FILE: cloudpart_keep.run, "cloud-filled.json": cloudpart_waiting.run, "cloud-calls.json": cloudpart_calls.run,
    postbox_turn.FILE: postbox_turn.run,
}

QUICK = (cloudpart_store.STORE, cloudpart_shelf.SHELF, cloudpart_answers.FILE, "cloud-calls.json")


class Turn(NamedTuple):
    """Args:
        out: the host-only directory of every file of the timer.
        council: the council root.
        scripts: the scripts of the installed kvb-org-parallel.
        now: epoch seconds of this run.
        listed: the list of cloud agents, {} without one.
        read: reads a JSON file, None for a missing or broken one.
        held: reads the part's own file, {} for a missing or broken one.
        save: replaces the part's own file.
        write: replaces any other file of out with a text.
    """

    out: Path
    council: Path
    scripts: Path
    now: float
    listed: dict
    read: Callable[[Path], object]
    held: Callable[[], dict]
    save: Callable[[dict], None]
    write: Callable[[Path, str], None]


def held(read: Callable[[Path], object], file: Path) -> dict:
    found = read(file)
    return found if isinstance(found, dict) else {}


def saved(write: Callable[[Path, str], None], file: Path, data: dict) -> None:
    write(file, json.dumps({**data, "v": VERSION}, sort_keys=True))


def packed(read: Callable[[Path], object], write: Callable[[Path, str], None]) -> Callable[[Path, str], None]:
    """Returns:
        The write cloud_agents.sync() gets: every agent of LIST with its
        package {state, reason}, one without that key has none; any other
        file as it is.
    """

    def listing(file: Path, text: str) -> None:
        if file.name != LIST:
            write(file, text)
            return
        data, last = json.loads(text), held(read, file.with_name(PACKAGES)).get("packages", {})
        for lane in data["lanes"]:
            found = cloudpart_packages.standing(lane, last.get(lane["topic"]))
            if found["state"] != "none":
                lane["package"] = {"state": found["state"], "reason": found["reason"]}
        write(file, json.dumps(data, sort_keys=True, separators=(",", ":")))

    return listing


@contextlib.contextmanager
def alone(out: Path, how: int) -> Iterator[None]:
    """Args:
        out: the directory of the files the parts write.
        how: what flock() gets.

    Raises:
        BlockingIOError: another run holds the parts and how does not wait.
    """
    held_open = os.open(out / LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(held_open, how)
        yield
    finally:
        os.close(held_open)


def sync(paths: tuple[Path, Path, Path], now: float, read: Callable[[Path], object], write: Callable[[Path, str], None]) -> None:
    """Returns:
        Nothing; runs every part of PARTS, once no other run holds them. It
        takes what cloud_agents.sync() takes.
    """
    with alone(paths[0], fcntl.LOCK_EX):
        turned(PARTS, paths, now, read, write)


def quick(paths: tuple[Path, Path, Path], read: Callable[[Path], object], write: Callable[[Path, str], None]) -> None:
    """Returns:
        Nothing; runs the parts of QUICK, none while another run goes on.
    """
    with contextlib.suppress(BlockingIOError), alone(paths[0], fcntl.LOCK_EX | fcntl.LOCK_NB):
        turned((name for name in PARTS if name in QUICK), paths, time.time(), read, write)


def turned(names: Iterable[str], paths: tuple[Path, Path, Path], now: float, read: Callable[[Path], object], write: Callable[[Path, str], None]) -> None:
    """Args:
        names: the keys of PARTS to run, in this order.
        paths, now, read, write: as sync() takes them.

    Returns:
        Nothing. A part that fails names its error in its own file, which
        else stays as it was, and the next one runs.
    """
    out, council, script = paths
    for name in names:
        part = PARTS[name]
        own, save = partial(held, read, out / name), partial(saved, write, out / name)
        try:
            part(Turn(out, council, script.parent, now, held(read, out / LIST), read, own, save, write))
        except Exception as error:  # noqa: BLE001 # nocheck: clean.tool-pragma -- ruff's default set holds BLE001; a part that fails must not stop the others
            save({**own(), "error": f"{type(error).__name__}: {error}"})
