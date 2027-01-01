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
from collections import Counter
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import TYPE_CHECKING

import cloudpart_packages
import cloudshelf
import cloudunpack
from postbox.arrive import FILE as POSTBOX
from postbox.arrive import PACKAGES

if TYPE_CHECKING:
    from cloudparts import Turn

STORE = "cloud-store.json"
PROFILE, SEAL, QUESTIONS, PATCH, PRIVATE = "package.json", "package.mac", "QUESTIONS.md", "commits.patch", "PRIVATE.md"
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
VERSIONS = 200
SECONDS = 120
NUMBER = re.compile(r"[0-9a-f]{32}")


class Old(cloudunpack.Refused):
    """A package handed in before the norm."""


class Unfit(cloudunpack.Refused):
    """A package its own agent sealed, which does not fit its order; the words quote nothing out of it."""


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


def part(package: zipfile.ZipFile, name: str) -> bytes:
    """Returns:
        The bytes of one part, b"" without it.

    Raises:
        cloudunpack.Refused: the part is larger than a text.
    """
    if name not in package.namelist():
        return b""
    with cloudunpack.opened(package, name) as held:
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
    with cloudunpack.opened(package, PATCH) as held:
        while (chunk := held.read(cloudunpack.CHUNK)) and size < cloudunpack.LIMIT and len(found) < PATHS:
            size += len(chunk)
            whole, _, rest = (left + chunk).rpartition(b"\n")
            left = rest[-TEXT_BYTES:]
            found |= dict.fromkeys(CHANGE.findall(whole))
    return sorted(path.decode("utf-8", "replace") for path in found)[:PATHS]


def profile_of(raw: bytes, topic: str) -> dict:
    """Raises:
        Unfit: package.json is not of the norm or of another topic.
    """
    try:
        found = json.loads(raw)
    except (ValueError, RecursionError):
        raise Unfit(f"{PROFILE} is no JSON") from None
    if not isinstance(found, dict) or found.get("topic") != topic:
        raise Unfit(f"{PROFILE} names another topic than the package")
    if type(found.get("version")) is not int or found.get("state") not in STATES:
        raise Unfit(f"{PROFILE} names no version or no state of the norm")
    return found


def named(package: zipfile.ZipFile, profile: dict) -> None:
    """Raises:
        cloudunpack.Refused: the files that lie there are not exactly the
            ones package.json names with their checksums, so nobody knows
            that the agent of the seal laid them there. The seal and the fingerprint cover
            package.json alone, so without this a second package could carry
            other files under the seal, the lifted hold and the state of the
            first.
    """
    there = {}
    for name in {*package.namelist()} - {PROFILE, SEAL}:
        if not name.endswith("/") or package.getinfo(name).file_size:
            with cloudunpack.opened(package, name) as held:
                there[name] = hashlib.file_digest(held, "sha256").hexdigest()
    if profile.get("files") != there:
        raise cloudunpack.Refused(f"{PROFILE} does not name exactly the files that lie there, each with its checksum")


def sized(package: zipfile.ZipFile, asked: bytes) -> None:
    """Raises:
        Unfit: a part is larger than a card shows or an answer is compared with.
            Both say the same words, as they can go out in public and may not
            tell which part it is.
    """
    if len(asked) > cloudshelf.SHOWN or PRIVATE in package.namelist() and package.getinfo(PRIVATE).file_size > cloudshelf.READ:
        raise Unfit(f"{QUESTIONS} may hold {cloudshelf.SHOWN >> 10} KB and {PRIVATE} {cloudshelf.READ >> 20} MB, and one of them is larger")


def orders_of(turn: Turn, topic: str) -> list[dict]:
    """Returns:
        Each order of the topic that lies in a round and has a number.
    """
    orders = [turn.read(file) for file in turn.council.glob(f"rows/cloud-*/{topic}.json")]
    return [order for order in orders if isinstance(order, dict) and isinstance(order.get("number"), str) and NUMBER.fullmatch(order["number"])]


def digest_of(order: dict) -> str:
    """Returns:
        What names an order without its number: a topic can have several, each
        with versions of its own.
    """
    return hashlib.sha256(order["number"].encode()).hexdigest()[:16]


def order_of(profile: bytes, seal: bytes, orders: list[dict]) -> dict:
    """Args:
        orders: orders_of() the topic.

    Returns:
        The order the package answers: the one its seal is made with.

    Raises:
        cloudunpack.Refused: the seal comes from the agent of none.
    """
    for order in orders:
        if hmac.compare_digest(hmac.new(order["number"].encode(), profile, hashlib.sha256).hexdigest().encode(), seal.strip()):
            return order
    raise cloudunpack.Refused(f"{SEAL} does not prove that it comes from the agent of an order of this topic")


def line_of(value: object) -> str:
    return " ".join(value.split())[:200] if isinstance(value, str) else ""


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


def read(file: Path, topic: str, orders: list[dict], skills: Path) -> tuple[dict, bytes]:
    """Args:
        orders: orders_of() its topic.
        skills: the folder the skills are installed in.

    Returns:
        ({fingerprint, order, version, state, finished, questions, paths, held, owner,
        repository, branch and cloudshelf.report()} of a package, the text of
        its questions). held names the places that look like a secret; a
        package with one is shown to nobody.

    Raises:
        Old: it is of the shape before the norm.
        cloudunpack.Refused: it is no package of the norm or not the one of
            its order.
    """
    if not cloudunpack.index_fits(file):
        raise cloudunpack.Refused("it is no plain zip with at most 2000 files")
    try:
        with zipfile.ZipFile(file) as package:
            if PROFILE not in package.namelist():
                raise Old(f"it is of the shape before the norm: {PROFILE} is missing")
            cloudunpack.bounded(package)
            plain(package)
            raw, seal, asked, paths = part(package, PROFILE), part(package, SEAL), part(package, QUESTIONS), paths_in(package)
            order, profile = order_of(raw, seal, orders), profile_of(raw, topic)
            if wrong := cloudshelf.differs(profile, order):
                raise Unfit(f"{PROFILE} names another {' and '.join(wrong)} than its order")
            named(package, profile)
            sized(package, asked)
            held = cloudshelf.leaking(package, skills)
    except (*cloudunpack.UNREADABLE, struct.error, OSError) as error:
        raise cloudunpack.Refused("the zip cannot be read") from error
    known = {"fingerprint": hashlib.sha256(raw).hexdigest(), "order": digest_of(order), "version": profile["version"], "state": profile["state"], "finished": profile["state"] in FINISHED, "held": held}
    names = {name: line_of(profile.get(name)) for name in ("owner", "repository", "branch")}
    return {**known, **names, **cloudshelf.report(profile), "questions": questions_in(asked.decode("utf-8", "replace")), "paths": paths}, asked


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
        beside it, for whoever is called, unless it is held.

    Raises:
        cloudunpack.Refused: as read().
    """
    topic, week = NAME.fullmatch(name).group(1), cloudpart_packages.week_of(turn, datetime.fromtimestamp(at, UTC))
    with tempfile.TemporaryDirectory(prefix=".load-", dir=week) as folder:
        staged = Path(folder) / name
        fetched(turn, places, name, staged)
        found, asked = read(staged, topic, orders_of(turn, topic), turn.scripts.parents[1])
        os.chmod(staged, 0o600)
        os.replace(staged, week / name)
    if asked and not found["held"]:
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
        {at, tries, trouble, old, proven}: what the store part keeps of it. tries is
        0 once it is read or refused, and counts up while the store does not
        give it out; trouble says why it counts as none, "" for a good one;
        old is whether it is of the shape before the norm, proven whether its
        own agent sealed one that is refused.
    """
    name, at = tried["name"], tried["at"]
    try:
        joined(packages, NAME.fullmatch(name).group(1), kept(turn, places, name, at))
    except cloudunpack.Refused as error:
        return {"at": at, "tries": 0, "trouble": str(error), "old": isinstance(error, Old), "proven": isinstance(error, Unfit)}
    except (cloudunpack.Silent, cloudunpack.Missing, OSError) as error:
        return {"at": at, "tries": tried["tries"] + 1, "trouble": f"the store did not give it out: {error}", "old": False}
    return {"at": at, "tries": 0, "trouble": "", "old": False}


def beyond(found: dict[str, float]) -> list[str]:
    """Args:
        found: as unread() takes it.

    Returns:
        The packages with VERSIONS newer ones of their topic: none of them is
        loaded, so nobody fills this host by handing in without end.
    """
    counts: Counter[str] = Counter()
    older = []
    for name in sorted(found, key=lambda one: (-found[one], one)):
        topic = NAME.fullmatch(name).group(1)
        counts[topic] += 1
        if counts[topic] > VERSIONS:
            older.append(name)
    return older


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
    for name in beyond(found):
        state["names"][name] = {"at": found.pop(name), "tries": 0, "trouble": f"the store holds {VERSIONS} newer versions of its topic", "old": False}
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


def of_today(state: dict) -> dict:
    """Returns:
        state without each package kept before requirement 464 gave it a
        fingerprint, so that this run reads it again.
    """
    before = {topic for topic, package in state["packages"].items() if "fingerprint" not in package}
    return {
        **state, "packages": {topic: package for topic, package in state["packages"].items() if topic not in before},
        "names": {name: row for name, row in state["names"].items() if NAME.fullmatch(name).group(1) not in before},
    }


def run(turn: Turn) -> None:
    """Returns:
        Nothing; t is the time of the last run that knew every package: only
        up to then an agent without one handed in none. A host that never
        had a store knows them all, there are none. A store whose settings
        are gone is silent, and what the postbox brought still counts.
    """
    state = of_today({"t": None, "store": False, "names": {}, "packages": {}, "unread": {}, **turn.held(), "error": ""})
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
