from __future__ import annotations

import hashlib
import importlib.util
import json
from collections.abc import Container
from pathlib import Path

WATCH = Path(__file__).resolve().parents[2] / "kvb-org-organize" / "scripts" / "watch.py"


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
    spec = importlib.util.spec_from_file_location("kvb_review_watch", WATCH)
    council = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(council)
    lists = [path.read_text(encoding="utf-8", errors="replace") for path in (council.ACCEPTED, council.KEPT_ACCEPTED) if path.is_file()]
    rows = {line for text in lists for line in text.splitlines() if concerns(line, paths)}
    return hashlib.sha256("\n".join(sorted(rows)).encode()).hexdigest()[:16]
