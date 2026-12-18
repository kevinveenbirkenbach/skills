from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

TTL = 3600
ASK_SECONDS = 20
FILE = "repo-visibility.json"


def cached(cache: Path, repo: str, now: float) -> bool | None:
    """Returns:
        Whether repo was public at the last answer when that answer is
        younger than TTL seconds; None for no answer, an old one or a cache
        file that does not parse.
    """
    try:
        entry = json.loads(cache.read_text(encoding="utf-8")).get(repo)
        return entry["public"] if now - entry["time"] < TTL else None
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def kept(cache: Path, repo: str, public: bool, now: float) -> None:
    """Args:
        cache: the cache file; a failed write is dropped, the next ask asks
            again.
        repo: owner/name.
        public: the answer to keep.
        now: the time in seconds.
    """
    try:
        found = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({**found, repo: {"public": public, "time": now}}), encoding="utf-8")
    except (OSError, ValueError, AttributeError):
        return


def asked(repo: str) -> bool | None:
    """Returns:
        True for visibility public, False for any other visibility; None
        when gh is missing, fails, times out or answers nothing.
    """
    try:
        done = subprocess.run(["gh", "api", f"repos/{repo}", "--jq", ".visibility"], capture_output=True, text=True, timeout=ASK_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    answer = done.stdout.strip()
    return answer == "public" if done.returncode == 0 and answer else None


def public(repo: str, cache: Path) -> bool:
    """Args:
        repo: owner/name.
        cache: the hub file that keeps the answers of the last TTL seconds.

    Returns:
        Whether repo is public; False for every doubt (no gh, an API error,
        no answer), which is never kept, so the next ask asks again.
    """
    now = time.time()
    found = cached(cache, repo, now)
    if found is not None:
        return found
    answer = asked(repo)
    if answer is None:
        return False
    kept(cache, repo, answer, now)
    return answer
