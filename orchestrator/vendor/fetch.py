"""Fetch every pinned vendor file kept out of git that is missing, and verify it.

A vendor/<name>/PIN.json with file, sha256, path and integrity names a file
kept out of git and the npm tarball (source, path inside it, sha512
integrity) it comes from; other PIN.json files pin committed files and are
left to their own tests. A file present with the pinned sha256 is left alone; a missing one is
downloaded over https from registry.npmjs.org, checked against the tarball's
integrity and its own sha256, and written atomically.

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
import tempfile
import urllib.request
from pathlib import Path

VENDOR = Path(__file__).resolve().parent
REGISTRY = "https://registry.npmjs.org/"
TARBALL_LIMIT = 64 << 20
TIMEOUT_S = 60


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


def member(data: bytes, path: str) -> bytes:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        entry = archive.getmember(path)
        if not entry.isfile():
            raise ValueError(f"{path} is no regular file in the tarball")
        return archive.extractfile(entry).read()


def ensure(folder: Path, check: bool) -> str | None:
    """Args:
        folder: a vendor folder holding PIN.json.
        check: verify only, never download.

    Returns:
        None when the pinned file is in place, else why not.
    """
    pin = json.loads((folder / "PIN.json").read_text(encoding="utf-8"))
    if not {"file", "sha256", "path", "integrity"} <= pin.keys():
        return None
    target = folder / pin["file"]
    if target.is_file() and sha256(target.read_bytes()) == pin["sha256"]:
        return None
    if check:
        return f"{target} is missing or differs from its pinned sha256"
    try:
        data = member(tarball(pin), pin["path"])
    except (OSError, ValueError, KeyError, tarfile.TarError) as error:
        return f"{target}: {error}"
    if sha256(data) != pin["sha256"]:
        return f"{target}: the extracted file differs from its pinned sha256"
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as scratch:
        scratch.write(data)
    Path(scratch.name).replace(target)
    print(f"fetched {target} ({len(data)} bytes, sha256 ok)")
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
