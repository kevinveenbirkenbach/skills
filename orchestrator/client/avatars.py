#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1.
    --out: the directory the pictures go to, the unit passes
        ${KVB_ORCHESTRATOR_KEPT}/people in the kept root the hub mounts
        read-only.

Returns:
    Runs on the host through kvb-orchestrator-avatars.timer, because the
    hub page's CSP loads images from blob: only and the hub container asks
    no outside host. Asks the hub which GitHub logins its confirmed person
    records name (/api/humans/wanted), checks each login itself, and
    fetches https://avatars.githubusercontent.com/<login>?size=96, following
    redirects on that host only, into <out>/github-<login>: a PNG, JPEG, GIF
    or WebP of at most LIMIT bytes, written atomically; a picture younger
    than REFRESH seconds is kept, a failed fetch keeps the old one and
    prints one line. The hub serves it at /api/humans/<id>/avatar. The exit
    code is 0.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import hub_api

HOST = "avatars.githubusercontent.com"
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")
LIMIT = 256 << 10
REFRESH = 86400
HTTP_SECONDS = 20.0
LOGINS_LIMIT = 500
MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a")


class SameHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urllib.parse.urlsplit(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl) if parts.scheme == "https" and parts.hostname == HOST else None


OPENER = urllib.request.build_opener(SameHost)


def picture(data: bytes) -> bool:
    return len(data) <= LIMIT and (data.startswith(MAGIC) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"))


def url_of(login: str) -> str:
    return f"https://{HOST}/{urllib.parse.quote(login, safe='')}?size=96"


def fetch(url: str) -> bytes:
    """Raises:
        ValueError for an answer that is no picture of at most LIMIT bytes.
    """
    request = urllib.request.Request(url, headers={"Accept": "image/*", "User-Agent": "agent-orchestrator-avatars"})
    with OPENER.open(request, timeout=HTTP_SECONDS) as response:
        data = response.read(LIMIT + 1)
    if not picture(data):
        raise ValueError("no picture of at most 256 KiB")
    return data


def write_atomic(path: Path, data: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}-", delete=False) as handle:
        handle.write(data)
    os.chmod(handle.name, 0o644)
    os.replace(handle.name, path)


def logins(raw: object) -> list[str]:
    found = raw.get("github") if isinstance(raw, dict) else None
    return sorted({login for login in found[:LOGINS_LIMIT] if isinstance(login, str) and LOGIN.fullmatch(login)}) if isinstance(found, list) else []


def refresh(out: Path, wanted: list[str], now: float, get=fetch) -> list[str]:
    """Args:
        out: the picture directory.
        wanted: the checked logins.
        now: the current epoch.
        get: fetches one URL.

    Returns:
        The logins whose picture was written.
    """
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for login in wanted:
        path = out / f"github-{login.lower()}"
        try:
            if path.is_file() and now - path.stat().st_mtime < REFRESH:
                continue
            write_atomic(path, get(url_of(login)))
            written.append(login)
        except (OSError, ValueError) as error:
            print(f"avatars: {login}: {type(error).__name__}: {error}"[:300], file=sys.stderr)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(prog="avatars")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    request = urllib.request.Request(f"{hub_api.base_url(args.port)}/api/humans/wanted", headers=dict(hub_api.GUARD))
    try:
        wanted = logins(hub_api.call(request, hub_api.SLACK))
    except (OSError, ValueError, TypeError) as error:
        print(f"avatars: the hub named no logins: {type(error).__name__}", file=sys.stderr)
        return 0
    refresh(args.out, wanted, time.time())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
