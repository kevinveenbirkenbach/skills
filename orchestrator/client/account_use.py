#!/usr/bin/env python3
"""Reads how much of its week the signed-in account has used, without a model (requirement 484).

Args:
    --claude: the installed Claude Code, e.g. ~/.local/bin/claude.
    --profile: the file it keeps of the operator, e.g. ~/.claude.json, whose
        oauthAccount.emailAddress is the only field read; it holds no token,
        and no credential file is opened.
    --out: the file the Orchestrator reads, e.g.
        ~/.local/state/agents-council/resources/account-use.json: {version,
        checked, account, error, until, accounts: {key: {readings: [[t,
        percent, resets]], models: [{name, percent, resets}]}}}. An account
        stands there by key_of() of its address, never by the address;
        readings are those of the last WEEK, oldest first, at least the
        newest one.

Returns:
    Runs on the host every minute through kvb-orchestrator-use.timer and asks
    Claude Code for its own /usage report when due() says so: every INTERVAL,
    at once for another account, and after a refusal WAIT later. Only the
    meters are kept; an answer without them leaves the last readings in place
    and names one of ERRORS. It prints that word and nothing of the answer,
    and exits 0.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

VERSION = 1
MINUTE = 60
INTERVAL = 15 * MINUTE
SLACK = 5
WAIT = 60 * MINUTE
WEEK = 7 * 24 * 60 * MINUTE
SECONDS = 45
ANSWER_BYTES = 4 << 20
PROFILE_BYTES = 32 << 20
NAME_CHARS = 80
MODELS = 12
ALL, ONE = "weekly_all", "weekly_scoped"
ERRORS = ("signed-out", "missing", "failed", "silent", "refused", "form", "turn", "changed", "unused")
PAUSED = ("refused", "turn")
ARGUMENTS = ("-p", "/usage", "--output-format", "stream-json", "--verbose", "--strict-mcp-config", "--no-session-persistence", "--settings", '{"disableAllHooks": true}')
EMPTY = {"version": VERSION, "checked": 0, "account": "", "error": "", "until": 0, "accounts": {}}


class Unread(Exception):
    """Carries the one word of ERRORS that says why there is no reading."""


def finite(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and abs(value) <= sys.float_info.max


def key_of(address: str) -> str:
    return hashlib.sha256(address.encode("utf-8")).hexdigest()


def read_object(path: Path, most: int) -> dict:
    """Returns:
        The JSON object path holds; {} for a missing or unreadable file, one
        of more than most bytes and one of another form.
    """
    try:
        with path.open("rb") as file:
            raw = file.read(most + 1)
        found = json.loads(raw) if len(raw) <= most else None
    except (OSError, ValueError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def signed_in(profile: Path) -> str:
    """Returns:
        key_of() the account Claude Code is signed in to now, "" without one.
    """
    account = read_object(profile, PROFILE_BYTES).get("oauthAccount")
    address = account.get("emailAddress") if isinstance(account, dict) else None
    return key_of(address) if isinstance(address, str) and address else ""


def due(state: dict, account: str, now: float) -> bool:
    """Returns:
        Whether to ask now: for another account than the last time at once,
        else INTERVAL after the last answer and never before until.
    """
    if account != state["account"] or not 0 <= now - state["checked"] < WEEK:
        return True
    return now >= state["until"] and now - state["checked"] >= INTERVAL - SLACK


def answer(claude: Path, folder: Path, seconds: float) -> str:
    """Args:
        claude: the program to start.
        folder: where it runs, so that no project's settings apply.
        seconds: how long it may take.

    Returns:
        What it printed.

    Raises:
        Unread: it is missing, fails, prints more than ANSWER_BYTES or does
            not end in time; then everything it started ends too.
    """
    with tempfile.TemporaryFile() as out:
        try:
            process = subprocess.Popen([str(claude), *ARGUMENTS], cwd=folder, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as error:
            raise Unread("missing") from error
        try:
            code = process.wait(timeout=seconds)
        except subprocess.TimeoutExpired as error:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise Unread("silent") from error
        if code != 0:
            raise Unread("failed")
        if out.tell() > ANSWER_BYTES:
            raise Unread("form")
        out.seek(0)
        return out.read().decode("utf-8", "replace")


def rows_in(text: str) -> list[dict]:
    found = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if isinstance(row, dict):
            found.append(row)
    return found


def meter(row: dict) -> tuple[float, float]:
    """Returns:
        (percent, resets) of a meter, resets in epoch seconds.

    Raises:
        Unread: it names no percent from 0 to 100 or no moment with a zone.
    """
    percent, moment = row.get("percent"), row.get("resets_at")
    if not finite(percent) or not 0 <= percent <= 100 or not isinstance(moment, str):
        raise Unread("form")
    try:
        resets = datetime.datetime.fromisoformat(moment)
    except ValueError as error:
        raise Unread("form") from error
    if resets.tzinfo is None:
        raise Unread("form")
    return percent, int(resets.timestamp())


def name_of(row: dict) -> str:
    """Returns:
        The label of what a scoped meter is for, a model or a surface.

    Raises:
        Unread: it names neither.
    """
    scope = row.get("scope")
    for part in ("model", "surface"):
        named = scope.get(part) if isinstance(scope, dict) else None
        label = named.get("display_name") if isinstance(named, dict) else None
        if isinstance(label, str) and (shown := "".join(char for char in label if char.isprintable()).strip()):
            return shown[:NAME_CHARS]
    raise Unread("form")


def took_nothing(ends: list[dict]) -> bool:
    """Args:
        ends: the result lines of a run.

    Returns:
        Whether the run took no turn and no token.
    """
    counts = ends[-1].get("usage")
    spent = [value for key, value in counts.items() if key.endswith("_tokens") and finite(value)] if isinstance(counts, dict) else []
    return ends[-1].get("num_turns") == 0 and not any(spent)


def limits_in(rows: list[dict]) -> list[dict]:
    """Returns:
        The meters the last usage_report of rows lists.

    Raises:
        Unread: as meters() says.
    """
    reports = [row["usage_report"] for row in rows if isinstance(row.get("usage_report"), dict)]
    if not reports or "rate_limits" not in reports[-1]:
        raise Unread("form")
    limits = reports[-1]["rate_limits"]
    listed = limits.get("limits", ()) if isinstance(limits, dict) else limits
    if listed is None:
        raise Unread("refused")
    return [row for row in listed if isinstance(row, dict)] if isinstance(listed, list) else []


def week_of(known: list[dict]) -> dict:
    """Args:
        known: limits_in() a report.

    Returns:
        The one meter of the whole week.

    Raises:
        Unread: as meters() says.
    """
    whole = [row for row in known if row.get("kind") == ALL]
    if len(whole) != 1:
        raise Unread("form")
    if whole[0].get("resets_at", "") is None:
        raise Unread("form" if whole[0].get("percent") else "unused")
    return whole[0]


def meters(text: str) -> dict:
    """Args:
        text: the stream-json of /usage, one object a line.

    Returns:
        {percent, resets, models: [{name, percent, resets}]} of its
        usage_report: the meter of the whole week, and one per model that has
        a reset.

    Raises:
        Unread: form for an answer without that report or of another shape,
            unused for a week without an end, which begins with its first use,
            refused when Claude Code itself got no figures, turn when the run
            took a turn or a token.
    """
    rows = rows_in(text)
    ends = [row for row in rows if row.get("type") == "result"]
    if not ends:
        raise Unread("form")
    if not took_nothing(ends):
        raise Unread("turn")
    known = limits_in(rows)
    percent, resets = meter(week_of(known))
    models = [dict(zip(("name", "percent", "resets"), (name_of(row), *meter(row)), strict=True)) for row in known if row.get("kind") == ONE and not ("resets_at" in row and row["resets_at"] is None)]
    return {"percent": percent, "resets": resets, "models": models[:MODELS]}


def noted(state: dict, account: str, found: dict, now: float) -> dict:
    """Returns:
        state with found as the newest reading of account at now.
    """
    before = state["accounts"][account]["readings"] if account in state["accounts"] else []
    kept = [reading for reading in before if now - WEEK < reading[0] < now]
    entry = {"readings": [*kept, [int(now), found["percent"], found["resets"]]], "models": found["models"]}
    return {**state, "checked": int(now), "account": account, "error": "", "until": 0, "accounts": {**state["accounts"], account: entry}}


def failed(state: dict, account: str, word: str, now: float) -> dict:
    return {**state, "checked": int(now), "account": account, "error": word, "until": int(now) + WAIT if word in PAUSED else 0}


def readable(entry: object) -> bool:
    readings = entry.get("readings") if isinstance(entry, dict) else None
    return isinstance(readings, list) and all(isinstance(reading, list) and len(reading) == 3 and all(map(finite, reading)) for reading in readings)


def loaded(path: Path) -> dict:
    """Returns:
        The state of the last run with every readable() account, EMPTY when
        there is none of this VERSION and form.
    """
    found = read_object(path, ANSWER_BYTES)
    if found.get("version") != VERSION or {key: type(value) for key, value in found.items()} != {key: type(value) for key, value in EMPTY.items()}:
        return dict(EMPTY)
    return {**found, "accounts": {key: entry for key, entry in found["accounts"].items() if readable(entry)}}


def store(path: Path, state: dict) -> None:
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
        json.dump(state, file, sort_keys=True)
    os.replace(file.name, path)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    for name in ("--claude", "--profile", "--out"):
        parser.add_argument(name, type=Path, required=True)
    args = parser.parse_args(argv)
    now, account, state = time.time(), signed_in(args.profile), loaded(args.out)
    if not due(state, account, now):
        return 0
    try:
        if not account:
            raise Unread("signed-out")
        found = meters(answer(args.claude, args.out.parent, SECONDS))
        if signed_in(args.profile) != account:
            raise Unread("changed")
        state, word = noted(state, account, found, time.time()), "read"
    except Unread as error:
        word = str(error)
        state = failed(state, account, word, time.time())
    store(args.out, state)
    print(f"account-use: {word}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
