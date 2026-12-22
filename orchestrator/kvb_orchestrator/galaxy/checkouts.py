from __future__ import annotations

import math
import threading
import time

from .. import timing
from ..errors import Missing, ToolError
from ..fields import decode, expect
from . import facts, world

WANTED_ROUTE = "/api/galaxy/wanted"
FACTS_ROUTE = "/api/galaxy/facts"
FACTS_LIMIT = 4 << 20
WANT_SECONDS = 60
FRESH_SECONDS = 30
SWEEP_SECONDS = 600
NONE = type(None)
DOC = {"file": str, "number": (int, NONE), "title": str, "open": int, "total": int, "storeys": [{"title": str, "boxes": [bool]}], "roof": [bool]}
DISTRICT = {"name": str, "root": bool, "files": int, "buildings": [{"name": str, "own": bool, "files": int, "storeys": int}], "block": ({"buildings": int, "files": int}, NONE)}
MOON = {"ahead": int, "behind": int, "houses": [{"commit": str, "ts": int}], "requirements": [DOC]}
FACTS = {
    "size": int, "commits": [int], "readme": {"path": (str, NONE), "text": str, "length": int, "truncated": bool},
    "requirements": [DOC], "folders": [DISTRICT], "tags": [{"name": str, "ts": int}], "moons": {str: MOON},
}
SHAPE = "a planet's facts are null or exactly size, commits, readme, requirements, folders, tags and moons as client/planets.py posts them"


class Checkouts:
    """Args:
        The newest facts the host client (client/planets.py) posted per
        planet and the planets whose surface the page read, in memory only:
        a restart forgets them and the next run of the client posts them
        again.
    """

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.read: dict[str, float] = {}
        self.posted: dict[str, tuple[float, dict | None]] = {}

    def want(self, planet: str, now: float) -> None:
        with self.lock:
            self.read[planet] = now

    def ages(self, planets: list[str], now: float) -> tuple[set[str], dict[str, float]]:
        """Returns:
            (read, ages): the planets whose surface the page read in the last
            WANT_SECONDS, and per planet of planets the age of its newest
            facts, math.inf without a post.
        """
        with self.lock:
            self.read = {planet: at for planet, at in self.read.items() if now - at < WANT_SECONDS}
            return set(self.read), {planet: now - self.posted[planet][0] if planet in self.posted else math.inf for planet in planets}

    def due(self, planets: list[str], now: float) -> list[str]:
        """Returns:
            The planets the host client reads next: those whose surface the
            page read in the last WANT_SECONDS and whose facts are
            FRESH_SECONDS old, then, the sweep, those whose facts are
            SWEEP_SECONDS old or missing.
        """
        read, ages = self.ages(planets, now)
        wanted = [planet for planet in planets if planet in read and ages[planet] >= FRESH_SECONDS]
        return wanted + [planet for planet in planets if planet not in read and ages[planet] >= SWEEP_SECONDS]

    def record(self, planet: str, found: dict | None, now: float) -> None:
        with self.lock:
            self.posted[planet] = (now, found)

    def shown(self) -> dict[str, dict]:
        """Returns:
            The newest facts per planet; a planet without a post or whose
            last post found no checkout is left out.
        """
        with self.lock:
            return {planet: found for planet, (_, found) in self.posted.items() if found is not None}


def fits(value: object, shape: object) -> bool:
    """Args:
        value: a decoded JSON value.
        shape: a type, a tuple of shapes any of which fits, a list of one
            item shape, a dict {str: item shape} of any keys or a dict of
            exactly its keys and their shapes.

    Returns:
        Whether value has the shape; a bool is no int.
    """
    if isinstance(shape, tuple):
        return any(fits(value, one) for one in shape)
    if isinstance(shape, list):
        return isinstance(value, list) and all(fits(item, shape[0]) for item in value)
    if isinstance(shape, dict):
        return isinstance(value, dict) and fits_object(value, shape)
    return isinstance(value, shape) and (shape is bool or not isinstance(value, bool))


def fits_object(value: dict, shape: dict) -> bool:
    if set(shape) == {str}:
        return all(isinstance(key, str) and fits(item, shape[str]) for key, item in value.items())
    return set(value) == set(shape) and all(fits(value[key], one) for key, one in shape.items())


def wanted(hub: object) -> dict:
    """Returns:
        {planets, since}: Checkouts.due() of the tree's planets, and the
        earliest commit time the activity window (facts.WINDOW) counts.
    """
    now = time.time()
    return {"planets": hub.galaxy_checkouts.due(list(world.repos_of(hub.tree.get())), now), "since": int(now - facts.WINDOW)}


def record(hub: object, body: bytes) -> dict:
    """Args:
        body: {planet, facts}: a planet of the tree and the facts of its
            checkout in the FACTS shape, null for one the client found no
            readable checkout of.

    Returns:
        {recorded}: the planet, whose facts replace its earlier ones.

    Raises:
        ToolError for another shape, Missing for a planet the tree does not
        hold.
    """
    payload = decode(body)
    expect(payload, ("planet", "facts"))
    planet, found = payload["planet"], payload["facts"]
    if not isinstance(planet, str) or (found is not None and not fits(found, FACTS)):
        raise ToolError(SHAPE)
    with timing.phase("repos"):
        known = world.repos_of(hub.tree.get())
    if planet not in known:
        raise Missing(planet)
    with timing.phase("record"):
        hub.galaxy_checkouts.record(planet, found, time.time())
    return {"recorded": planet}
