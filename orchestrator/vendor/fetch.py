"""Fetch every pinned vendor file kept out of git that is missing, and verify it.

A vendor/<name>/PIN.json names files kept out of git and the npm tarball
(source, sha512 integrity) they come from, in one of two shapes:

- one file: file, sha256 and path, the file's path inside the tarball;
- several files: source, integrity and files, per target path below the
  folder {path, sha256, rewrite, upstream?}: its path inside the tarball,
  the sha256 of the served file, the [upstream, served] text pairs that
  turn the tarball's file into the served one, and the sha256 of the
  tarball's file.

Other PIN.json files pin committed files and are left to their own tests.
A file present with its pinned sha256 is left alone. For missing ones the
tarball is downloaded once over https from registry.npmjs.org and checked
against its integrity; each file is extracted, rewritten (refused when an
upstream text is absent), checked against its sha256 and only when every
file of the pin passes, written atomically with its parent folders.

Args:
    --check: verify only; exit 1 when a file is missing or differs, never
        download (the image build runs this, offline).

Returns:
    exit 0 when every pinned file is present with its sha256, else 1 with
    the reason on stderr.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import sys
import tarfile
import urllib.request
from pathlib import Path
from tempfile import NamedTemporaryFile

VENDOR = Path(__file__).resolve().parent
REGISTRY = "https://registry.npmjs.org/"
TARBALL_LIMIT = 64 << 20
TIMEOUT_S = 60
ONE_FILE = {"file", "sha256", "path", "integrity"}
SEVERAL_FILES = {"source", "integrity", "files"}
REFUSED = (OSError, ValueError, KeyError, tarfile.TarError)
FILE_MODE = 0o644


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def current(target: Path, digest: str) -> bool:
    return target.is_file() and sha256(target.read_bytes()) == digest


def tarball(pin: dict) -> bytes:
    source = pin.get("source", "")
    if not source.startswith(REGISTRY) or not source.endswith(".tgz"):
        raise ValueError(f"source {source!r} is no registry.npmjs.org tarball")
    with urllib.request.urlopen(source, timeout=TIMEOUT_S) as answer:
        data = answer.read(TARBALL_LIMIT + 1)
    if len(data) > TARBALL_LIMIT:
        raise ValueError(f"{source} passes {TARBALL_LIMIT} bytes")
    algorithm, _, digest = pin.get("integrity", "").partition("-")
    if algorithm != "sha512" or base64.b64encode(hashlib.sha512(data).digest()).decode() != digest:
        raise ValueError(f"{source} does not match its pinned sha512 integrity")
    return data


def members(data: bytes, paths: set[str]) -> dict[str, bytes]:
    """Args:
        data: a gzipped tarball.
        paths: paths of regular files inside it.

    Returns:
        Per path the file's bytes, read in one pass over the tarball.
    """
    found = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for path in sorted(paths):
            entry = archive.getmember(path)
            if not entry.isfile():
                raise ValueError(f"{path} is no regular file in the tarball")
            found[path] = archive.extractfile(entry).read()
    return found


def write(target: Path, data: bytes) -> None:
    """Args:
        target: where the file goes; its parent folders are created.
        data: its bytes, written atomically with FILE_MODE, readable by
            the image's unprivileged user.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as scratch:
        scratch.write(data)
    Path(scratch.name).chmod(FILE_MODE)
    Path(scratch.name).replace(target)
    print(f"fetched {target} ({len(data)} bytes, sha256 ok)")


def rewritten(name: str, data: bytes, entry: dict) -> bytes:
    """Args:
        name: the target path of the file below its vendor folder.
        data: the file as the tarball holds it.
        entry: its pin entry {path, sha256, rewrite, upstream?}.

    Returns:
        The served file: data with every rewrite pair applied. ValueError
        when data differs from the pinned upstream sha256 or a pair's
        upstream text is absent.
    """
    if "upstream" in entry and sha256(data) != entry["upstream"]:
        raise ValueError(f"{name}: the tarball's file differs from its pinned upstream sha256")
    if not entry["rewrite"]:
        return data
    text = data.decode("utf-8")
    for upstream, served in entry["rewrite"]:
        if upstream not in text:
            raise ValueError(f"{name}: the rewrite anchor {upstream!r} is absent")
        text = text.replace(upstream, served)
    return text.encode("utf-8")


def one_file(folder: Path, pin: dict, check: bool) -> str | None:
    """Args:
        folder: a vendor folder whose PIN.json pins one file.
        pin: that PIN.json.
        check: verify only, never download.

    Returns:
        None when the pinned file is in place, else why not.
    """
    target = folder / pin["file"]
    if current(target, pin["sha256"]):
        return None
    if check:
        return f"{target} is missing or differs from its pinned sha256"
    try:
        data = members(tarball(pin), {pin["path"]})[pin["path"]]
    except REFUSED as error:
        return f"{target}: {error}"
    if sha256(data) != pin["sha256"]:
        return f"{target}: the extracted file differs from its pinned sha256"
    write(target, data)
    return None


def outside(pin: dict) -> list[str]:
    return sorted(name for name in pin["files"] if Path(name).is_absolute() or ".." in Path(name).parts)


def stale_files(folder: Path, pin: dict) -> dict[str, dict]:
    return {name: entry for name, entry in pin["files"].items() if not current(folder / name, entry["sha256"])}


def prepared(pin: dict, stale: dict[str, dict]) -> dict[str, bytes]:
    """Args:
        pin: a PIN.json that pins several files.
        stale: the entries of its files that are missing or differ.

    Returns:
        Per target the served file from one download of the tarball.
        ValueError when the tarball, an upstream file, a rewrite or a
        served sha256 does not match the pin.
    """
    found = members(tarball(pin), {entry["path"] for entry in stale.values()})
    ready = {name: rewritten(name, found[entry["path"]], entry) for name, entry in stale.items()}
    differing = sorted(name for name, data in ready.items() if sha256(data) != stale[name]["sha256"])
    if differing:
        raise ValueError(f"{', '.join(differing)} differ from their pinned sha256 after the rewrite")
    return ready


def several_files(folder: Path, pin: dict, check: bool) -> str | None:
    """Args:
        folder: a vendor folder whose PIN.json pins several files.
        pin: that PIN.json.
        check: verify only, never download.

    Returns:
        None when every pinned file is in place, else why not; nothing is
        written unless every missing file passes.
    """
    leaving = outside(pin)
    if leaving:
        return f"{folder}: {', '.join(leaving)} leave the vendor folder"
    stale = stale_files(folder, pin)
    if not stale:
        return None
    if check:
        return "; ".join(f"{folder / name} is missing or differs from its pinned sha256" for name in stale)
    try:
        ready = prepared(pin, stale)
    except REFUSED as error:
        return f"{folder}: {error}"
    for name, data in ready.items():
        write(folder / name, data)
    return None


def ensure(folder: Path, check: bool) -> str | None:
    """Args:
        folder: a vendor folder holding PIN.json.
        check: verify only, never download.

    Returns:
        None when its pinned files are in place or it pins committed files,
        else why not.
    """
    pin = json.loads((folder / "PIN.json").read_text(encoding="utf-8"))
    if ONE_FILE <= pin.keys():
        return one_file(folder, pin, check)
    if SEVERAL_FILES <= pin.keys():
        return several_files(folder, pin, check)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch and verify the pinned vendor files.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    problems = [problem for pin in sorted(VENDOR.glob("*/PIN.json")) if (problem := ensure(pin.parent, args.check))]
    for problem in problems:
        print(f"vendor: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
