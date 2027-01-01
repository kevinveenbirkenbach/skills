"""The findings the operator accepted, and what an accept changes in the version of the security lens."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from collections.abc import Container
from pathlib import Path
from types import ModuleType

SKILLS = Path(__file__).resolve().parents[2]
WATCH = SKILLS / "kvb-org-organize" / "scripts" / "watch.py"
ACCEPTS = SKILLS / "kvb-check-security" / "scripts" / "accepts.py"
LENS = "security"


def loaded(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def concerns(line: str, paths: Container[str]) -> bool:
    """Args:
        line: a row of a list of accepted findings.
        paths: the changed paths.

    Returns:
        Whether the row can change what the security lens reports on paths:
        it accepts a finding on one of them, or it names no path, as a row
        the scan cannot read stops every scan.
    """
    try:
        row = json.loads(line)
    except ValueError:
        return bool(line.strip())
    path = row.get("path") if isinstance(row, dict) else None
    return not isinstance(path, str) or path in paths


def digest(paths: Container[str]) -> str:
    """Returns:
        A digest of the rows of both lists that concern paths, sorted and
        once each, so neither an accept on another path nor the kept copy
        catching up changes it; "absent" without an installed watch.py.
    """
    if not WATCH.is_file():
        return "absent"
    council = loaded("kvb_review_watch", WATCH)
    lists = [path.read_text(encoding="utf-8", errors="replace") for path in (council.ACCEPTED, council.KEPT_ACCEPTED) if path.is_file()]
    rows = {line for text in lists for line in text.splitlines() if concerns(line, paths)}
    return hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()[:16]


def covered(repo: Path, scanned: list[dict]) -> list[dict]:
    """Returns:
        The findings among scanned an accept row of this repository covers as
        the lists say now.
    """
    council, accepts = loaded("kvb_review_watch", WATCH), loaded("kvb_review_accepts", ACCEPTS)
    own = accepts.names(repo.resolve())
    reviewed = set(accepts.rows((council.ACCEPTED, council.KEPT_ACCEPTED), lambda row: accepts.counts(row, own)))
    shared, moved = accepts.shares(scanned), {entry["path"]: entry["before"] for entry in scanned if entry.get("before")}
    return [entry for entry in scanned if accepts.covered(entry, reviewed, shared, moved)]


def parted(repo: Path, findings: list[dict]) -> tuple[list[dict], list[dict]]:
    """Args:
        findings: the raw findings of every lens.

    Returns:
        The findings that count, and those of LENS an accept row of this
        repository covers as the lists say now; no row without an installed
        watch.py. ValueError for a row nobody can read.
    """
    scanned = [entry for entry in findings if entry["lens"] == LENS and entry.get("sha1")]
    passed = covered(repo, scanned) if scanned and WATCH.is_file() else []
    return [entry for entry in findings if entry not in passed], passed
