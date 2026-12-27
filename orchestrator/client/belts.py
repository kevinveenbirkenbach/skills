#!/usr/bin/env python3
"""Args:
    --port: port of the Orchestrator on 127.0.0.1.
    --book: belts.json in the hub's state directory, the daily cache the hub
        shows (requirement 311); beltsforge.FIGURES beside it keeps the
        GitHub figures between runs.
    --council: the council directory with the agents' claims, the RASCI
        register and its archive, and the radio log.
    --commits: github_belts.OUTPUT the GitHub sampler keeps: the
        Co-Authored-By commits GitHub reports on the default branch of each
        repository it holds.
    --transcripts: the root of the agents' session transcripts
        (<project>/<session>.jsonl), whose first and last entries give each
        agent's lifetime.
    --overrides: belts.yml, the operator's `<key>: <belt>` lines.

Returns:
    Runs on the host through kvb-orchestrator-belts.timer every hour,
    because the hub container asks no outside host. While belts.json is
    less than a day old and was made from the belts.yml of now, it reads and
    asks nothing; a changed belts.yml is applied at the next run. Else it
    reads belts.yml (a bad line: exit 1, nothing written), asks the hub for
    the GitHub logins of the operator and the persons (HUMANS_WANTED), and
    gathers each login's public GitHub figures over the hourly runs of the
    day (beltsforge.gather()), every counted review in its own month. Once
    every figure of the round is in, it reads each agent's claims, done
    register tasks, radio messages, Co-Authored-By commits
    (github_belts.commit_facts()) and transcripts, ranks humans and agents
    in their own pools and writes belts.json; while the commits of a
    repository are not current, each computed agent belt carries PARTIAL
    and the repositories are named on stderr. A source that fails or is
    missing or unreadable writes no belts.json, keeps the previous one and
    exits 1; a malformed claim is named and skipped; figures already read
    stay for the next run. A run that only waits for lookups writes nothing
    and exits 0, or 1 once belts.json is older than STALE_DAYS.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import stat
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

import avatars
import beltsforge as forge
import github_belts
import hub_api
from beltsforge import SourceFailed
from kvb_orchestrator import belts as rules
from kvb_orchestrator.clientfacts import (
    HUMANS_WANTED,
    OPERATOR_KEY,
    RECORD_ID,
    REGISTER,
)
from kvb_orchestrator.council import CLAIM_FILES, NEWS, OFFICE, read_claims
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.lifetimes import edge_times, lifetime, session_gone
from kvb_orchestrator.records import (
    READ_FLAGS,
    epoch,
    iso_epoch,
    parse_line,
    read_json,
)

ARCHIVE = "rasci-archive.json"
STALE_DAYS = 2
NEWS_TAIL = 8 << 20
PARTIAL = "partial"


def human(login: str, operator: bool, figures: dict, now: float) -> rules.Member | None:
    """Returns:
        The login's member: its score from its merged pull requests and
        every counted review it submitted, each in the month it was
        submitted in; its last event the rules.newest() of its merges, pull
        requests, commits and reviews. None for a login GitHub does not
        know.
    """
    held = figures["logins"][login]
    if held["unknown"]:
        return None
    kept = figures["reviews"].get(login, {})
    reviewed = [(pr["owner"], ts) for pr in held["reviewed"] for ts in kept.get(pr["pr"], {}).get("times", [])]
    reviews = [{"owner": owner, "month": forge.month_of(ts)} for owner, ts in reviewed]
    events = [*(pr["ts"] for pr in held["merged"]), *(ts for _owner, ts in reviewed), *(ts for ts in (held["authored"], held["committed"]) if ts is not None)]
    return rules.Member(rules.human_key(login, operator), rules.HUMANS, rules.human_score(login, held["merged"], reviews), rules.newest(events, now))


def commit_facts(path: Path, now: float) -> tuple[list[tuple[float, str]], list[str]]:
    """Returns:
        github_belts.commit_facts() of the file; SourceFailed while it is
        missing, unreadable or of another shape.
    """
    try:
        return github_belts.commit_facts(read_json(path), now)
    except ValueError as error:
        raise SourceFailed(str(error)) from None


def council_rows(path: Path, required: bool) -> dict:
    """Args:
        path: the register or its archive.
        required: whether a missing file fails the run (the register) or
            holds no row (the archive, written only once a task is
            archived).

    Returns:
        The file's rows; SourceFailed for a required file that is missing
        and for any file that exists but holds no JSON object.
    """
    if not path.exists():
        if required:
            raise SourceFailed(f"{path.name} is missing")
        return {}
    data = read_json(path)
    if not isinstance(data, dict):
        raise SourceFailed(f"{path.name} unreadable")
    return data


def done_rows(council: Path) -> list[dict]:
    rows = [*council_rows(council / REGISTER, True).values(), *council_rows(council / ARCHIVE, False).values()]
    return [row for row in rows if isinstance(row, dict) and row.get("status") == "done"]


def claims_of(council: Path) -> list[dict]:
    """Returns:
        read_claims() of the council; every claim file it dropped because it
        could not be read is named on stderr and skipped, so one malformed
        claim stops no other belt.
    """
    claims = read_claims(council)
    listed = {path.parent.relative_to(council).as_posix() for pattern in CLAIM_FILES for path in council.glob(pattern)}
    dropped = sorted(office for office in listed - {claim["office"] for claim in claims} if OFFICE.fullmatch(office))
    if dropped:
        print(f"belts: claims unreadable, skipped: {', '.join(dropped)}"[:300], file=sys.stderr)
    return claims


def radio_rows(council: Path) -> list[dict]:
    """Returns:
        The messages in the last NEWS_TAIL bytes of the radio log, the line
        that cut cuts in two dropped; none while the log does not exist yet.
        SourceFailed when it exists but is a link, no regular file or
        unreadable.
    """
    try:
        fd = os.open(council / NEWS, READ_FLAGS)
    except FileNotFoundError:
        return []
    except OSError as error:
        raise SourceFailed(f"{NEWS} unreadable: {type(error).__name__}") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise SourceFailed(f"{NEWS} is no regular file")
        start = max(0, info.st_size - NEWS_TAIL)
        data = os.pread(fd, NEWS_TAIL, start)
    except OSError as error:
        raise SourceFailed(f"{NEWS} unreadable: {type(error).__name__}") from None
    finally:
        os.close(fd)
    lines = data.decode("utf-8", errors="replace").splitlines()
    return [row for row in map(parse_line, lines[1:] if start else lines) if row is not None]


def transcript_paths(transcripts: Path) -> dict[str, Path]:
    """Returns:
        By session id the first transcript <project>/<session>.jsonl of the
        root in path order, found by listing, so no name a claim holds
        becomes a pattern; SourceFailed when the root is no directory.
    """
    if not transcripts.is_dir():
        raise SourceFailed(f"{transcripts} is no directory")
    found: dict[str, Path] = {}
    for path in sorted(transcripts.glob("*/*.jsonl")):
        found.setdefault(path.stem, path)
    return found


def agent_lifetime(sessions: list[tuple[str, float | None]], paths: dict[str, Path], now: float) -> float:
    """Args:
        sessions: (session id, newest beat) of each claim the agent holds.
        paths: transcript_paths().
        now: epoch seconds.

    Returns:
        Its lifetime (requirement 311, decision 6): from the first entry of
        its earliest transcript to now while any of its sessions lives, else
        to the last entry of its latest one, each read by
        lifetimes.lifetime() with lifetimes.session_gone(); 0 without a
        transcript.
    """
    spans = []
    for session, beat in sessions:
        path = paths.get(session)
        times = edge_times(path) if path is not None else (None, None, None)
        life = lifetime(times, session_gone(beat, times[2], now))
        if life["since"] is not None:
            spans.append((life["since"], now if life["until"] is None else life["until"]))
    return max(0.0, max(end for _born, end in spans) - min(born for born, _end in spans)) if spans else 0.0


def agent_members(council: Path, history: list[tuple[float, str]], transcripts: Path, now: float) -> list[rules.Member]:
    """Args:
        council: the council directory.
        history: (time, Co-Authored-By lines) of each commit that counts.
        transcripts: the root of the session transcripts.
        now: epoch seconds.

    Returns:
        One member per agent holding a claim: its Co-Authored-By commits, its
        done tasks and agent_lifetime(); its last event the rules.newest()
        of its commits, done tasks and radio messages.
    """
    if not council.is_dir():
        raise SourceFailed(f"{council.name} is no directory")
    claims = [{**claim, "key": rules.agent_key(claim["address"])} for claim in claims_of(council)]
    claims = [claim for claim in claims if claim["key"]]
    done = done_rows(council)
    radio = radio_rows(council)
    paths = transcript_paths(transcripts)
    members = []
    for name in sorted({claim["key"] for claim in claims}):
        sessions = [(claim["session"], claim["beat"]) for claim in claims if claim["key"] == name]
        trailed = [ts for ts, lines in history if github_belts.trailer_commits([lines], name)]
        tasks = [row for row in done if rules.agent_key(row.get("worker")) == name]
        spoke = [ts for row in radio if rules.agent_key(row.get("from")) == name and (ts := epoch(row.get("ts"))) is not None]
        events = [*trailed, *spoke, *(ts for row in tasks if (ts := iso_epoch(row.get("updated"))) is not None)]
        members.append(rules.Member(name, rules.AGENTS, rules.agent_score(len(trailed), len(tasks), agent_lifetime(sessions, paths, now)), rules.newest(events, now)))
    return members


def ranked_key(key: str) -> bool:
    return key == OPERATOR_KEY or RECORD_ID.fullmatch(key) is not None


def logins_of(port: int) -> list[tuple[str, bool]]:
    """Returns:
        (login, whether it is the operator's) of the GitHub login of the
        operator and of every person the hub names; an unmapped participant,
        whose picture the hub also wants, is ranked by no belt. TypeError
        for an answer without its avatars list, SourceFailed for one beyond
        avatars.WANTED_LIMIT.
    """
    request = urllib.request.Request(f"{hub_api.base_url(port)}{HUMANS_WANTED}", headers=dict(hub_api.GUARD))
    answer = hub_api.call(request, hub_api.SLACK)
    if not isinstance(answer.get("avatars"), list):
        raise TypeError("the hub named no avatars")
    found, left_out = avatars.entries(answer)
    if left_out:
        raise SourceFailed(f"the hub named {left_out} people beyond {avatars.WANTED_LIMIT}")
    return sorted({(entry["github"], entry["key"] == OPERATOR_KEY) for entry in found if entry["github"] and ranked_key(entry["key"])})


def failure(error: BaseException) -> str:
    return f"HTTP {error.code}" if isinstance(error, urllib.error.HTTPError) else str(error) if isinstance(error, SourceFailed | ValueError) else type(error).__name__


def waited(held: dict | None, figures: dict, pending: int, now: float) -> int:
    """Returns:
        The exit code of a run whose lookups wait: 0 while belts.json (or,
        without one, the round of lookups) is at most STALE_DAYS old, else
        1 with the age named, so a job that never completes is seen.
    """
    since = held["computed_at"] if held is not None else figures["round"]
    if now - since > STALE_DAYS * rules.DAY:
        print(f"belts: belts.json is {int((now - since) // rules.DAY)} days old and {pending} GitHub lookups still wait", file=sys.stderr)
        return 1
    print(f"belts: {pending} GitHub lookups wait for the next run; belts.json stays", file=sys.stderr)
    return 0


def marked(found: dict[str, dict], unknown: list[str]) -> dict[str, dict]:
    """Returns:
        found with PARTIAL set on each computed agent belt while unknown
        names a repository whose commits are not current.
    """
    if not unknown:
        return found
    print(f"belts: commits not current, agent belts show the last known: {' '.join(unknown)}"[:300], file=sys.stderr)
    return {key: {**entry, PARTIAL: True} if entry["pool"] == rules.AGENTS and not entry["override"] else entry for key, entry in found.items()}


def run(book: Path, council: Path, commits: Path, transcripts: Path, overrides: Path, now: float, logins: Callable[[], list[tuple[str, bool]]], get: forge.Get) -> int:
    """Args:
        book: belts.json.
        council: the council directory.
        commits: github_belts.OUTPUT.
        transcripts: the root of the session transcripts.
        overrides: belts.yml, absent for none.
        now: epoch seconds of the run.
        logins: the GitHub logins to rank with their operator flag, logins_of() or a stand-in.
        get: beltsforge.fetch() with its opener, or a stand-in.

    Returns:
        The exit code (see the module); belts.json is written only once
        every figure of every login and agent is in. A new round of lookups
        begins once the last complete belts.json is a day old; a run that
        only applies a changed belts.yml keeps the time of its figures.
    """
    cache = rules.BeltBook(book)
    try:
        text = overrides.read_text(encoding="utf-8") if overrides.is_file() else ""
        filed = rules.overrides(text)
    except (OSError, UnicodeDecodeError, ToolError) as error:
        print(f"belts: {error}"[:300], file=sys.stderr)
        return 1
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if cache.fresh(now, digest):
        return 0
    held = cache.read()
    current = held is not None and now - held["computed_at"] < rules.DAY
    path = book.with_name(forge.FIGURES)
    figures = forge.held_figures(path)
    if figures["round"] is None or (held is not None and not current and held["computed_at"] >= figures["round"]):
        figures["round"] = now
    try:
        known = logins()
        pending = forge.gather(figures, known, now, get, lambda: forge.save_figures(path, figures))
        if pending:
            return waited(held, figures, pending, now)
        history, unknown = commit_facts(commits, now)
        agents = agent_members(council, history, transcripts, now)
    except (OSError, ValueError, TypeError, KeyError, SourceFailed) as error:
        print(f"belts: nothing written: {failure(error)}"[:300], file=sys.stderr)
        return 1
    humans = [member for login, operator in known if (member := human(login, operator, figures, now)) is not None]
    cache.write(marked(rules.belts([*humans, *agents], filed, now), unknown), held["computed_at"] if current else now, digest)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="belts")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--book", type=Path, required=True)
    parser.add_argument("--council", type=Path, required=True)
    parser.add_argument("--commits", type=Path, required=True)
    parser.add_argument("--transcripts", type=Path, required=True)
    parser.add_argument("--overrides", type=Path, required=True)
    args = parser.parse_args()
    opener = forge.github_opener()
    return run(args.book, args.council, args.commits, args.transcripts, args.overrides, time.time(), lambda: logins_of(args.port), lambda url: forge.fetch(url, opener))


if __name__ == "__main__":
    raise SystemExit(main())
