"""Counts the open notices of the code scanners, one short question per repository (requirement 497)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Callable

import cloudsend

SCANS = 40
SECONDS = 30
DAY = 86400
LAST = re.compile(r'[?&]page=([0-9]+)[^>]*>; rel="last"')
NEXT = 'rel="next"'
CLOSED = ("HTTP 403", "HTTP 404")

Ask = Callable[[list[str]], tuple[str | None, str]]


def gh_page(argv: list[str]) -> tuple[str | None, str]:
    """Args:
        argv: the arguments after gh.

    Returns:
        (what gh printed, ""), (None, why) for a call that failed.
    """
    if shutil.which("gh") is None:
        return None, "gh not found"
    try:
        done = subprocess.run(["gh", *argv], capture_output=True, text=True, timeout=SECONDS, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        return None, type(error).__name__
    return (done.stdout, "") if done.returncode == 0 else (None, done.stderr.strip())


def amount(page: str) -> int | None:
    """Args:
        page: the headers and the first page of a list with one entry a page.

    Returns:
        How many entries the list has, None where GitHub names a next page
        but not the last one.
    """
    last = LAST.search(page)
    if last or NEXT in page:
        return int(last.group(1)) if last else None
    return len(json.loads(page.replace("\r\n", "\n").partition("\n\n")[2]))


def closed(error: str) -> bool:
    """Returns:
        Whether GitHub tells this login no number at all; a rate limit comes
        with the same HTTP 403 and passes.
    """
    return any(word in error for word in CLOSED) and not cloudsend.SLOW_DOWN.search(error)


def due(row: dict | None, now: float) -> bool:
    return row is None or row["count"] is not None or now - row["at"] >= DAY


def counted(ask: Ask, names: list[str], held: dict[str, dict], now: float) -> dict[str, dict]:
    """Args:
        ask: gh_page() or a stand-in.
        names: owner/name of each repository.
        held: {at, count} of the last looks: count None where GitHub tells
            the login no number, which is asked again after a DAY.

    Returns:
        held brought up to date for at most SCANS repositories, those asked
        longest ago first; an answer that fails leaves its row as it was.
    """
    rows = {name: held[name] for name in names if name in held}
    order = sorted((name for name in names if due(rows.get(name), now)), key=lambda name: rows[name]["at"] if name in rows else 0)
    for name in order[:SCANS]:
        page, error = ask(["api", "--include", f"repos/{name}/code-scanning/alerts?state=open&per_page=1"])
        if page is not None:
            rows[name] = {"at": now, "count": amount(page)}
        elif closed(error):
            rows[name] = {"at": now, "count": None}
    return rows
