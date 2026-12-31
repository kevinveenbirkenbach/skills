"""Reads the packages of the norm (requirement 464) out of the store the agents hand them in to."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import struct
import tempfile
import time
import zipfile
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import IO, TYPE_CHECKING

import cloudpart_packages
import cloudunpack
from postbox.arrive import FILE as POSTBOX
from postbox.arrive import PACKAGES

if TYPE_CHECKING:
    from cloudparts import Turn

STORE = "cloud-store.json"
PROFILE, SEAL, QUESTIONS, PATCH = "package.json", "package.mac", "QUESTIONS.md", "commits.patch"
FINISHED = ("ready", "proposal", "abandoned")
STATES = ("working", *FINISHED)
NAME = re.compile(r"([a-z0-9][a-z0-9-]{0,60}?)-(?:[0-9]{1,6}|[0-9]{8}-[0-9]{4,6})\.zip")
ANSWER = re.compile(r"<(?:\w+:)?response[ >].*?</(?:\w+:)?response>", re.DOTALL)
HREF = re.compile(r"<(?:\w+:)?href>([^<]+)<")
CHANGED = re.compile(r"<(?:\w+:)?getlastmodified>([^<]+)<")
HEADING = re.compile(r"^## +(\S.*)$", re.MULTILINE)
CHANGE = re.compile(rb"^diff --git a/(.{1,300}?) b/", re.MULTILINE)
TEXT_BYTES = 1 << 20
PATHS = 500
MOST = 100
SECONDS = 120
NUMBER = re.compile(r"[0-9a-f]{32}")


def moment(stamp: str) -> float | None:
    """Returns:
        The epoch of a time the store shows, None for one nobody can read.
    """
    try:
        return parsedate_to_datetime(stamp).timestamp()
    except (ValueError, TypeError, OverflowError):
        return None


def listed(url: str, access: str) -> dict[str, float | None]:
    """Returns:
        When each package of the store changed last, by name, as moment()
        reads it.

    Raises:
        cloudunpack.Silent: the store gave no answer.
    """
    with tempfile.TemporaryDirectory() as folder:
        answer = Path(folder) / "listing"
        cloudunpack.fetch(url, access, ["--request", "PROPFIND", "--header", "Depth: 1"], answer)
        text = answer.read_text(encoding="utf-8", errors="replace")
    found = {}
    for row in ANSWER.findall(text):
        href, changed = HREF.search(row), CHANGED.search(row)
        name = href.group(1).rpartition("/")[2] if href else ""
        if changed and NAME.fullmatch(name):
            found[name] = moment(changed.group(1))
    return found


def arrived(turn: Turn) -> dict[str, float]:
    """Returns:
        When each package that came over the sealed postbox arrived, by name.
    """
    return {path.name: path.stat().st_mtime for path in (turn.out / PACKAGES).glob("*.zip") if NAME.fullmatch(path.name)}


def plain(package: zipfile.ZipFile) -> None:
    """Raises:
        cloudunpack.Refused: two files have one name, or one is packed in a
            way that costs memory at will. Others open more of a kept package
            than read() does.
    """
    if len(set(package.namelist())) < len(package.namelist()):
        raise cloudunpack.Refused("it holds two files of one name")
    if any(info.compress_type not in cloudunpack.METHODS for info in package.infolist()):
        raise cloudunpack.Refused("it is packed in another way than a plain zip")


def opened(package: zipfile.ZipFile, name: str) -> IO[bytes]:
    """Raises:
        cloudunpack.Refused: name is packed in a way that costs memory at will.
    """
    if package.getinfo(name).compress_type not in cloudunpack.METHODS:
        raise cloudunpack.Refused(f"{name} is packed in another way than a plain zip")
    return package.open(name)


def part(package: zipfile.ZipFile, name: str) -> bytes:
    """Returns:
        The bytes of one part, b"" without it.

    Raises:
        cloudunpack.Refused: the part is larger than a text.
    """
    if name not in package.namelist():
        return b""
    with opened(package, name) as held:
        found = held.read(TEXT_BYTES + 1)
    if len(found) > TEXT_BYTES:
        raise cloudunpack.Refused(f"{name} is larger than a text")
    return found


def paths_in(package: zipfile.ZipFile) -> list[str]:
    """Returns:
        The files the commits of the package touch, at most PATHS.
    """
    if PATCH not in package.namelist():
        return []
    found, left, size = {}, b"", 0
    with opened(package, PATCH) as held:
        while (chunk := held.read(cloudunpack.CHUNK)) and size < cloudunpack.LIMIT and len(found) < PATHS:
            size += len(chunk)
            whole, _, rest = (left + chunk).rpartition(b"\n")
            left = rest[-TEXT_BYTES:]
            found |= dict.fromkeys(CHANGE.findall(whole))
    return sorted(path.decode("utf-8", "replace") for path in found)[:PATHS]


def profile_of(raw: bytes, topic: str) -> dict:
    """Raises:
        cloudunpack.Refused: package.json is not of the norm or of another topic.
    """
    try:
        found = json.loads(raw)
    except (ValueError, RecursionError):
        raise cloudunpack.Refused(f"{PROFILE} is missing or no JSON") from None
    if not isinstance(found, dict) or found.get("topic") != topic:
        raise cloudunpack.Refused(f"{PROFILE} names another topic than the package")
    if type(found.get("version")) is not int or found.get("state") not in STATES:
        raise cloudunpack.Refused(f"{PROFILE} names no version or no state of the norm")
    return found


def numbers_of(turn: Turn, topic: str) -> list[str]:
    """Returns:
        The number of each order of the topic that lies in a round.
    """
    orders = [turn.read(file) for file in turn.council.glob(f"rows/cloud-*/{topic}.json")]
    return [order["number"] for order in orders if isinstance(order, dict) and isinstance(order.get("number"), str) and NUMBER.fullmatch(order["number"])]


def order_of(profile: bytes, seal: bytes, numbers: list[str]) -> str:
    """Args:
        numbers: numbers_of() the topic.

    Returns:
        Which order the package answers, a digest of the number its seal is
        made with: a topic can have several, each with versions of its own.

    Raises:
        cloudunpack.Refused: the seal comes from the agent of none.
    """
    for number in numbers:
        if hmac.compare_digest(hmac.new(number.encode(), profile, hashlib.sha256).hexdigest().encode(), seal.strip()):
            return hashlib.sha256(number.encode()).hexdigest()[:16]
    raise cloudunpack.Refused(f"{SEAL} does not prove that it comes from the agent of an order of this topic")


def questions_in(text: str) -> list[str]:
    """Returns:
        A digest of each of the first MOST questions: the same words are the
        same question.
    """
    return [hashlib.sha256(" ".join(title.split()).encode()).hexdigest()[:16] for title in HEADING.findall(text)[:MOST]]


def beside(file: Path, data: bytes) -> None:
    file.unlink(missing_ok=True)
    with os.fdopen(os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as held:
        held.write(data)


def read(file: Path, topic: str, numbers: list[str]) -> tuple[dict, bytes]:
    """Args:
        numbers: numbers_of() its topic.

    Returns:
        ({order, version, state, finished, questions, paths} of a package,
        the text of its questions).

    Raises:
        cloudunpack.Refused: it is no package of the norm.
    """
    if not cloudunpack.index_fits(file):
        raise cloudunpack.Refused("it is no plain zip with at most 2000 files")
    try:
        with zipfile.ZipFile(file) as package:
            plain(package)
            raw, seal, asked, paths = part(package, PROFILE), part(package, SEAL), part(package, QUESTIONS), paths_in(package)
    except (*cloudunpack.UNREADABLE, struct.error, OSError) as error:
        raise cloudunpack.Refused("the zip cannot be read") from error
    order, profile = order_of(raw, seal, numbers), profile_of(raw, topic)
    return {"order": order, "version": profile["version"], "state": profile["state"], "finished": profile["state"] in FINISHED, "questions": questions_in(asked.decode("utf-8", "replace")), "paths": paths}, asked


def fetched(turn: Turn, places: tuple[str, str] | None, name: str, file: Path) -> None:
    """Puts a package that arrived(), or else one of the store, into file."""
    if (own := turn.out / PACKAGES / name).exists():
        shutil.copyfile(own, file)
    elif places:
        cloudunpack.fetch(places[0] + name, places[1], [], file)
    else:
        raise cloudunpack.Missing


def kept(turn: Turn, places: tuple[str, str] | None, name: str, at: float) -> dict:
    """Args:
        places: cloudpart_packages.settings(), None without a store.
        at: when the store got the package.

    Returns:
        read() of the package with at, never later than now, and file, its
        place on this host: only one that counts gets there, so no other
        takes the place of one a line was called for. Its questions lie
        beside it, for whoever is called.

    Raises:
        cloudunpack.Refused: as read().
    """
    topic, week = NAME.fullmatch(name).group(1), cloudpart_packages.week_of(turn, datetime.fromtimestamp(at, UTC))
    with tempfile.TemporaryDirectory(prefix=".load-", dir=week) as folder:
        staged = Path(folder) / name
        fetched(turn, places, name, staged)
        found, asked = read(staged, topic, numbers_of(turn, topic))
        os.chmod(staged, 0o600)
        os.replace(staged, week / name)
    if asked:
        beside((week / name).with_suffix(".questions.md"), asked)
    return {"at": min(at, turn.now), "file": str(week / name), **found}


def joined(packages: dict[str, dict], topic: str, package: dict) -> None:
    """Puts package into packages unless a higher version or a later order is there."""
    before = packages.get(topic)
    ranks = [(held["version"], held["at"]) if before["order"] == package["order"] else (held["at"],) for held in (before, package)] if before else []
    if not ranks or ranks[0] < ranks[1]:
        packages[topic] = package


def taken(turn: Turn, packages: dict[str, dict], places: tuple[str, str] | None, tried: dict) -> dict:
    """Args:
        places: as kept() takes them.
        tried: {name, at, tries} of a package of the store.

    Returns:
        {at, tries, trouble}: what the store part keeps of it. tries is 0 once
        it is read or refused, and counts up while the store does not give it
        out; trouble says why it counts as none, "" for a good one.
    """
    name, at = tried["name"], tried["at"]
    try:
        joined(packages, NAME.fullmatch(name).group(1), kept(turn, places, name, at))
    except cloudunpack.Refused as error:
        return {"at": at, "tries": 0, "trouble": str(error)}
    except (cloudunpack.Silent, cloudunpack.Missing, OSError) as error:
        return {"at": at, "tries": tried["tries"] + 1, "trouble": f"the store did not give it out: {error}"}
    return {"at": at, "tries": 0, "trouble": ""}


def unread(found: dict[str, float], names: dict[str, dict]) -> list[dict]:
    """Args:
        found: listed() of each package with a time.
        names: taken() of each package.

    Returns:
        {name, at, tries} of each package to read, those with the fewest
        tries first and of them the newest: a new one, one that changed
        since, and one the store did not give out.
    """
    same = {name: name in names and names[name]["at"] == at for name, at in found.items()}
    left = [{"name": name, "at": at, "tries": names[name]["tries"] if same[name] else 0} for name, at in found.items() if not same[name] or names[name]["tries"]]
    return sorted(left, key=lambda row: (row["tries"], -row["at"]))


def hidden(names: dict, undated: dict[str, float]) -> dict[str, float]:
    """Args:
        names: taken() of each package.
        undated: when each package without a time that can be read counts.

    Returns:
        The time of the newest package the store did not give out, by topic.
    """
    times = {**{name: row["at"] for name, row in names.items() if row["tries"]}, **undated}
    return {NAME.fullmatch(name).group(1): at for name, at in sorted(times.items(), key=lambda row: row[1])}


def stored(known: bool) -> tuple[tuple[str, str] | None, dict[str, float | None], str | None]:
    """Args:
        known: whether this host has or had a store.

    Returns:
        (cloudpart_packages.settings(), listed() of the store, None), or
        (None, {}, why the store is silent).
    """
    if not cloudpart_packages.SETTINGS.exists():
        return None, {}, f"{cloudpart_packages.SETTINGS} is gone" if known else None
    try:
        places = cloudpart_packages.settings()
        return places, listed(*places), None
    except cloudunpack.Missing:
        return None, {}, "the store holds no such folder"
    except (ValueError, OSError, cloudunpack.Silent) as error:
        return None, {}, str(error)


def loaded(turn: Turn, state: dict, places: tuple[str, str] | None, seen: dict[str, float | None]) -> bool:
    """Args:
        places: as kept() takes them.
        seen: listed() of the store.
        state: {names, packages, unread}, brought up to date package by package:
            names holds taken() of each one the store shows.

    Returns:
        Whether every package of the store was tried; a run ends after
        SECONDS, and the next one goes on. unread is hidden(); a package
        without a time counts as handed in now.
    """
    begun = time.monotonic()
    shown = {**seen, **arrived(turn)}
    found = {name: at for name, at in shown.items() if at is not None}
    for tried in unread(found, state["names"]):
        if time.monotonic() - begun >= SECONDS:
            break
        state["names"][tried["name"]] = taken(turn, state["packages"], places, tried)
    state["unread"] = hidden(state["names"], dict.fromkeys(shown.keys() - found.keys(), turn.now))
    return all(row["tries"] for row in unread(found, state["names"]))


def known_until(turn: Turn) -> float:
    """Returns:
        When the packages of the sealed postbox were fetched last, now
        without a postbox.
    """
    held = turn.read(turn.out / POSTBOX)
    if not isinstance(held, dict) or not held.get("on"):
        return turn.now
    return {"fetched": 0, **held}["fetched"]


def run(turn: Turn) -> None:
    """Returns:
        Nothing; t is the time of the last run that knew every package: only
        up to then an agent without one handed in none. A host that never
        had a store knows them all, there are none. A store whose settings
        are gone is silent, and what the postbox brought still counts.
    """
    state = {"t": None, "store": False, "names": {}, "packages": {}, "unread": {}, **turn.held(), "error": ""}
    state["store"] |= cloudpart_packages.SETTINGS.exists()
    before, until, (places, seen, silent) = state["unread"], known_until(turn), stored(state["store"])
    try:
        if silent is None:
            shown = {*seen, *arrived(turn)}
            state["names"] = {name: row for name, row in state["names"].items() if name in shown}
        everything = loaded(turn, state, places, seen)
        if silent is not None:
            state["unread"], state["error"] = {**before, **state["unread"]}, silent
        elif everything and until:
            state["t"] = until
    except (ValueError, OSError) as error:
        state["error"] = str(error)
    turn.save(state)
