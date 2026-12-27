#!/usr/bin/env python3
"""Environment:
    AGENTS_COUNCIL_ROOT, XDG_STATE_HOME, HOME: the council directory the
        kvb-org-organize councilroot.py resolves; queue: and row: read its
        queue.json and rasci.json, never writing and never taking a lock.

Args:
    wait.py --interval <s> --timeout <s> PROBE [PROBE ...]
    --interval: seconds between polls, required.
    --timeout: seconds after which the wait ends unchanged, required.
    PROBE, one of:
        queue:<job id>: the status of the job in the queue store, `absent`
            once it left.
        row:<slug>: the status of the operator row operator/<slug> in the
            register, `/failed` appended while a failed run stopped it,
            `absent` without the row.
        log:<path>:<regex>: how many lines of the file match the regex; a
            missing file counts 0.
        ref:<repo dir>:<ref>: the commit `git rev-parse` names for a local or
            remote-tracking ref.
        mtime:<path>: the modification time of the file in nanoseconds,
            `absent` without it.

Output:
    The first snapshot is the baseline. While no probe differs from it
    nothing is printed. On the first poll that differs, one line per changed
    probe, `<probe>: <old> -> <new>`, then exit. A probe that cannot be read
    after the baseline shows as `unreadable`.
    Errors go to stderr as `wait: <message>`.

    In a cloud session (rest.py) one call ends after nine minutes at the latest. What it saw last is kept
    in the council's wait/ directory and is the baseline of the next call with
    the same probes, which looks at once, so no change between two calls is
    lost. A queue: or row: probe without its store cannot be read.

Exit codes:
    10 a probe changed; 0 the timeout passed unchanged, nothing printed;
    3 a probe could not be read at the baseline; 2 usage error.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Protocol, TextIO

SKILLS = Path(__file__).resolve().parents[2]
CHANGED, UNCHANGED, UNREADABLE, USAGE = 10, 0, 3, 2
DESCRIPTION = "Exit on the first change of the watched probes"
ABSENT = "absent"
GONE = "unreadable"
PREFIX = "operator/"
GIT_SECONDS = 20


def load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_wait_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COUNCIL = load("councilroot", SKILLS / "kvb-org-organize" / "scripts" / "councilroot.py")
REST = load("rest", Path(__file__).resolve().with_name("rest.py"))
STORES = {"queue": "queue.json", "row": "rasci.json"}


class Pace(Protocol):
    def monotonic(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class Unreadable(Exception):
    """Args:
        message: why the probe cannot be read, one line.
    """


def read_json(path: Path) -> dict:
    """Returns:
        The object in the file at path, {} without the file; Unreadable for
        invalid JSON, a read error or another top-level type.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as error:
        raise Unreadable(f"{path}: {error}") from error
    if not isinstance(data, dict):
        raise Unreadable(f"{path} is not a JSON object")
    return data


def queue_status(job: str) -> str:
    entries = read_json(COUNCIL.root() / "queue.json").get("entries", [])
    found = next((e for e in entries if isinstance(e, dict) and e.get("id") == job), None)
    return ABSENT if found is None else str(found.get("status"))


def row_status(slug: str) -> str:
    row = read_json(COUNCIL.root() / "rasci.json").get(PREFIX + slug)
    if not isinstance(row, dict):
        return ABSENT
    return f"{row.get('status')}/failed" if row.get("failed") else str(row.get("status"))


def log_count(spec: str) -> str:
    path, sep, regex = spec.partition(":")
    if not sep:
        raise Unreadable("log needs <path>:<regex>")
    try:
        found = re.compile(regex)
        with open(path, encoding="utf-8", errors="replace") as handle:
            return str(sum(1 for line in handle if found.search(line)))
    except FileNotFoundError:
        return "0"
    except (OSError, re.error) as error:
        raise Unreadable(f"{path}: {error}") from error


def ref_sha(spec: str) -> str:
    folder, sep, ref = spec.partition(":")
    if not sep or not ref or ref.startswith("-"):
        raise Unreadable("ref needs <repo dir>:<ref>")
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
            cwd=folder, capture_output=True, text=True, check=False, timeout=GIT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise Unreadable(f"{folder}: {error}") from error
    if done.returncode:
        raise Unreadable(f"{folder}: no commit {ref!r}")
    return done.stdout.strip()


def file_mtime(path: str) -> str:
    try:
        return str(Path(path).stat().st_mtime_ns)
    except FileNotFoundError:
        return ABSENT
    except OSError as error:
        raise Unreadable(f"{path}: {error}") from error


READERS: dict[str, Callable[[str], str]] = {
    "queue": queue_status,
    "row": row_status,
    "log": log_count,
    "ref": ref_sha,
    "mtime": file_mtime,
}


def read(probe: str) -> str:
    """Returns:
        The current value of probe; Unreadable when it cannot be read.
    """
    kind, _, spec = probe.partition(":")
    return READERS[kind](spec)


def snapshot(probes: Sequence[str], strict: bool) -> dict[str, str]:
    """Args:
        probes: the probe words.
        strict: True raises Unreadable for a probe that cannot be read, False
            gives it the value GONE.
    """
    values = {}
    for probe in probes:
        try:
            values[probe] = read(probe)
        except Unreadable:
            if strict:
                raise
            values[probe] = GONE
    return values


def kept(probes: Sequence[str]) -> Path:
    name = hashlib.sha256("\n".join(probes).encode("utf-8")).hexdigest()
    return Path(COUNCIL.directory(COUNCIL.root(), "wait")) / f"{name}.json"


def first(probes: Sequence[str]) -> tuple[dict[str, str], bool]:
    """Returns:
        The baseline and whether it is the one the last call with these
        probes left, as only a cloud session keeps it; Unreadable while a
        probe that was GONE still is and no other one changed.
    """
    try:
        last = read_json(kept(probes)) if REST.cloud() else {}
    except Unreadable as error:
        print(f"wait: {error}; a new baseline starts", file=sys.stderr)
        last = {}
    if last and (GONE not in last.values() or changes(last, snapshot(probes, False))):
        return last, True
    return snapshot(probes, True), False


def keep(probes: Sequence[str], values: dict[str, str]) -> None:
    if REST.cloud():
        path = kept(probes)
        temp = path.with_name(f".{path.name}.{os.getpid()}")
        temp.write_text(json.dumps(values), encoding="utf-8")
        os.replace(temp, path)


def unstored(probes: Sequence[str]) -> str | None:
    """Returns:
        The first queue: or row: probe whose store a cloud session does not
        have, None on every other host: `absent` would read as done there.
    """
    missing = [probe for probe in probes if (name := STORES.get(probe.partition(":")[0])) and not (COUNCIL.root() / name).is_file()]
    return missing[0] if missing and REST.cloud() else None


def changes(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return [f"{probe}: {before[probe]} -> {after[probe]}" for probe in before if after[probe] != before[probe]]


def watch(probes: Sequence[str], interval: float, timeout: float, pace: Pace, out: TextIO) -> int:
    """Args:
        probes: the probe words.
        interval: seconds between polls.
        timeout: seconds the wait lasts; a poll that would start after it
            ends the wait.
        pace: an object with monotonic() and sleep(seconds), the time module.
        out: where the change lines go.

    Returns:
        CHANGED after printing the lines of the first poll that differs from
        the baseline, UNCHANGED at the timeout, UNREADABLE with one stderr
        line for a probe the baseline cannot read.
    """
    end = pace.monotonic() + timeout
    try:
        baseline, look = first(probes)
        keep(probes, baseline)
    except Unreadable as error:
        print(f"wait: {error}", file=sys.stderr)
        return UNREADABLE
    while look or pace.monotonic() + interval <= end:
        if not look:
            pace.sleep(interval)
        look, now = False, snapshot(probes, False)
        lines = changes(baseline, now)
        if lines:
            keep(probes, now)
            print("\n".join(lines), file=out, flush=True)
            return CHANGED
    return UNCHANGED


def valid(probe: str) -> bool:
    kind, sep, spec = probe.partition(":")
    return bool(sep and spec and kind in READERS)


def main(argv: Sequence[str]) -> int:
    top = argparse.ArgumentParser(prog="wait.py", description=DESCRIPTION)
    top.add_argument("--interval", type=float, required=True)
    top.add_argument("--timeout", type=float, required=True)
    top.add_argument("probes", nargs="+", metavar="PROBE")
    args = top.parse_args(argv)
    bad = [probe for probe in args.probes if not valid(probe)]
    if bad:
        print(f"wait: bad probe {bad[0]!r}; kinds: {', '.join(READERS)}", file=sys.stderr)
        return USAGE
    if args.interval <= 0 or args.timeout < 0:
        print("wait: --interval must be positive and --timeout not negative", file=sys.stderr)
        return USAGE
    gone = unstored(args.probes)
    if gone:
        print(f"wait: {gone}: this session has no such store, so there is nothing to wait for", file=sys.stderr)
        return UNREADABLE
    return watch(args.probes, *REST.capped("wait", args.interval, args.timeout), time, sys.stdout)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
