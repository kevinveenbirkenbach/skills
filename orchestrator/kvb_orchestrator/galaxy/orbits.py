from __future__ import annotations

import itertools
import json
import os
import threading
from pathlib import Path

from ..records import read_json, write_atomic

ORBITS_FILE = "galaxy-orbits.json"
VERSION = 1
KINDS = ("suns", "planets", "moons", "stations")
RING_GROWTH = 6
Children = dict[str, list[str]]
Wanted = dict[str, Children]
lock = threading.Lock()
opened: set[Path] = set()


def ring_of(slot: int) -> int:
    """Args:
        slot: a planet's slot round its sun.

    Returns:
        Its orbit ring, counted from 1 outward: ring r holds RING_GROWTH * r
        slots, so a longer outer ring holds more planets. Ring 0 is the
        inner orbit the host stations take (406).
    """
    ring, first = 1, 0
    while slot >= first + RING_GROWTH * ring:
        first += RING_GROWTH * ring
        ring += 1
    return ring


def slots_valid(children: object) -> bool:
    if not isinstance(children, dict):
        return False
    slots = list(children.values())
    return all(isinstance(child, str) and type(slot) is int and slot >= 0 for child, slot in children.items()) and len(set(slots)) == len(slots)


def valid(data: object) -> dict | None:
    """Returns:
        data when it is an orbit store: {version, suns, planets, moons,
        stations}, each kind holding per parent id its children's distinct
        slots; None for anything else.
    """
    if not isinstance(data, dict) or data.get("version") != VERSION or set(data) != {"version", *KINDS}:
        return None
    if not all(isinstance(data[kind], dict) and all(isinstance(parent, str) and slots_valid(children) for parent, children in data[kind].items()) for kind in KINDS):
        return None
    return data


def assigned(store: dict, wanted: Wanted) -> bool:
    """Args:
        store: a valid() store, changed in place.
        wanted: per kind of KINDS, per parent id the ids of its children
            now.

    Returns:
        Whether a child got its first slot: each new child, in id order, the
        lowest slot its parent never gave, so a removed child's slot stays
        empty, a slot is never given twice and no child ever moves.
    """
    changed = False
    for kind, parents in wanted.items():
        for parent, children in parents.items():
            known = store[kind].get(parent, {})
            for child in sorted(set(children) - set(known)):
                taken = set(known.values())
                known[child] = next(slot for slot in itertools.count() if slot not in taken)
                store[kind][parent] = known
                changed = True
    return changed


def encoded(store: dict) -> bytes:
    return json.dumps(store, sort_keys=True, separators=(",", ":")).encode()


def orbits(council: Path, wanted: Wanted) -> dict | None:
    """Args:
        council: the council directory holding ORBITS_FILE.
        wanted: as assigned() takes it.

    Returns:
        The orbit store once every wanted child holds a slot, written
        atomically whenever a child got its first one. The hub founds the
        store at its first read after a start that finds no file; a file
        that is corrupt, or that goes missing after that read, is the error
        state: None, and nothing is written, so no slot is given anew until
        the operator repairs the file or the hub starts again.
    """
    path = council / ORBITS_FILE
    with lock:
        missing = not os.path.lexists(path)
        if missing and council in opened:
            return None
        store = {"version": VERSION, **{kind: {} for kind in KINDS}} if missing else valid(read_json(path))
        if store is None:
            return None
        if assigned(store, wanted) or missing:
            council.mkdir(parents=True, exist_ok=True)
            write_atomic(path, encoded(store))
        opened.add(council)
        return store
