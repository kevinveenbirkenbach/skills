#!/usr/bin/env python3
"""Args:
    --file: the host sources file, ~/.config/kvb-orchestrator/github-sources.json.
    --owners: the GitHub logins whose repositories are sampled and acted on.
    --on: the sources (github_sources.SOURCES) to switch on, every other off.
    --scope: one of github_sources.SCOPES, all by default.

Returns:
    Run as an operator row on the host, the only writer of the file the hub
    mounts read-only: writes {owners, waits, admin_issues, open_prs, created, scope}
    with mode 0600 by rename and prints it; exit 2 with the reason for
    owners or sources github_sources.host_problem() refuses. host_config()
    reads the file for client/github.py and client/runner.py.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import stat
import sys
from pathlib import Path

import github_sources

FILE_BYTES = 1 << 16


def host_config(path: Path) -> tuple[dict, str]:
    """Args:
        path: the host file, read without following a link, only a regular
            file of at most FILE_BYTES.

    Returns:
        (config, error): HOST_DEFAULTS and "" while the file is missing, the
        file's sources and "" when github_sources.host_problem() accepts
        them, else HOST_DEFAULTS and why the file is refused.
    """
    defaults = dict(github_sources.HOST_DEFAULTS)
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                return defaults, f"{path} is no regular file"
            data = handle.read(FILE_BYTES + 1)
    except FileNotFoundError:
        return defaults, ""
    except OSError as error:
        return defaults, f"{path} is unreadable: {error.strerror or error}"
    try:
        raw = json.loads(data) if len(data) <= FILE_BYTES else None
    except (ValueError, RecursionError):
        raw = None
    found = github_sources.host_problem(raw)
    return (defaults, f"{path}: {found}") if found else (github_sources.scoped(raw), "")


def write(path: Path, config: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.urandom(8).hex()}")
    try:
        with open(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600), "w", encoding="utf-8") as handle:
            handle.write(json.dumps(config, indent=1, sort_keys=True) + "\n")
        os.replace(temp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temp.unlink()
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Write the GitHub sources the host sampler and runner use; the hub cannot change them.")
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--owners", nargs="+", required=True)
    parser.add_argument("--on", nargs="*", choices=github_sources.SOURCES, default=[])
    parser.add_argument("--scope", choices=github_sources.SCOPES, default=github_sources.SCOPES[0])
    args = parser.parse_args()
    config = {"owners": args.owners, **{source: source in args.on for source in github_sources.SOURCES}, github_sources.SCOPE: args.scope}
    found = github_sources.host_problem(config)
    if found:
        print(f"refused: {found}", file=sys.stderr)
        return 2
    write(args.file.expanduser(), config)
    print(json.dumps(config, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
