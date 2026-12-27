from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import os
import subprocess
import sys
from pathlib import Path

STAMP = Path("build") / "unit.stamp"
TOOLS = ("pytest", "pytest-xdist")


def version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "absent"


def fingerprint(root: Path) -> str:
    """Args:
        root: the work tree; every tracked and every untracked, not ignored file is an input.

    Returns:
        The sha256 over the interpreter, the test tools and each file's path and content.
    """
    listed = subprocess.run(["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=root, check=True, capture_output=True).stdout
    digest = hashlib.sha256()
    digest.update(f"{sys.version}\0{' '.join(f'{name}={version(name)}' for name in TOOLS)}\0".encode())
    for name in sorted(set(listed.split(b"\0")) - {b""}):
        path = root / os.fsdecode(name)
        content = os.readlink(path).encode() if path.is_symlink() else path.read_bytes() if path.is_file() else b"\0deleted"
        digest.update(name + b"\0" + hashlib.sha256(content).hexdigest().encode() + b"\0")
    return digest.hexdigest()


def matches(root: Path, seen: str) -> bool:
    """Args:
        root: the work tree holding build/unit.stamp.
        seen: the fingerprint of the tree about to be tested.

    Returns:
        True when the last green run recorded this fingerprint; always False under CI.
    """
    stamp = root / STAMP
    return not os.environ.get("CI") and stamp.is_file() and stamp.read_text(encoding="utf-8").strip() == seen


def record(root: Path, seen: str) -> None:
    stamp = root / STAMP
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(seen + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Skip make unit on a tree the last green run already saw.")
    parser.add_argument("action", choices=("fingerprint", "matches", "record"))
    parser.add_argument("seen", nargs="?", default="")
    args = parser.parse_args(argv)
    root = Path.cwd()
    if args.action == "fingerprint":
        print(fingerprint(root))
        return 0
    if not args.seen:
        parser.error(f"{args.action} needs the fingerprint")
    if args.action == "matches":
        return 0 if matches(root, args.seen) else 1
    record(root, args.seen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
