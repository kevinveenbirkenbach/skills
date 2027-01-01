"""Loads one package of a cloud agent and unpacks it (requirement 439). A package is foreign data:
nothing in it is run, no reason quotes it, and one that is refused leaves nothing behind.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import struct
import subprocess
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import IO

LIMIT = 100 << 20
FILES = 2000
INDEX_BYTES = FILES * 512
NAME_BYTES = 200
CHUNK = 1 << 16
SECONDS = 100
PARTS = ("HANDOVER.md", "PRIVATE.md", "changes.patch")
NOTES = "notes/"
METHODS = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
STAMP = re.compile(r"-[0-9]{8}T[0-9]{6}Z\.zip")
TOPIC = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}")
SHA = re.compile(r"[0-9a-f]{64}")
END = struct.Struct("<4s4H2LH")
END_MARK = b"PK\x05\x06"
LARGE_MARK = b"PK\x06\x07"
LARGE_BYTES = 20
FOUND, MISSING = ("200", "207"), "404"
TOO_LARGE = 63
UNREADABLE = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, ValueError, OverflowError)


class Refused(Exception):
    pass


class Missing(Exception):
    pass


class Silent(Exception):
    pass


def named(topic: str, handover: dict) -> None:
    """Raises:
        Refused: the status names no package of this topic, or one too large.
    """
    name, size, digest = handover["name"], handover["bytes"], handover["sha256"]
    if not TOPIC.fullmatch(topic) or not name.startswith(topic) or not STAMP.fullmatch(name[len(topic):]):
        raise Refused("its name is not the topic of the agent and a time")
    if not SHA.fullmatch(digest):
        raise Refused("its status names no checksum")
    if type(size) is not int or not 0 < size <= LIMIT:
        raise Refused("its status names no size up to 100 MB")


def fetch(address: str, access: str, how: list[str], file: Path) -> None:
    """Args:
        address: what curl asks for, below the https folder of the packages.
        access: the path of curl's own settings with the password; only curl
            opens it, and what curl says is never repeated. -q must be the
            first option, or curl also reads ~/.curlrc.
        how: more options of curl.
        file: where the answer goes.

    Raises:
        Missing: the folder does not hold it.
        Silent: the folder gave no answer.
        Refused: the answer is larger than LIMIT.
    """
    argv = ["curl", "-q", "-K", access, "--silent", "--proto", "=https", "--max-time", str(SECONDS), "--max-filesize", str(LIMIT), *how, "--output", str(file), "--write-out", "%{http_code}", address]
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=SECONDS + 5, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise Silent("curl did not end") from error
    if done.stdout == MISSING:
        raise Missing
    if done.returncode == TOO_LARGE:
        raise Refused("it holds more than 100 MB")
    if done.returncode or done.stdout not in FOUND:
        raise Silent(f"curl exit {done.returncode}, HTTP {done.stdout[:3] if done.stdout else 'none'}")


def load(url: str, access: str, handover: dict, file: Path) -> None:
    """Args:
        url: the https folder of the packages.
        access: as fetch() takes it.
        handover: the package as the status names it, checked by named().
        file: where the package goes.

    Raises:
        Missing, Silent: as fetch().
        Refused: the file is not the one the status names.
    """
    fetch(url + handover["name"], access, [], file)
    if file.stat().st_size != handover["bytes"]:
        raise Refused("its size is not the one in the status")
    with file.open("rb") as held:
        if hashlib.file_digest(held, "sha256").hexdigest() != handover["sha256"]:
            raise Refused("its checksum is not the one in the status")


def index_fits(file: Path) -> bool:
    """Returns:
        Whether the list of files of the zip is short, read from its last
        bytes: zipfile takes the whole list into memory before it counts.
    """
    size = file.stat().st_size
    with file.open("rb") as held:
        held.seek(max(0, size - END.size - LARGE_BYTES))
        tail = held.read()
    if len(tail) < END.size:
        return False
    mark, _, _, _, count, length, _, comment = END.unpack(tail[-END.size:])
    return mark == END_MARK and not comment and count <= FILES and length <= INDEX_BYTES and not tail.startswith(LARGE_MARK)


def opened(package: zipfile.ZipFile, name: str) -> IO[bytes]:
    """Raises:
        Refused: name is packed in a way that costs memory at will.
    """
    if package.getinfo(name).compress_type not in METHODS:
        raise Refused(f"{name} is packed in another way than a plain zip")
    return package.open(name)


def inside(info: zipfile.ZipInfo) -> bool:
    """Returns:
        Whether the path is plain, short and stays below its folder.
    """
    name = info.filename
    plain = name == info.orig_filename and name.isprintable() and "\\" not in name and len(name.encode()) <= NAME_BYTES
    return plain and not {"", ".", ".."} & set(name.rstrip("/").split("/"))


def plain_file(info: zipfile.ZipInfo) -> bool:
    """Returns:
        Whether the entry is a file, or a folder by its name, and no link.
    """
    return stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFDIR if info.filename.endswith("/") else stat.S_IFREG)


def bounded(package: zipfile.ZipFile) -> None:
    """Raises:
        Refused: a path leads outside, an entry is no plain file, or what it
            holds grows over LIMIT: zipfile reads of a file no more than the
            zip says.
    """
    held = package.infolist()
    foreign = [info.filename for info in held if not inside(info) or not plain_file(info)]
    if foreign:
        raise Refused(f"it holds {foreign[0][:NAME_BYTES]!r}, which leads outside, is a link or cannot be read")
    if sum(info.file_size for info in held) > LIMIT:
        raise Refused(f"it grows over {LIMIT >> 20} MB")


def entry_name(info: zipfile.ZipInfo) -> str:
    """Returns:
        The path of a file, "" for a folder below notes/.

    Raises:
        Refused: it is anything else than one of the four parts, or packed
            by a method whose reader takes the memory the zip asks for.
    """
    name = info.filename
    if not inside(info):
        raise Refused("it holds a path that leads outside or cannot be read")
    if not plain_file(info):
        raise Refused("it holds something else than plain files")
    if info.compress_type not in METHODS:
        raise Refused("it is packed in another way than stored or deflated")
    if name not in PARTS and not name.startswith(NOTES):
        raise Refused("it holds a file that is none of the four parts")
    return "" if name.endswith("/") else name


def distinct(names: list[str]) -> bool:
    """Returns:
        Whether no two paths are one where case does not count, and none is
        both a file and the folder of another.
    """
    folded = {name.casefold() for name in names}
    above = {str(folder).casefold() for name in names for folder in Path(name).parents}
    return len(folded) == len(names) and not folded & above


def entries(package: zipfile.ZipFile) -> list[tuple[str, zipfile.ZipInfo]]:
    """Returns:
        (path, entry) of every file, once the four parts are complete.
    """
    found = [(name, info) for info in package.infolist() if (name := entry_name(info))]
    names = [name for name, _ in found]
    if not distinct(names):
        raise Refused("it holds two files of one name")
    missing = [part for part in PARTS if part not in names]
    if missing:
        raise Refused(f"{missing[0]} is missing")
    if not any(name.startswith(NOTES) for name in names):
        raise Refused("notes/ holds no file")
    return found


def unpack(file: Path, folder: Path) -> None:
    """Unpacks file into the new folder and counts what comes out, never what the zip claims.

    Raises:
        Refused: it is no zip of the four parts, or grows over LIMIT.
    """
    if not index_fits(file):
        raise Refused("it is no plain zip with at most 2000 files")
    folder.mkdir(mode=0o700)
    left = LIMIT
    try:
        with zipfile.ZipFile(file) as package:
            for name, info in entries(package):
                path = folder / name
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with package.open(info) as packed, os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as kept:
                    while chunk := packed.read(CHUNK):
                        left -= len(chunk)
                        if left < 0:
                            raise Refused("it grows over 100 MB")
                        kept.write(chunk)
    except UNREADABLE as error:
        raise Refused("the zip cannot be read") from error
    if not (folder / PARTS[0]).read_bytes().strip():
        raise Refused(f"{PARTS[0]} is empty")


def keep(url: str, access: str, handover: dict, week: Path) -> None:
    """Args:
        url, access, handover: as load() takes them.
        week: the private folder; the package becomes a folder of its own
            name there, in one step and only when it is whole.
    """
    with tempfile.TemporaryDirectory(prefix=".load-", dir=week) as name:
        staged = Path(name)
        load(url, access, handover, staged / "package.zip")
        unpack(staged / "package.zip", staged / "parts")
        target = week / handover["name"].removesuffix(".zip")
        if target.exists():
            shutil.move(target, staged / "before")
        os.rename(staged / "parts", target)
