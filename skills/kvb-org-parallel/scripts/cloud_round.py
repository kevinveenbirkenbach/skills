#!/usr/bin/env python3
"""
Args:
    ROUND: a JSON file the operator's row pins: {"folder": the round folder
        with one brief <topic>.txt per lane, "account": a label such as
        account-1, never an address, "lanes": [{"topic", "branch":
        its own, such as feature/<topic>, "repository": owner/name, "base": a
        branch on GitHub, "model", "effort", "sha256": of the brief}, ...]}.
    --claude FILE: the claude program, its path or its name on PATH.
    --seconds N: how long one start may take, 180 without it.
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
    holds back a lane while the emergency stop is on or the step of the
    opening has no place left, counted over all rounds; the same row starts
    it later.

Exit codes:
    0 every lane has a session, or the step is set; 1 a start failed: its
    reason on stderr and in its log, the later lanes of its repository were
    not started; or the door held a lane back; 2 refused before any start.
"""

from __future__ import annotations

import argparse
import codecs
import contextlib
import fcntl
import hashlib
import json
import os
import pty
import re
import select
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import termios
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cloud_door as door
from cloudlanes import NAMED, OWN_BRANCH, matched

LEAKS = Path(__file__).resolve().parents[2] / "kvb-check-leaks" / "scripts" / "leaks.py"
CONFIG = Path.home() / ".claude.json"
CACHE = Path.home() / ".cache"
BRIEF_BYTES = 6144
START_SECONDS = door.STARTING
END_SECONDS = 10
LOCK_SECONDS = 10
NOTE_LINES = 30
NOTE_CHARS = 300
SCREEN = struct.pack("HHHH", 50, 200, 0, 0)
FIELDS = {
    "topic": re.compile(r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*(?<!\.lock)"),
    "branch": re.compile(rf"(?!.*\.lock(?:/|$)){OWN_BRANCH}"),
    "repository": re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"),
    "base": re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_/-]|\.(?!\.))*"),
    "model": re.compile(r"[a-z][a-z0-9.-]*"),
    "effort": re.compile(r"low|medium|high|xhigh|max"),
    "sha256": re.compile(r"[0-9a-f]{64}"),
}
ACCOUNT = re.compile(r"account-[1-9][0-9]*")
SESSION = re.compile(r"https://claude\.ai/code/(?:session|cse)_[A-Za-z0-9]{8,64}(?![A-Za-z0-9_-])")
CODES = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\^_=>78])")
QUESTIONS = (
    ("Upload this repository to Anthropic?", "GitHub is not connected to this Claude account, or the Claude GitHub App is not installed on {repository}; install it at https://github.com/apps/claude, then run this row again"),
    ("Trust this folder?", "Claude does not trust the clone of {repository}; its entry in the Claude configuration got lost, run this row again"),
    ("Branch {base} is not on GitHub", "{repository} has no branch {base} on GitHub"),
)
NOTE = re.compile(r"github|installation|bundle|\[error\]", re.IGNORECASE)
PRIVATE = re.compile(r"(?:gh[a-z]_|github_pat_|sk-ant-|bearer\s+)\S+|[\w.+-]+@[\w.-]+|(?=[A-Za-z_-]*[0-9])[A-Za-z0-9_-]{20,}", re.IGNORECASE)


class Refused(Exception):
    pass


class Failed(Exception):
    pass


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
        pinned one, too long, silent on its branch or like an option.
    """
    if not isinstance(raw, dict) or set(raw) != set(FIELDS):
        raise Refused(f"a lane holds exactly {', '.join(FIELDS)}: {raw!r}")
    for name, pattern in FIELDS.items():
        if not isinstance(raw[name], str) or not pattern.fullmatch(raw[name]):
            raise Refused(f"lane {raw['topic']!r}: {raw[name]!r} is no {name}")
    brief = folder / f"{raw['topic']}.txt"
    held = brief.read_bytes()
    if hashlib.sha256(held).hexdigest() != raw["sha256"]:
        raise Refused(f"{brief} is not the pinned brief")
    if len(held) > BRIEF_BYTES:
        raise Refused(f"{brief} holds {len(held)} bytes, over {BRIEF_BYTES}")
    text = held.decode("utf-8")
    if matched(NAMED, text) != raw["branch"]:
        raise Refused(f"{brief} has no line that begins: Branch {raw['branch']}")
    if text.startswith("-"):
        raise Refused(f"{brief} starts with -, so claude would read it as an option")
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


def round_of(file: Path) -> tuple[Path, str, list[dict[str, str]]]:
    """Returns:
        (folder, account, lanes) of ROUND, every lane checked and every brief
        scanned for secrets.
    """
    raw = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or set(raw) != {"folder", "account", "lanes"} or not isinstance(raw["lanes"], list) or not raw["lanes"]:
        raise Refused(f"{file} holds exactly folder, account and lanes")
    if not isinstance(raw["account"], str) or not ACCOUNT.fullmatch(raw["account"]):
        raise Refused("account is a label such as account-1, never an address")
    folder = Path(raw["folder"])
    lanes = [lane_of(lane, folder) for lane in raw["lanes"]]
    told_apart(lanes)
    scanned(lanes)
    return folder, raw["account"], lanes


@contextlib.contextmanager
def alone(folder: Path) -> Iterator[None]:
    """Holds the round in folder for one run, so no lane gets two sessions.

    Raises:
        Refused: another run holds it.
    """
    with (folder / "round.lock").open("a") as held:
        try:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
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
            root out again.
    """
    with locked(CONFIG):
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        projects = config.setdefault("projects", {})
        if clone is None:
            config["projects"] = {path: held for path, held in projects.items() if not path.startswith(f"{root}/")}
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
        are gone afterwards.
    """
    CACHE.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kvb-cloud-start.", dir=CACHE) as name:
        root = Path(name)
        try:
            yield root
        finally:
            entrust(root, None)


def cloned(root: Path, lane: dict[str, str]) -> Path:
    clone = root / f"{lane['repository']}/{lane['base']}".replace("/", "--")
    if not clone.is_dir():
        argv = ["git", "clone", "--quiet", "--depth", "1", "--filter=blob:none", "--sparse", "--single-branch", "--branch", lane["base"], f"git@github.com:{lane['repository']}.git", str(clone)]
        done = subprocess.run(argv, capture_output=True, text=True, check=False)
        if done.returncode:
            raise Failed(f"{lane['repository']} {lane['base']} was not cloned: {done.stderr.strip()}")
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


def stopped(child: int) -> None:
    """Ends the child, if it still runs, and collects it."""
    for number in (signal.SIGTERM, signal.SIGKILL):
        until = time.monotonic() + END_SECONDS
        while time.monotonic() < until:
            if os.waitpid(child, os.WNOHANG)[0]:
                return
            with contextlib.suppress(ProcessLookupError):
                os.kill(child, number)
            time.sleep(0.1)


def public(line: str) -> str:
    """Returns:
        The start of line, without tokens, ids and addresses.
    """
    return PRIVATE.sub("<hidden>", line)[:NOTE_CHARS]


def notes_of(debug: Path) -> str:
    """Returns:
        The last lines of Claude's debug file on GitHub, the upload and
        errors, as public() shows them.
    """
    lines = debug.read_text(encoding="utf-8", errors="replace").splitlines() if debug.is_file() else []
    return "".join(f"{public(line)}\n" for line in [line for line in lines if NOTE.search(line)][-NOTE_LINES:])


def ending_of(said: str) -> str:
    """Args:
        said: what the terminal showed until claude ended by itself.

    Returns:
        The reason of a start that ended without a session address.
    """
    lines = [line for text in CODES.sub(" ", said).splitlines() if (line := " ".join(text.split()))]
    return f"claude ended without a session address: {public(lines[-1])}" if lines else "claude ended without a session address, it printed nothing"


def spawned(argv: list[str], clone: Path) -> tuple[int, int]:
    """Returns:
        (process, terminal) of argv, which runs in clone on a terminal of its own.
    """
    child, terminal = pty.fork()
    if not child:
        try:
            os.chdir(clone)
            os.execv(argv[0], argv)
        finally:
            os._exit(127)
    return child, terminal


def watched(args: argparse.Namespace, lane: dict[str, str], clone: Path, debug: Path, log: Path) -> tuple[str, bool]:
    """Starts claude --cloud for lane in clone and appends what it shows to log.

    Returns:
        (what it showed, whether it ended by itself) once it did, asked one
        of QUESTIONS or ran out of time; after a session address it gets
        END_SECONDS to end by itself.
    """
    child, terminal = spawned([args.claude, "--model", lane["model"], "--effort", lane["effort"], "--debug-file", str(debug), "--cloud", lane["text"]], clone)
    said, ended, decoder = "", False, codecs.getincrementaldecoder("utf-8")(errors="replace")
    until = time.monotonic() + args.seconds
    try:
        fcntl.ioctl(terminal, termios.TIOCSWINSZ, SCREEN)
        with log.open("ab") as kept:
            while (left := until - time.monotonic()) > 0 and not question_in(said, lane):
                if not select.select([terminal], [], [], min(left, 1))[0]:
                    continue
                try:
                    chunk = os.read(terminal, 65536)
                except OSError:
                    ended = True
                    break
                kept.write(chunk)
                kept.flush()
                said += decoder.decode(chunk)
                if SESSION.search(said):
                    until = min(until, time.monotonic() + END_SECONDS)
    finally:
        stopped(child)
        os.close(terminal)
    return said, ended


def start(lane: dict[str, str], root: Path, log: Path, args: argparse.Namespace) -> str:
    """Returns:
        The address of the lane's new session.

    Raises:
        Failed: it got none; notes_of() and the reason end its log.
    """
    debug = root / f"{lane['topic']}.debug"
    try:
        said, ended = watched(args, lane, cloned(root, lane), debug, log)
        found = SESSION.search(said)
        if found:
            return found.group(0)
        raise Failed(question_in(said, lane) or (ending_of(said) if ended else f"no session address within {args.seconds:g} s"))
    except Failed as error:
        with log.open("a", encoding="utf-8") as kept:
            kept.write(f"\n{notes_of(debug)}failed: {error}\n")
        raise


def turned_away(home: Path, topic: str) -> str:
    """Returns:
        Why the door has no place for the lane, "" once it holds one.
    """
    try:
        door.enter(home, topic)
    except door.Closed as error:
        return str(error)
    return ""


def run(folder: Path, account: str, lanes: list[dict[str, str]], args: argparse.Namespace) -> int:
    """Returns:
        How many lanes have no session.

    Raises:
        Refused: another run of the round is going on.
    """
    logs = folder / "logs"
    logs.mkdir(exist_ok=True)
    missing, held, home = 0, {}, door.home()
    with alone(folder), clones() as root:
        for lane in lanes:
            log, name, repository = logs / f"{lane['topic']}.log", lane["branch"], lane["repository"]
            earlier = SESSION.search(log.read_text(encoding="utf-8", errors="replace")) if log.is_file() else None
            if earlier:
                print(f"lane {name}: {earlier.group(0)}, started before", flush=True)
                continue
            if repository in held:
                missing += 1
                print(f"lane {name}: not started, {repository} fails since lane {held[repository]}", file=sys.stderr, flush=True)
                continue
            if reason := turned_away(home, lane["topic"]):
                missing += 1
                print(f"lane {name}: not started: {reason}", file=sys.stderr, flush=True)
                continue
            begun = datetime.now(UTC).isoformat(sep=" ", timespec="seconds")
            log.write_text(f'Script started on {begun} [ACCOUNT="{account}" MODEL="{lane["model"]}" EFFORT="{lane["effort"]}"]\n', encoding="utf-8")
            try:
                print(f"lane {name}: {start(lane, root, log, args)}", flush=True)
            except Failed as error:
                door.leave(home, lane["topic"])
                missing, held[repository] = missing + 1, name
                print(f"lane {name}: not started: {error}; see {log}", file=sys.stderr, flush=True)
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
    parser.add_argument("--seconds", type=float, default=START_SECONDS)  # nocheck: clean.default-value -- how long one start may take, as documented
    args = parser.parse_args(argv)
    if [args.round is not None, args.claude is not None] != [args.step is None] * 2:
        parser.error("give ROUND with --claude, or --step alone")
    if args.step:
        return opened(args.step)
    signal.signal(signal.SIGTERM, lambda number, _: sys.exit(128 + number))
    try:
        args.claude, planned = program_of(args.claude), round_of(args.round)
    except (OSError, ValueError, Refused) as error:
        print(f"cloud_round: refused: {error}", file=sys.stderr)
        return 2
    try:
        return 1 if run(*planned, args) else 0
    except Refused as error:
        print(f"cloud_round: refused: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError, Failed) as error:
        print(f"cloud_round: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
