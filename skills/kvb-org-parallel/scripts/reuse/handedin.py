"""What the packages of the cloud agents tell of their work and of their set-up (requirement 532)."""

from __future__ import annotations

import json
import re
import zipfile
import zlib
from pathlib import Path

from cloudlanes import content

PROFILE, HANDOVER = "package.json", "HANDOVER.md"
READ = (PROFILE, HANDOVER, "commits.patch", "changes.patch")
MOST_BYTES = 100 * 1024 * 1024
METHODS = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
NAME = re.compile(r"(.+?)-(\d{8}T\d{6}Z|\d{8}-\d{4,6}|\d{1,6})(?:\.zip)?")
CHANGED = re.compile(r'^diff --git "?a/.+? "?b/(.+?)"?$', re.MULTILINE)
DOCUMENT = re.compile(r"\bdocs/requirements/(\d{1,4})-")
NAMED = re.compile(r"^[ \t*_>-]*requirement:[ \t*_]*(.*)$", re.IGNORECASE | re.MULTILINE)
LISTED = re.compile(r"(?:(?:and\b|[,;&+#]|\d{1,4}(?![\w/]|[.-]\d))\s*)*")
MINUTES = re.compile(r"^[ \t*_>-]*set-up minutes:[ \t*_]*(\d{1,4}(?:\.\d+)?)(?!\w|[.,:]\d)", re.IGNORECASE | re.MULTILINE)
BY_HAND = re.compile(r"^[ \t*_>-]*installed by hand:[ \t*_]*+(?=.*\w|-)([^\s*_].*)$", re.IGNORECASE | re.MULTILINE)
PROFILED = {"topic": str, "repository": str, "version": int, "state": str}


class Unread(Exception):
    """A package nobody can read, with its reason."""


def documents_in(text: str) -> set[int]:
    return {int(number) for number in DOCUMENT.findall(text)}


def numbers_in(text: str) -> set[int]:
    """Returns:
        The numbers of the requirements a text works on: those its lines
        `Requirement:` name, as documents or as numbers at their beginning;
        without such a line those of every document of a requirement it names.
    """
    lines = NAMED.findall(text)
    listed = " ".join(LISTED.match(line)[0] for line in lines)
    return documents_in("\n".join(lines)) | {int(number) for number in re.findall(r"\d+", listed)} if lines else documents_in(text)


def zipped(place: Path) -> dict[str, str]:
    """Returns:
        The text of each file of READ. It counts what comes out, never what
        the zip claims.

    Raises:
        Unread: they hold more than MOST_BYTES, one stands there twice, or
            one is packed by a method that takes memory at will.
    """
    found, left = {}, MOST_BYTES
    with zipfile.ZipFile(place) as archive:
        entries = [entry for entry in archive.infolist() if entry.filename in READ]
        if len({entry.filename for entry in entries}) < len(entries):
            raise Unread("it holds two files of one name")
        if any(entry.compress_type not in METHODS for entry in entries):
            raise Unread("it is packed in another way than stored or deflated")
        for entry in entries:
            with archive.open(entry) as held:
                raw = held.read(left + 1)
            left -= len(raw)
            if left < 0:
                raise Unread(f"it grows over {MOST_BYTES} bytes")
            found[entry.filename] = raw.decode("utf-8", "replace")
    return found


def texts_in(place: Path) -> dict[str, str]:
    """Returns:
        The text of each file of READ the package holds; a link and an empty
        file are none.

    Raises:
        Unread: it cannot be opened, or holds no hand-over.
    """
    try:
        found = {name: content(place / name) for name in READ} if place.is_dir() else zipped(place)
    except (OSError, EOFError, zipfile.BadZipFile, zlib.error, RuntimeError, ValueError) as error:
        raise Unread(f"it cannot be opened: {error}") from error
    held = {name: text for name, text in found.items() if text}
    if HANDOVER not in held:
        raise Unread(f"it holds no {HANDOVER}")
    return held


def profile_of(topic: str, texts: dict[str, str]) -> dict:
    """Args:
        topic: the topic the name of the package begins with.

    Returns:
        {topic, repository, version, state}. A package of the older shape
        says nothing of the last three.
    """
    if PROFILE not in texts:
        return {"topic": topic, "repository": "", "version": 0, "state": "handed over"}
    try:
        told = json.loads(texts[PROFILE])
        profile = {name: told[name] for name in PROFILED}
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise Unread(f"its {PROFILE} cannot be read: {error!r}") from error
    wrong = [name for name, kind in PROFILED.items() if not isinstance(profile[name], kind)]
    if wrong:
        raise Unread(f"its {PROFILE} cannot be read: no valid {', '.join(wrong)}")
    return profile


def package_of(place: Path) -> dict:
    """Returns:
        {name, week, at, topic, repository, version, state, files, numbers,
        minutes, by_hand} of one package: files are those its patch changes,
        numbers those of its requirements, and minutes and by_hand what its
        hand-over says of the set-up, None where it says nothing.

    Raises:
        Unread: it has no name, no hand-over or no readable profile.
    """
    named = NAME.fullmatch(place.name)
    if named is None:
        raise Unread("its name is not <topic>-<time>")
    texts = texts_in(place)
    files = {file for name in READ[2:] if name in texts for file in CHANGED.findall(texts[name])}
    minutes, by_hand = MINUTES.search(texts[HANDOVER]), BY_HAND.search(texts[HANDOVER])
    return {
        **profile_of(named[1], texts), "name": place.name, "week": place.parent.name, "at": re.sub(r"\D", "", named[2]), "files": files,
        "numbers": documents_in("\n".join(files)) | numbers_in(texts[HANDOVER]),
        "minutes": float(minutes[1]) if minutes else None, "by_hand": by_hand[1].strip(" \t\r.*_`") if by_hand else None,
    }


def places_in(folder: Path) -> list[Path]:
    """Returns:
        What may be a package in each week, but no file that lies beside one.
    """
    return [place for week in sorted(folder.iterdir()) if week.is_dir() for place in sorted(week.iterdir()) if not place.name.startswith(".") and (place.is_dir() or place.suffix == ".zip")]


def packages_in(folder: Path) -> tuple[list[dict], dict[str, str]]:
    """Args:
        folder: holds one folder for each week, as the hub's timer keeps
            them: a zip or an unpacked folder <topic>-<time> per package.

    Returns:
        (the newest package of each topic, per package nobody can read the
        reason).

    Raises:
        OSError: folder is none.
    """
    newest, unread = {}, {}
    for place in places_in(folder):
        try:
            found = package_of(place)
        except Unread as error:
            unread[place.name] = str(error)
            continue
        if found["topic"] not in newest or age(found) > age(newest[found["topic"]]):
            newest[found["topic"]] = found
    return [newest[topic] for topic in sorted(newest)], unread


def age(package: dict) -> tuple[str, int]:
    """Returns:
        What puts the packages of one topic in order: the day and time of the
        name, or the version where the name holds a number alone.
    """
    return package["at"] if len(package["at"]) > 8 else "", package["version"]
