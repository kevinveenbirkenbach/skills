#!/usr/bin/env python3
"""What the operator set for the packages of cloud agents, on three levels (requirement 464)."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

FILE = "routing.json"
PLACE = "routing.cloud.packages"
GENERAL, REPOSITORIES, ORDERS = "general", "repositories", "orders"
LEVELS = (GENERAL, REPOSITORIES, ORDERS)
EVENTS = ("package", "question", "red", "slow", "merged", "broken")
ANSWERS, DAYS = 3, 3650
WITHOUT = {"answers": ANSWERS, "calls": list(EVENTS), "keep_days": 30}
UNSET = "without an entry"
ENTRIES = 200
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
TOPIC = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")


class Unfit(ValueError):
    """An entry that means nothing, named with its place."""


def whole(least: int, most: int) -> Callable[[object], bool]:
    return lambda value: isinstance(value, int) and not isinstance(value, bool) and least <= value <= most


def events(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(name, str) for name in value) and len(set(value)) == len(value) and set(value) <= set(EVENTS)


FIELDS = {
    "answers": (whole(0, ANSWERS), f"a whole number from 0 to {ANSWERS}"),
    "calls": (events, f"a list of {', '.join(EVENTS)}"),
    "keep_days": (whole(1, DAYS), f"a whole number of days from 1 to {DAYS}"),
}


def known(raw: object, names: tuple[str, ...], place: str) -> dict:
    """Raises:
        Unfit: raw is no object, or holds another name than names.
    """
    if not isinstance(raw, dict):
        raise Unfit(f"{place} must be an object")
    other = sorted(str(name) for name in raw if name not in names)
    if other:
        raise Unfit(f"{place}.{other[0]} is no setting: {place} knows {', '.join(names)}")
    return raw


def fields(raw: object, place: str) -> dict:
    for name, value in known(raw, tuple(FIELDS), place).items():
        fits, words = FIELDS[name]
        if not fits(value):
            raise Unfit(f"{place}.{name} must be {words}")
    return dict(raw)


def entries(raw: object, place: str, form: re.Pattern[str]) -> dict:
    if not isinstance(raw, dict) or len(raw) > ENTRIES:
        raise Unfit(f"{place} must be an object of at most {ENTRIES} entries")
    wrong = sorted(str(name) for name in raw if not form.fullmatch(str(name)))
    if wrong:
        raise Unfit(f"{place} has no place for {wrong[0][:80]!r}")
    return {name: fields(value, f"{place}.{name}") for name, value in raw.items()}


def checked(raw: object) -> dict:
    """Args:
        raw: {general, repositories, orders}, each may be missing.

    Returns:
        It with every level.

    Raises:
        Unfit: an entry is unknown or out of its range.
    """
    held = {GENERAL: {}, REPOSITORIES: {}, ORDERS: {}, **known(raw, LEVELS, PLACE)}
    return {
        GENERAL: fields(held[GENERAL], f"{PLACE}.{GENERAL}"),
        REPOSITORIES: entries(held[REPOSITORIES], f"{PLACE}.{REPOSITORIES}", REPOSITORY),
        ORDERS: entries(held[ORDERS], f"{PLACE}.{ORDERS}", TOPIC),
    }


def valued(setting: dict, repository: str, topic: str) -> dict[str, dict]:
    """Args:
        setting: checked().
        repository: owner/name of the order.
        topic: that of the order.

    Returns:
        {value, level} of each field: the most exact entry wins, but no finer
        level gives more answers without a click than a coarser one.
    """
    levels = [(UNSET, WITHOUT), (GENERAL, setting[GENERAL]), (repository, {**setting[REPOSITORIES]}.get(repository) or {}), (f"order {topic}", {**setting[ORDERS]}.get(topic) or {})]
    found = {}
    for level, held in levels:
        for name, value in held.items():
            if name != "answers" or name not in found or value <= found[name]["value"]:
                found[name] = {"value": value, "level": level}
    return found


def held(council: Path) -> dict:
    """Args:
        council: the folder the hub mirrors FILE into.

    Returns:
        checked() of its section; nothing set where there is no file, or a
        file without the section.

    Raises:
        Unfit: as checked(), and for a file that does not read.
    """
    file = council / FILE
    if not file.is_file():
        return checked({})
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
        return checked({"packages": {}, **raw["cloud"]}["packages"] if "cloud" in raw else {})
    except Unfit:
        raise
    except (ValueError, TypeError, OSError) as error:
        raise Unfit(f"{file} does not read: {error}") from error


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="package_settings.py", description="Show what is set for the package of one order, and from which level (requirement 464).")
    parser.add_argument("council", type=Path, help=f"the folder that holds {FILE}")
    parser.add_argument("--repository", required=True)
    parser.add_argument("--topic", required=True)
    args = parser.parse_args(argv)
    try:
        found = valued(held(args.council), args.repository, args.topic)
    except Unfit as error:
        print(f"package_settings: {error}; run again after you correct it on the page Rules, Routing", file=sys.stderr)
        return 1
    print(json.dumps(found, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
