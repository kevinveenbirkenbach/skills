#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1.
    --out: the directory the pictures go to, the unit passes
        ${KVB_ORCHESTRATOR_KEPT}/people in the kept root the hub mounts
        read-only.
    --openproject: the OpenProject host file of openproject_sources.py; its
        url and the keyring token for it reach the OpenProject source.

Returns:
    Runs on the host through kvb-orchestrator-avatars.timer, because the
    hub page's CSP loads images from the hub's own origin only and the hub
    container asks no outside host. Asks the hub which pictures it wants
    (/api/humans/wanted: the operator, every person and every unmapped
    participant with a source),
    checks each entry itself and tries its sources in order until one has
    a picture: Gravatar by the sha256 of the e-mail with d=404, the
    OpenProject avatar of the mapped user (only while an OpenProject
    connection exists), the GitHub picture of the login. The picture goes
    to <out>/<name>: a PNG, JPEG, GIF or WebP of at most AVATAR_LIMIT bytes,
    written atomically, its mtime its age; a picture or a miss younger than
    REFRESH seconds is kept, so every source is asked at most once per
    REFRESH. The hub serves it at /api/humans/<id>/avatar. The exit code is
    0, or 1 when the hub wanted more than WANTED_LIMIT pictures: the first
    WANTED_LIMIT are fetched and the count left out is named on stderr.
"""

from __future__ import annotations

import argparse
import errno
import os
import re
import stat
import sys
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

import hub_api
import openproject
import openproject_sources
from kvb_orchestrator.clientfacts import (
    AVATAR_FILE,
    AVATAR_KEY,
    AVATAR_LIMIT,
    HUMANS_WANTED,
    LOGIN,
    OP_USER,
    WANTED_LIMIT,
    image_type,
)
from kvb_orchestrator.records import write_atomic

HOST = "avatars.githubusercontent.com"
GRAVATAR = "gravatar.com"
HOSTS = frozenset({HOST, GRAVATAR, "www.gravatar.com", "secure.gravatar.com", "0.gravatar.com"})
NAME = re.compile(AVATAR_FILE)
KEY = re.compile(AVATAR_KEY)
DIGEST = re.compile(r"[0-9a-f]{64}")
SOURCES = {"gravatar": DIGEST, "openproject": OP_USER, "github": LOGIN}
REFRESH = 86400
HTTP_SECONDS = 20.0
MISS = ".miss-"
MISS_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
MISS_MODE = 0o644

Get = Callable[[str, dict], bytes]


class KnownHosts(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, *answer):
        parts = urllib.parse.urlsplit(answer[-1])
        return super().redirect_request(req, *answer) if parts.scheme == "https" and parts.hostname in HOSTS and "Authorization" not in req.headers else None


OPENER = urllib.request.build_opener(KnownHosts)


def picture(data: bytes) -> bool:
    return len(data) <= AVATAR_LIMIT and image_type(data) is not None


def url_of(login: str) -> str:
    return f"https://{HOST}/{urllib.parse.quote(login, safe='')}?size=96"


def gravatar_of(digest: str) -> str:
    return f"https://{GRAVATAR}/avatar/{digest}?s=96&d=404"


def fetch(url: str, headers: dict) -> bytes:
    """Raises:
        OSError for an unreachable host or an HTTP error such as Gravatar's
        404 for an e-mail without a picture; ValueError for an answer that
        is no picture of at most AVATAR_LIMIT bytes.
    """
    request = urllib.request.Request(url, headers={"Accept": "image/*", "User-Agent": "agent-orchestrator-avatars", **headers})
    with OPENER.open(request, timeout=HTTP_SECONDS) as response:
        data = response.read(AVATAR_LIMIT + 1)
    if not picture(data):
        raise ValueError(f"no picture of at most {AVATAR_LIMIT} bytes")
    return data


def named(values: dict[str, str]) -> bool:
    """Returns:
        Whether key and name are in the hub's shape and the name is one of
        that key's own pictures.
    """
    return KEY.fullmatch(values["key"]) is not None and NAME.fullmatch(values["name"]) is not None and values["name"].startswith(f"person-{values['key']}-")


def sourced(values: dict[str, str]) -> bool:
    """Returns:
        Whether at least one of SOURCES is given and each given one is in
        its own shape.
    """
    given = [key for key in SOURCES if values[key]]
    return bool(given) and all(SOURCES[key].fullmatch(values[key]) for key in given)


def entry_of(raw: object) -> dict | None:
    """Returns:
        The avatar of the hub's answer when it is well formed: name and key
        in the hub's shape, gravatar a sha256, openproject a user id and
        github a login, each optional but one given; else None, so no answer
        reaches a path or a host it should not.
    """
    values = {key: raw.get(key) if isinstance(raw, dict) else None for key in ("key", "name", *SOURCES)}
    if not all(isinstance(value, str) for value in values.values()):
        return None
    return values if named(values) and sourced(values) else None


def entries(raw: object) -> tuple[list[dict], int]:
    """Returns:
        (entries, left out): entry_of() of the first WANTED_LIMIT avatars of
        the hub's answer that are well formed, and how many avatars lay
        beyond WANTED_LIMIT.
    """
    found = raw.get("avatars") if isinstance(raw, dict) else None
    found = found if isinstance(found, list) else []
    return [entry for entry in map(entry_of, found[:WANTED_LIMIT]) if entry is not None], max(0, len(found) - WANTED_LIMIT)


def sources(entry: dict, connection: tuple[str, str] | None) -> list[tuple[str, dict]]:
    """Args:
        entry: one of entries().
        connection: (base url, Authorization header) of the OpenProject
            connection, None without one.

    Returns:
        (url, headers) per source of entry in the order of requirement 190:
        Gravatar, OpenProject, GitHub.
    """
    found = [(gravatar_of(entry["gravatar"]), {})] if entry["gravatar"] else []
    if entry["openproject"] and connection is not None:
        base, auth = connection
        found.append((f"{base}{openproject.API}/users/{entry['openproject']}/avatar", {"Authorization": auth}))
    return found + ([(url_of(entry["github"]), {})] if entry["github"] else [])


def fresh(path: Path, now: float) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and now - info.st_mtime < REFRESH


def mark_miss(miss: Path, now: float) -> None:
    """Raises:
        OSError when miss is a link or no regular file: the marker is
        opened without following a link, and its time set through that
        descriptor.
    """
    fd = os.open(miss, MISS_FLAGS, MISS_MODE)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(f"{miss.name} is no regular file")
        os.utime(fd, (now, now))
    finally:
        os.close(fd)


def refresh(out: Path, wanted: list[dict], now: float, get: Get, connection: tuple[str, str] | None) -> list[str]:
    """Args:
        out: the picture directory.
        wanted: entries().
        now: the current epoch.
        get: fetches one URL with its headers, fetch() or a stand-in.
        connection: see sources().

    Returns:
        The keys whose picture was written; an entry whose sources all fail
        leaves a miss marker, and older pictures of the same key go. OSError
        before anything is written when out is a link or no directory.
    """
    out.mkdir(parents=True, exist_ok=True)
    if not stat.S_ISDIR(out.lstat().st_mode):
        raise OSError(errno.ENOTDIR, "the picture directory is a link or no directory", str(out))
    written = []
    for entry in wanted:
        path, miss = out / entry["name"], out / f"{MISS}{entry['name']}"
        if fresh(path, now) or fresh(miss, now):
            continue
        for url, headers in sources(entry, connection):
            try:
                data = get(url, headers)
            except (OSError, ValueError) as error:
                print(f"avatars: {entry['key']}: {urllib.parse.urlsplit(url).hostname}: {type(error).__name__}"[:300], file=sys.stderr)
                continue
            write_atomic(path, data)
            written.append(entry["key"])
            break
        else:
            try:
                mark_miss(miss, now)
            except OSError as error:
                print(f"avatars: {entry['key']}: miss marker: {type(error).__name__}"[:300], file=sys.stderr)
        for old in [*out.glob(f"person-{entry['key']}-*"), *out.glob(f"{MISS}person-{entry['key']}-*")]:
            if old.name not in (path.name, miss.name):
                old.unlink(missing_ok=True)
    return written


def openproject_connection(config: Path) -> tuple[str, str] | None:
    """Returns:
        (base url, Authorization header) of the OpenProject host file and
        the keyring's credential for it; None while either is missing.
    """
    found, problem = openproject.host_config(config)
    if problem or not found["url"]:
        return None
    token, _ = openproject.keyring_token(found["url"])
    return (found["url"], openproject.Client(found["url"], token, openproject.send_http).auth) if token else None


def main() -> int:
    parser = argparse.ArgumentParser(prog="avatars")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--openproject", type=Path, default=Path(os.path.expanduser(openproject_sources.HOST_PATH)))
    args = parser.parse_args()
    request = urllib.request.Request(f"{hub_api.base_url(args.port)}{HUMANS_WANTED}", headers=dict(hub_api.GUARD))
    try:
        wanted, left_out = entries(hub_api.call(request, hub_api.SLACK))
    except (OSError, ValueError, TypeError) as error:
        print(f"avatars: the hub named no pictures: {type(error).__name__}", file=sys.stderr)
        return 0
    try:
        refresh(args.out, wanted, time.time(), fetch, openproject_connection(args.openproject) if any(entry["openproject"] for entry in wanted) else None)
    except OSError as error:
        print(f"avatars: {args.out}: {error.strerror or type(error).__name__}", file=sys.stderr)
        return 1
    if left_out:
        print(f"avatars: the hub wants {left_out} pictures beyond the {WANTED_LIMIT} fetched; none of them was asked", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
