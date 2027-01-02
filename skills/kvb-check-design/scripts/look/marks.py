"""The five marks of a page: how they are read, kept by the sum of its pictures and weighed."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import NamedTuple

from look import council
from look.pictures import VIEWS

SKILL = Path(__file__).resolve().parents[2]
LIMITS, READER = SKILL / "limits.json", SKILL / "reader.md"
MARKS = ("order", "readability", "colour", "use", "fit")
PARTS = {"mark", "view", "place", "sentence"}
LOWEST, HIGHEST, READERS = 0, 100, 2


class Refused(Exception):
    """Args:
        message: what is wrong with an answer of the reader.
    """


class Fault(NamedTuple):
    old: bool
    rule: str
    message: str


def limits() -> dict:
    return json.loads(LIMITS.read_text(encoding="utf-8"))


def kept_as(digest: str) -> str:
    """Returns:
        The name the marks of these pictures are kept by: other questions in
        READER start anew, as a mark answers only the ones it was asked.
    """
    return f"{digest}-{hashlib.sha256(READER.read_bytes()).hexdigest()}"


def readings(digest: str) -> list[dict]:
    """Returns:
        What every reader of these pictures answered, the first one first.
    """
    kept = council.kept(kept_as(digest))
    return [] if kept is None else kept


def flaw(entry: object) -> str | None:
    """Returns:
        What is wrong with one mark of an answer, None when nothing is.
    """
    if not isinstance(entry, dict) or set(entry) != PARTS:
        return f"needs exactly {', '.join(sorted(PARTS))}"
    if type(entry["mark"]) is not int or not LOWEST <= entry["mark"] <= HIGHEST:
        return f"must have a whole number from {LOWEST} to {HIGHEST} as its mark"
    if entry["view"] not in VIEWS:
        return f"must have as its view one of {', '.join(VIEWS)}"
    place = str(entry["place"]).strip()
    if not place or place.casefold() not in str(entry["sentence"]).casefold():
        return "must name its place on the picture in its sentence"
    return None


def checked(answer: object) -> dict:
    """Args:
        answer: per name of MARKS its PARTS.

    Returns:
        The answer, when each mark is a whole number from LOWEST to HIGHEST
        and its sentence names the place on one of the pictures.
    """
    if not isinstance(answer, dict) or set(answer) != set(MARKS):
        raise Refused(f"an answer needs exactly the marks {', '.join(MARKS)}")
    for name, entry in answer.items():
        wrong = flaw(entry)
        if wrong:
            raise Refused(f"{name} {wrong}")
    return answer


def weighed(read: list[dict]) -> dict:
    """Args:
        read: the readings() of one page, at least one.

    Returns:
        Per name of MARKS the entry with the lowest mark any reader gave, and
        as "total" their weighted mean.
    """
    worst = {name: min((answer[name] for answer in read), key=lambda entry: entry["mark"]) for name in MARKS}
    weights = limits()["weights"]
    return {**worst, "total": sum(worst[name]["mark"] * weights[name] for name in MARKS) / sum(weights.values())}


def wanting(read: list[dict]) -> bool:
    """Returns:
        Whether another reader has to look: nobody did, or only one and the
        total is near the limit.
    """
    bounds = limits()
    return not read or (len(read) < READERS and abs(weighed(read)["total"] - bounds["total"]) <= bounds["near"])


def keep(digest: str, answer: dict) -> None:
    """Raises:
        Refused: these pictures have all the marks they need.
    """
    with council.alone(kept_as(digest)):
        read = readings(digest)
        if not wanting(read):
            raise Refused("these pictures have their marks; the same picture is judged once")
        if answer in read:
            raise Refused("this is what the first reader answered; let another one look")
        council.keep(kept_as(digest), [*read, answer])


def number(total: float) -> str:
    return f"{round(total, 2):g}"


def told(entry: dict) -> str:
    return f"{entry['mark']} of {HIGHEST}, {entry['view']}: {entry['sentence']}"


def faults(after: dict, before: dict | None) -> list[Fault]:
    """Args:
        after: weighed() marks of the page as the change leaves it.
        before: the ones it had, None for a new page.

    Returns:
        Every limit the page breaks. One it broke before too is old, unless
        the page got worse by more than the allowed loss.
    """
    bounds = limits()

    def old(name: str, limit: int) -> bool:
        if before is None:
            return False
        was, now = (marks["total"] if name == "total" else marks[name]["mark"] for marks in (before, after))
        return was < limit and was - now <= bounds["loss"]

    low = min((after[name] for name in MARKS), key=lambda entry: entry["mark"])
    found = []
    if after["total"] < bounds["total"]:
        found.append(Fault(old("total", bounds["total"]), "design.total", f"total {number(after['total'])}, at least {bounds['total']} needed; worst: {told(low)}"))
    found += [Fault(old(name, bounds["mark"]), f"design.{name}", f"{name} {told(after[name])}") for name in MARKS if after[name]["mark"] < bounds["mark"]]
    if before is not None and before["total"] - after["total"] > bounds["loss"]:
        found.append(Fault(False, "design.loss", f"total {number(before['total'])} before and {number(after['total'])} now, at most {bounds['loss']} may be lost; worst: {told(low)}"))
    return found


def moved(was: dict, now: dict) -> list[str]:
    """Returns:
        The limits that differ; a raised one lets a new fault pass as an old one.
    """
    return [name for name in {**was, **now} if was.get(name) != now.get(name)]
