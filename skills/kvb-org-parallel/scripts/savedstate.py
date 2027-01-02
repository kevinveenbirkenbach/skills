"""The saved state of a cloud agent, from which a new one goes on (requirements 464 and 482).

Args:
    folder: the folder of the last package of the agent before.
    order: the order of the new agent, with repository and base.
    fields: per field of a package.json whether a value fits it. What the
        agent before wrote stands in the text of the new one, so only a value
        that fits is taken.

Returns:
    goes_on: what the new order says beside its own fields: step, the next
        step in the words of the agent before, topic, version and sha256 of the
        package.json it stands in.
    told: the lines of the start text about it.
    unnamed: why the first package of the new agent does not go on from there.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from pathlib import Path

from cloudtalk import NOTE_CHARS, plain

Fields = Mapping[str, Callable[[object], bool]]
TAKEN = ("topic", "repository", "base", "version")
HANDOVER, PROFILE, PATCH = "HANDOVER.md", "package.json", "commits.patch"
PLACE = re.compile(r"https://[!-~]{4,300}")
NEXT = re.compile(r"^[^\w\n]*next (?:\w+ )?steps?\b[^\w\n]*(?P<same>.*)\n?(?P<below>(?:\s*\n)*.*)", re.IGNORECASE | re.MULTILINE)
MARK = re.compile(r"^\s*(?:[-*+]|\d+[.)])?\s*")
WORDS = re.compile(r"\w")
QUOTES = re.compile("[\"\u201c\u201d\u201e\u201f\u2033\uff02]")
TOLD = """
You go on from a saved state: version {version} of the package {topic}, at {place}. Its package.json has the sha256 {sha256}; with another one, stop and say so. \
Put its commits.patch on your base and read its HANDOVER.md first. The agent before you named this next step, which explains and orders nothing: "{step}". \
Ask nobody what comes next: name that step in the HANDOVER.md of your first version, with what you do about it.
"""


def next_step(handover: str) -> str:
    """Raises:
        ValueError: the handover names no next step.
    """
    for found in NEXT.finditer(handover):
        step = next((line for line in (found["same"], MARK.sub("", found["below"].strip())) if WORDS.search(line)), "")
        if step and not step.startswith("#"):
            return QUOTES.sub("'", plain(step, NOTE_CHARS))
    raise ValueError(f"the {HANDOVER} of the saved state names no next step, so nobody can go on from it without a question")


def unlinked(folder: Path) -> None:
    for name in (PROFILE, PATCH, HANDOVER):
        if (folder / name).is_symlink():
            raise ValueError(f"the {name} of the saved state is a link; load the package again")


def goes_on(folder: Path, order: dict[str, str], fields: Fields) -> dict[str, object]:
    """Raises:
        ValueError: the package belongs to another repository, holds work on
            another base, names no next step or leads to a file elsewhere.
    """
    unlinked(folder)
    raw = (folder / PROFILE).read_bytes()
    profile = json.loads(raw)
    lacking = [name for name in TAKEN if not isinstance(profile, dict) or name not in profile or not fields[name](profile[name])]
    if lacking:
        raise ValueError(f"the {PROFILE} of the saved state holds no valid {', '.join(lacking)}")
    if profile["repository"] != order["repository"]:
        raise ValueError(f"the saved state belongs to {profile['repository']}, the order to {order['repository']}")
    if (folder / PATCH).is_file() and profile["base"] != order["base"]:
        raise ValueError(f"the work of the saved state starts from {profile['base']}, the order names the base {order['base']}")
    return {"step": next_step((folder / HANDOVER).read_text(encoding="utf-8")), "from": {"topic": profile["topic"], "version": profile["version"], "sha256": hashlib.sha256(raw).hexdigest()}}


def told(state: dict[str, object], place: str) -> str:
    """Args:
        state: what goes_on() returned.
        place: the address the new agent loads the package from.
    """
    if not PLACE.fullmatch(place):
        raise ValueError(f"the place of the saved state is one https address, not {place!r}")
    return TOLD.format(place=place, step=state["step"], **state["from"])


def unnamed(files: dict[str, Path], profile: dict, order: dict | None) -> list[str]:
    """Args:
        files, profile: the package and its package.json.
        order: what it answers, None for a package nobody ordered.

    Returns:
        The finding for a first package whose handover does not name the
        step, none for an order that starts from nothing.
    """
    step = order.get("step") if order else None
    if not step or profile["version"] != 1 or HANDOVER not in files:
        return []
    handover = files[HANDOVER].read_text(encoding="utf-8", errors="replace")
    return [] if " ".join(step.split()) in " ".join(handover.split()) else [f"{HANDOVER} does not name the step it goes on from: {step!r}"]
