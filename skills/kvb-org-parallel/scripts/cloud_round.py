#!/usr/bin/env python3
"""
Args:
    ROUND: a JSON file the operator's row pins: {"folder": the round folder
        with one brief <topic>.txt per lane, "account": a label such as
        account-1, never an address, "lanes": [{"topic", "branch":
        its own, such as feature/<topic>, "repository": owner/name, "base": a
        branch on GitHub, "model", "effort", "sha256": of the brief}, ...]}.
        The text of a lane on Sonnet names the agent on Opus that checked it,
        and one of a repository that is not public says that it is no audit
        and no review (lanerules.py).
        A lane without model or effort takes the signed line of the cloud
        agents (requirement 501), agent-settings.json of the host-only
        root.
    --claude FILE: the claude program, its path or its name on PATH.
    --seconds N: how long one start may take, 180 without it.
    --adds DIR: a folder whose <topic>.txt goes below the brief of that lane;
        client/postbox/start.py of the hub writes the invitations there.
    --step one|five|all: instead of a round, open the cloud to that step; a
        row of the operator, refused for an agent.

Returns:
    "lane <branch>: <session address>" on stdout per lane, once its
    claude --cloud session runs. Each starts from a small clone of its base
    branch below ~/.cache. Claude asks about trust in every new folder, so the
    clones are entered as trusted in its configuration while the round starts;
    clones and entries are gone afterwards. A lane whose log in <folder>/logs
    already holds a session is skipped, so the same row can run again, once
    the run before has ended: a run holds <folder>/round.lock. cloud_door.py
    holds back a lane while the emergency stop is on, or while the step of
    the opening, the limit of Remote or the 25 of requirement 480 leave no
    place, counted over all rounds; the same row starts it later.

Exit codes:
    0 every lane has a session, or the step is set; 1 a start failed: its
    reason on stderr and in its log, the later lanes of its repository were
    not started; or the door held a lane back; 2 refused before any start,
    also for an entry of routing.cloud.packages that means nothing.
    A lane that showed no session address in time, or whose run was ended
    in the middle, may have a session: it keeps its place for a day at most,
    and this row starts it no second time, until somebody looked for the
    session and ran cloud_waiting.py withdraw <topic>.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud_door as door
import lanerules
import package_settings
import startlog
import startterminal
from cloudlanes import NAMED, matched
from cloudnames import BRIEF_BYTES, OWN_BRANCH, OWN_TOPIC

Refused = lanerules.Refused
LEAKS = Path(__file__).resolve().parents[2] / "kvb-check-leaks" / "scripts" / "leaks.py"
CONFIG = Path.home() / ".claude.json"
CACHE = Path.home() / ".cache"
CLONES = "kvb-cloud-start."
SETTINGS = ".claude"
START_SECONDS = door.STARTING
CLONE_SECONDS = 90
LOCK_SECONDS = 10
MOST_BYTES = 1 << 20
FIELDS = {
    "topic": re.compile(OWN_TOPIC),
    "branch": re.compile(OWN_BRANCH),
    "repository": re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"),
    "base": re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_/-]|\.(?!\.))*"),
    "model": re.compile(r"[a-z][a-z0-9.-]*"),
    "effort": re.compile(r"low|medium|high|xhigh|max"),
    "sha256": re.compile(r"[0-9a-f]{64}"),
}
ACCOUNT = re.compile(r"account-[1-9][0-9]*")
CODES = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\^_=>78])")
UNSEEN = {
    startterminal.KILLED: "something ended claude before it showed a session address",
    startterminal.WELL: "claude ended without a failure and showed no session address this program knows",
}
QUESTIONS = (
    ("Upload this repository to Anthropic?", "GitHub is not connected to this Claude account, or the Claude GitHub App is not installed on {repository}; install it at https://github.com/apps/claude, then run this row again"),
    ("Trust this folder?", "Claude does not trust the clone of {repository}; its entry in the Claude configuration got lost, run this row again"),
    ("Branch {base} is not on GitHub", "{repository} has no branch {base} on GitHub"),
)


class Failed(Exception):
    pass


class Unclear(Failed):
    """No session address came in time, yet the platform may have made the session."""


def program_of(named: str) -> str:
    """Returns:
        The whole path of the claude program, as each start runs in a clone.

    Raises:
        Refused: a cloud session asks, or named is no executable file, neither
            as a path nor on PATH.
    """
    if os.environ.get("CLAUDE_CODE_REMOTE") == "true":
        raise Refused("a cloud session starts no other one; its lanes are subagents, see cloud.md")
    found = shutil.which(named)
    if found is None:
        raise Refused(f"{named} is no program on this host")
    return os.path.abspath(found)


def lane_of(raw: object, folder: Path) -> dict[str, str]:
    """Returns:
        One lane with its FIELDS and text, the brief it pins.

    Raises:
        Refused: a field is missing or malformed, or the brief is not the
        pinned one, too long, silent on its branch or like an option, or
        a lane on Sonnet names no agent that checked it.
    """
    if not isinstance(raw, dict) or set(raw) != set(FIELDS):
        raise Refused(f"a lane holds exactly {', '.join(FIELDS)}: {raw!r}")
    for name, pattern in FIELDS.items():
        if not isinstance(raw[name], str) or not pattern.fullmatch(raw[name]):
            raise Refused(f"lane {raw['topic']!r}: {raw[name]!r} is no {name}")
    brief = folder / f"{raw['topic']}.txt"
    with open(door.nofollow().open_below(folder, brief, os.O_RDONLY, 0), "rb") as file:
        held = file.read(MOST_BYTES)
    if hashlib.sha256(held).hexdigest() != raw["sha256"]:
        raise Refused(f"{brief} is not the pinned brief")
    if len(held) > BRIEF_BYTES:
        raise Refused(f"{brief} holds {len(held)} bytes, over {BRIEF_BYTES}")
    text = held.decode("utf-8")
    if matched(NAMED, text) != raw["branch"]:
        raise Refused(f"{brief} has no line that begins: Branch {raw['branch']}")
    if fault := lanerules.unfit(text, raw["model"]):
        raise lanerules.Unfit(f"{brief} {fault}")
    return {**raw, "text": text.rstrip("\n")}


def scanned(lanes: list[dict[str, str]]) -> None:
    """Raises:
        Refused: leaks.py finds a secret in a brief or cannot tell.
    """
    with tempfile.TemporaryDirectory() as copies:
        files = [Path(copies) / f"{lane['topic']}.txt" for lane in lanes]
        for copy, lane in zip(files, lanes, strict=True):
            copy.write_text(lane["text"], encoding="utf-8")
        scan = subprocess.run([sys.executable, "-I", str(LEAKS), "scan", *map(str, files)], capture_output=True, text=True, check=False)
    if scan.returncode:
        raise Refused(f"leaks.py exit {scan.returncode} on the briefs: {scan.stdout.strip() or scan.stderr.strip()}")


def told_apart(lanes: list[dict[str, str]]) -> None:
    """Raises:
        Refused: two lanes share a topic, or a branch of one repository.
    """
    if len({lane["topic"] for lane in lanes}) != len(lanes):
        raise Refused("two lanes share a topic")
    if len({(lane["repository"].lower(), lane["branch"]) for lane in lanes}) != len(lanes):
        raise Refused("two lanes of one repository share a branch")


def round_of(raw: object, file: Path) -> tuple[Path, str, list[dict[str, str]]]:
    """Args:
        raw: what file holds.

    Returns:
        (folder, account, lanes) of ROUND, every lane checked and every brief
        scanned for secrets.
    """
    if not isinstance(raw, dict) or set(raw) != {"folder", "account", "lanes"} or not isinstance(raw["lanes"], list) or not raw["lanes"]:
        raise Refused(f"{file} holds exactly folder, account and lanes")
    if not isinstance(raw["account"], str) or not ACCOUNT.fullmatch(raw["account"]):
        raise Refused("account is a label such as account-1, never an address")
    folder = Path(raw["folder"])
    lanes = [lane_of(lanerules.lined(lane, FIELDS), folder) for lane in raw["lanes"]]
    told_apart(lanes)
    scanned(lanes)
    for lane in lanes:
        lanerules.stays_here(lane)
    return folder, raw["account"], lanes


def extended(lanes: list[dict[str, str]], adds: Path) -> list[dict[str, str]]:
    """Returns:
        Every lane with the text of its own file in adds below its brief.

    Raises:
        Refused: the file says what only the pinned brief may (lanerules.py).
    """
    return [{**lane, "text": f"{lane['text']}\n\n{lanerules.below(lane['topic'], (adds / lane['topic']).with_suffix('.txt').read_text(encoding='utf-8'))}"} for lane in lanes]


@contextlib.contextmanager
def alone(folder: Path, hold: int) -> Iterator[None]:
    """Holds the round in folder for one run, so no lane gets two sessions.

    Args:
        hold: fcntl.LOCK_EX for a run of the round, fcntl.LOCK_SH for a
            start of the waiting list, which the door tells apart by topic.

    Raises:
        Refused: another run holds it.
    """
    with open(door.nofollow().open_below(folder, folder / "round.lock", os.O_WRONLY | os.O_CREAT, 0o644), "a", encoding="utf-8") as held:
        try:
            fcntl.flock(held, hold | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused(f"another run of this round is still going in {folder}; run this row again once it has ended") from None
        yield


@contextlib.contextmanager
def locked(file: Path) -> Iterator[None]:
    """Holds the folder <file>.lock, the lock Claude itself takes before it writes file."""
    lock = file.with_name(f"{file.name}.lock")
    until = time.monotonic() + LOCK_SECONDS
    while True:
        try:
            lock.mkdir()
            break
        except FileExistsError:
            if time.monotonic() >= until:
                raise Failed(f"{lock} is held by another program") from None
            time.sleep(0.1)
    try:
        yield
    finally:
        lock.rmdir()


def entrust(root: Path, clone: Path | None) -> None:
    """Args:
        root: the folder of every clone of this round.
        clone: the clone to enter as trusted; None takes every entry below
            root out again, and those a round before left of its folder.

    Raises:
        Failed: the configuration of Claude has another form, or another
            program holds it.
    """
    with locked(CONFIG):
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        projects = config.setdefault("projects", {}) if isinstance(config, dict) else None
        if not isinstance(projects, dict):
            raise Failed(f"{CONFIG} has no list of projects that a clone can be entered into")
        if clone is None:
            config["projects"] = {path: held for path, held in projects.items() if not path.startswith(f"{root}/") and (not path.startswith(f"{CACHE / CLONES}") or Path(path).exists())}
        else:
            projects[str(clone)] = {"hasTrustDialogAccepted": True}
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=CONFIG.parent, prefix=f"{CONFIG.name}.", delete=False) as staged:
            json.dump(config, staged, indent=2, ensure_ascii=False)
        os.chmod(staged.name, stat.S_IMODE(CONFIG.stat().st_mode))
        os.replace(staged.name, CONFIG)


@contextlib.contextmanager
def clones() -> Iterator[Path]:
    """Yields:
        An empty folder for the clones of one round; it and its trust entries
        are gone afterwards. What nobody can take out now costs no session
        that started: the entries go with the next round.
    """
    CACHE.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=CLONES, dir=CACHE, ignore_cleanup_errors=True) as name:
        root = Path(name)
        try:
            yield root
        finally:
            try:
                entrust(root, None)
            except (OSError, ValueError, Failed) as error:
                print(f"cloud_round: the trust entries below {root} stay in {CONFIG} until the next round, which will remove them: {error}", file=sys.stderr, flush=True)


def cloned(root: Path, lane: dict[str, str]) -> Path:
    """Returns:
        The trusted clone of the lane's base, with the files of its top
        folder only. One an earlier lane used is taken as it is: a settings
        folder made there since came from no base.

    Raises:
        Failed: git made none, or the base keeps its settings folder as a
            file or a link, which this clone would bring along.
    """
    clone = root / f"{lane['repository']}/{lane['base']}".replace("/", "--")
    if not clone.is_dir():
        argv = ["git", "clone", "--quiet", "--depth", "1", "--filter=blob:none", "--sparse", "--single-branch", "--branch", lane["base"], f"git@github.com:{lane['repository']}.git", str(clone)]
        try:
            done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=CLONE_SECONDS)
        except subprocess.TimeoutExpired:
            raise Failed(f"{lane['repository']} {lane['base']} was not cloned within {CLONE_SECONDS} s") from None
        if done.returncode:
            raise Failed(f"{lane['repository']} {lane['base']} was not cloned: {startlog.public(' '.join(done.stderr.split()))}")
        if os.path.lexists(clone / SETTINGS):
            raise Failed(f"{lane['repository']} {lane['base']} keeps {SETTINGS} as a file or a link, so its clone is not trusted")
        entrust(root, clone)
    return clone


def question_in(said: str, lane: dict[str, str]) -> str | None:
    """Args:
        said: what the terminal showed; Claude places words with cursor
            codes, not with spaces.

    Returns:
        The reason of the QUESTIONS entry it asks, else None.
    """
    shown = "".join(CODES.sub("", said).split())
    return next((reason.format(**lane) for question, reason in QUESTIONS if "".join(question.format(**lane).split()) in shown), None)


def ending_of(said: str) -> str:
    """Args:
        said: what the terminal showed until claude ended by itself.

    Returns:
        The reason of a start that ended without a session address.
    """
    lines = [line for text in CODES.sub(" ", said).splitlines() if (line := " ".join(text.split()))]
    return f"claude ended without a session address: {startlog.public(lines[-1])}" if lines else "claude ended without a session address, it printed nothing"


def start(lane: dict[str, str], root: Path, log: Path, args: argparse.Namespace) -> str:
    """Returns:
        The address of the lane's new session.

    Raises:
        Failed: it got none; startlog.notes_of() and the reason end its log.
        Unclear: claude ran and nobody saw how it ended, so there may be a
            session.
    """
    debug = root / f"{lane['topic']}.debug"
    with startlog.opened(log) as kept:
        try:
            clone = cloned(root, lane)
            argv = [args.claude, "--model", lane["model"], "--effort", lane["effort"], "--debug-file", str(debug), "--cloud", lane["text"]]
            try:
                child, terminal = startterminal.spawned(argv, clone)
            except OSError as error:
                raise Failed(f"claude did not start: {error}") from None
            try:
                said, ending = startterminal.watched(child, terminal, args.seconds, kept, lambda said: question_in(said, lane) is not None)
            except OSError as error:
                raise Unclear(f"the start broke off: {error}") from None
            found = startlog.SESSION.search(said)
            if found:
                return found.group(0)
            if reason := question_in(said, lane) or (ending_of(said) if ending == startterminal.ITSELF else ""):
                raise Failed(reason)
            if ending in UNSEEN:
                raise Unclear(UNSEEN[ending])
            raise Unclear(f"no session address within {args.seconds:g} s")
        except Failed as error:
            startlog.kept(kept, f"\n{startlog.notes_of(debug)}failed: {error}\n".encode())
            raise


def put_back(home: Path, lane: dict[str, str], before: dict | None) -> None:
    """Frees the place of a lane that surely got no session, with what the ledger held of it before."""
    door.given_back(home, lane["topic"], lambda _: before)


def turned_away(home: Path, lane: dict[str, str], log: Path, account: str) -> tuple[str, dict | None]:
    """Returns:
        (why the lane does not start, what the ledger held of it): "" once
        its start is written down in the ledger and its log is begun.
    """
    try:
        before = door.enter(home, lane["topic"], log.parents[1])
    except door.Closed as error:
        return f": {error}", None
    try:
        startlog.begun(log, account, lane)
    except OSError as error:
        put_back(home, lane, before)
        return f": {error}", None
    return "", before


def told(home: Path, lane: dict[str, str], change: dict) -> None:
    """Notes what became of a start; one nobody can note keeps its place."""
    try:
        door.noted(home, lane["topic"], change)
    except (OSError, door.Closed) as error:
        print(f"lane {lane['branch']}: its start keeps its place, for nobody could write down what became of it; check it by hand: {error}", file=sys.stderr, flush=True)


def run(folder: Path, account: str, lanes: list[dict[str, str]], args: argparse.Namespace) -> int:
    """Returns:
        How many lanes have no session.

    Raises:
        Refused: another run of the round is going on.
    """
    logs = folder / "logs"
    logs.mkdir(exist_ok=True)
    missing, held, home = 0, {}, door.home()
    with alone(folder, fcntl.LOCK_EX), clones() as root:
        for lane in lanes:
            log, name, repository, before = logs / f"{lane['topic']}.log", lane["branch"], lane["repository"], None
            try:
                if earlier := startlog.session_in(log):
                    print(f"lane {name}: {earlier}, started before", flush=True)
                    continue
                if repository in held:
                    reason = f", {repository} fails since lane {held[repository]}"
                else:
                    reason, before = turned_away(home, lane, log, account)
            except OSError as error:
                reason = f": {error}"
            if reason:
                missing += 1
                print(f"lane {name}: not started{reason}; run the round again once that is settled", file=sys.stderr, flush=True)
                continue
            try:
                url = start(lane, root, log, args)
            except (OSError, ValueError, Failed) as error:
                word = "not started"
                if isinstance(error, Unclear):
                    told(home, lane, {"reason": str(error)})
                    word = "nobody knows whether it started, so it keeps its place"
                else:
                    put_back(home, lane, before)
                missing, held[repository] = missing + 1, name
                print(f"lane {name}: {word}: {error}; see {log}", file=sys.stderr, flush=True)
                continue
            told(home, lane, {"url": url})
            print(f"lane {name}: {url}", flush=True)
    return missing


def opened(step: str) -> int:
    try:
        door.set_step(door.home(), step)
    except (OSError, door.Closed) as error:
        print(f"cloud_round: refused: {error}", file=sys.stderr)
        return 2
    print(f"the opening is at step {step}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="cloud_round.py", description="Start one claude --cloud session per lane of a round (requirements 348 and 426).")
    parser.add_argument("round", type=Path, nargs="?")
    parser.add_argument("--claude")
    parser.add_argument("--step", choices=door.STEPS)
    parser.add_argument("--adds", type=Path)
    parser.add_argument("--seconds", type=float, default=START_SECONDS)  # nocheck: clean.default-value -- how long one start may take, as documented
    args = parser.parse_args(argv)
    if [args.round is not None, args.claude is not None] != [args.step is None] * 2:
        parser.error("give ROUND with --claude, or --step alone")
    if args.step:
        return opened(args.step)
    signal.signal(signal.SIGTERM, lambda number, _: sys.exit(128 + number))
    try:
        package_settings.held(Path(door.helper("councilroot").root()))
        args.claude, (folder, account, lanes) = program_of(args.claude), round_of(json.loads(args.round.read_text(encoding="utf-8")), args.round)
        lanes = extended(lanes, args.adds) if args.adds else lanes
    except (OSError, ValueError, Refused) as error:
        print(f"cloud_round: refused: {error}", file=sys.stderr)
        return 2
    try:
        return 1 if run(folder, account, lanes, args) else 0
    except Refused as error:
        print(f"cloud_round: refused: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, Failed) as error:
        print(f"cloud_round: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
