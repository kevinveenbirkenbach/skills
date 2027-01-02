"""What every part of the scan shares: its refusals, git, the scripts beside it and words for a text."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

SHOWN = 5
SHELF = Path(__file__).resolve().with_name("shelf.py")
LAUNCH = SHELF.with_name("launch.py")
TRIVYDB = SHELF.with_name("trivydb.py")
LITERALS = SHELF.with_name("literals.py")
SCRATCH = SHELF.with_name("scratch.py")
WATCH = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "watch.py"
CLOUD = Path(__file__).resolve().with_name("cloud") / "scan.py"


class Unreadable(Exception):
    pass


class Incomplete(Exception):
    pass


class Unkept(Exception):
    pass


class Uncovered(Exception):
    pass


class Unscanned(Uncovered):
    pass


class Stopped(BaseException):
    pass


def fail(message: str) -> None:
    print(f"security: {message}", file=sys.stderr)
    sys.exit(2)


def answered(repo: Path, *args: str) -> tuple[str | None, str]:
    """Returns:
        (what git printed, or None when it failed; what it said beside it).
    """
    done = subprocess.run(["git", *args], cwd=repo, stdin=subprocess.DEVNULL, capture_output=True, check=False)
    return None if done.returncode else done.stdout.decode(errors="replace"), done.stderr.decode(errors="replace").strip()


def git(repo: Path, *args: str) -> str:
    printed, said = answered(repo, *args)
    if printed is None:
        fail(said if said else f"git {args[0]} failed in {repo} without a word; run it there yourself")
    return printed


def digest(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def in_cloud() -> bool:
    return os.environ.get("CLAUDE_CODE_REMOTE") == "true"


def imported(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def watch():
    if in_cloud():
        return imported("kvb_security_cloud", CLOUD).NO_LAPTOP
    if not WATCH.is_file():
        fail(f"{WATCH} is missing; its council paths hold the accepted findings")
    return imported("kvb_security_watch", WATCH)


def plural(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def shown(items: list[str]) -> str:
    return ", ".join(items[:SHOWN]) + (f", +{len(items) - SHOWN} more" if len(items) > SHOWN else "")
