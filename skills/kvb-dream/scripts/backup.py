#!/usr/bin/env python3
"""Args:
    run: copy the agents' notes to every target that is due, check each copy
        once a week.
    set --hours N --daily N --weekly N --monthly N [--paused]
        [--target TARGET ...]: how often, how many states stay, and where to;
        a target that cannot be written is refused with the reason. TARGET is
        a folder of this machine or of a mounted disk, or a folder of a
        server as sftp:user@host:/folder. restic writes the copies, encrypted
        before they leave: neither text nor names can be read there. set
        makes the key once and stores it in the keyring; `secret-tool lookup
        application kvb-memory-copy` prints it for the operator's password
        safe.

Returns:
    What is copied is the newest state of history.py without the notes the
    leak check names, and the circles and releases of circles.py. set writes
    memory-backup.json into the durable council root, run memory-copy.json:
    per target {"copied", "commit", "added", "away", "checked", "tried",
    "problem"}. away is why the target could not be reached, which is no
    fault; problem is what the last check found.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import functools
import importlib.util
import json
import os
import random
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from collections.abc import Set as AbstractSet

HISTORY = Path(__file__).resolve().parent / "history.py"
SETTINGS = "memory-backup.json"
STATUS = "memory-copy.json"
LEDGERS = ("memory-circles.json", "memory-releases.json", "memory-circle-order.json")
LOCK = "memory-copy.lock"
STAGE = "memory-copy"
CACHE = "memory-copy-cache"
KEY = ("application", "kvb-memory-copy")
LABEL = "Key of the copies of the agents' notes"
LOOKUP = " ".join(("secret-tool", "lookup", *KEY))
HOST = "agents-notes"
REMOTE = "sftp:"
KEPT = ("daily", "weekly", "monthly")
HOUR = 3600
WEEK = 7 * 24 * HOUR
ANSWER = 30.0
PASSED_ON = ("PATH", "HOME", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "SSH_AUTH_SOCK")
TELLING = 300


def loaded_history() -> object:
    spec = importlib.util.spec_from_file_location("kvb_backup_history", HISTORY)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def environment() -> dict[str, str]:
    """Returns:
        What restic and the keyring need of this process's environment; the
        hub's runner passes no session bus, so its place is the usual one.
    """
    runtime = f"/run/user/{os.getuid()}"
    usual = {"XDG_RUNTIME_DIR": runtime, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={runtime}/bus", "LC_ALL": "C.UTF-8"}
    return usual | {name: os.environ[name] for name in PASSED_ON if name in os.environ}


def told(output: bytes) -> str:
    """Returns:
        The last line a program said, at most TELLING characters.
    """
    lines = [line.strip() for line in output.decode(errors="replace").splitlines() if line.strip()]
    return lines[-1][:TELLING] if lines else "it said nothing"


class Silent(ChildProcessError):
    """restic gave no answer in time; what a target that is not there says."""


class Copies:
    """Args:
        history: history.History of the notes to copy.
        now: the current time in seconds.
    """

    def __init__(self, history: object, now: int) -> None:
        self.history, self.now = history, now
        self.folder = history.folder

    def restic(self, target: str, *args: str, limit: float | None = None) -> bytes:
        """Args:
            limit: seconds until restic and what it started are killed, None
                to let a long copy run.

        Returns:
            What restic prints for a target.

        Raises:
            ChildProcessError: with the last line it said.
            Silent: it gave no answer within limit.
        """
        env = environment() | {"RESTIC_PASSWORD_COMMAND": LOOKUP, "RESTIC_CACHE_DIR": str(self.folder / CACHE)}
        stage = self.folder / STAGE
        stage.mkdir(mode=0o700, exist_ok=True)
        with subprocess.Popen(["restic", "--repo", target, *args], cwd=stage, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True) as process:
            try:
                printed, said = process.communicate(timeout=limit)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                raise Silent(f"no answer within {limit:.0f} seconds") from None
        if process.returncode:
            raise ChildProcessError(told(said))
        return printed

    def key(self, made: bool) -> None:
        """Args:
            made: whether a target was set before; its copies can only be
                read with the key made then, so no new one takes its place.
        """
        found = subprocess.run(LOOKUP.split(), env=environment(), stdin=subprocess.DEVNULL, capture_output=True, check=False)
        if found.returncode == 0 and found.stdout.strip():
            return
        if made:
            raise ChildProcessError(f"the keyring does not give the key of the copies: {told(found.stderr)}")
        stored = subprocess.run(["secret-tool", "store", f"--label={LABEL}", *KEY], env=environment(), input=secrets.token_urlsafe(32).encode(), capture_output=True, check=False)
        if stored.returncode:
            raise ChildProcessError(f"the keyring does not take the key: {told(stored.stderr)}")

    def opened(self, target: str) -> None:
        """Args:
            target: a new target; a folder that holds copies of this key
                already is taken as it is, else the copies start there.
        """
        if not target.startswith(REMOTE) and not Path(target).parent.is_dir():
            raise ChildProcessError(f"{Path(target).parent} does not exist; is the disk mounted?")
        if not target.startswith(REMOTE) and Path(target).exists() and not Path(target).is_dir():
            raise ChildProcessError(f"{target} is not a directory; name a folder")
        try:
            self.restic(target, "cat", "config", limit=ANSWER)
        except Silent:
            raise
        except ChildProcessError:
            self.restic(target, "init", limit=ANSWER)

    def set(self, wanted: dict) -> None:
        """Args:
            wanted: {"targets": [...], "hours", "daily", "weekly", "monthly",
                "paused"}; nothing is stored when one target is refused.
        """
        stored = self.history.read(SETTINGS)
        since = {row["target"]: row["since"] for row in stored.get("targets", ())}
        if wanted["targets"]:
            self.key(bool(stored.get("key")))
        for target in wanted["targets"]:
            try:
                if target not in since:
                    self.opened(target)
            except ChildProcessError as error:
                raise ChildProcessError(f"{target} cannot be written: {error}") from None
        since = dict.fromkeys(wanted["targets"], self.now) | since
        targets = [{"target": target, "since": since[target]} for target in wanted["targets"]]
        self.history.keep(SETTINGS, {**wanted, "targets": targets, "key": bool(stored.get("key") or targets)})

    def stage(self) -> str:
        """Returns:
            The commit whose notes the stage folder holds now, those with a
            finding of the leak check left out: what was checked is what is
            copied. An unchanged note is not written again. The LEDGERS that
            exist lie beside the notes.
        """
        commit, stage = self.history.head(), self.folder / STAGE
        notes = self.history.tree(commit)
        ledgers = {name: (self.folder / name).read_bytes() for name in LEDGERS if (self.folder / name).is_file()}
        self.swept(notes.keys() | ledgers.keys())
        for name, data in ledgers.items():
            stage.mkdir(parents=True, exist_ok=True)
            (stage / name).write_bytes(data)
        for note, data in self.history.contents(notes):
            path = stage / note
            if self.history.held(note, data):
                path.unlink(missing_ok=True)
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.is_file() or path.read_bytes() != data:
                path.write_bytes(data)
        return commit

    def swept(self, notes: AbstractSet[str]) -> None:
        """Args:
            notes: the notes and ledgers that may stay in the stage folder; every other
                file goes, and every folder left empty.
        """
        stage = self.folder / STAGE
        for path in [path for path in stage.rglob("*") if not path.is_dir()]:
            if str(path.relative_to(stage)) not in notes:
                path.unlink()
        for folder in sorted((path for path in stage.rglob("*") if path.is_dir()), reverse=True):
            with contextlib.suppress(OSError):
                folder.rmdir()

    def copy(self, target: str, kept: dict[str, int], commit: str) -> dict:
        """Args:
            target: the target.
            kept: how many states stay per KEPT.
            commit: what stage() returned.

        Returns:
            What the status row of the target says after it.
        """
        printed = self.restic(target, "backup", "--json", "--host", HOST, "--tag", commit, ".")
        try:
            added = json.loads(printed.splitlines()[-1])["data_added"]
        except (LookupError, TypeError, ValueError):
            raise ChildProcessError("restic gave no summary of the copy; bring restic up to date") from None
        self.restic(target, "forget", "--host", HOST, "--group-by", "host", "--prune", *(part for name in KEPT for part in (f"--keep-{name}", str(kept[name]))))
        return {"copied": self.now, "commit": commit, "added": added, "away": ""}

    def problem(self, target: str) -> str:
        """Returns:
            What is wrong with the copies in the target, "" when every byte
            is as it was written and one note brought back equals the one in
            the history, which holds none of the LEDGERS.
        """
        try:
            self.restic(target, "check", "--read-data")
            newest = json.loads(self.restic(target, "snapshots", "--json", "--host", HOST, "latest"))[-1]
            rows = [json.loads(line) for line in self.restic(target, "ls", "--json", newest["id"]).splitlines()]
            notes = [note for row in rows if row.get("type") == "file" and (note := row["path"].removeprefix("/")) not in LEDGERS]
            if not notes:
                return ""
            note = random.choice(notes)
            if self.restic(target, "dump", newest["id"], f"/{note}") != self.history.text(newest["tags"][0], note):
                return f"{note} came back changed"
        except (OSError, LookupError, ValueError) as error:
            return f"the check failed: {error}"
        return ""

    def gone(self, target: str) -> str:
        """Returns:
            Why the target cannot be reached now, "" while it answers.
        """
        try:
            self.restic(target, "cat", "config", limit=ANSWER)
        except OSError as error:
            return str(error)
        return ""

    def over(self, row: dict, key: str, pause: int) -> bool:
        return key not in row or self.now - row[key] >= pause

    def served(self, target: str, row: dict, settings: dict, stage: Callable[[], str]) -> dict:
        """Args:
            target: the target.
            row: its status row.
            settings: the stored settings.
            stage: stage(), which every target of a round shares.

        Returns:
            What changes in the row by the copy and the check that are due; a
            check that fails while the target is gone says nothing of its
            copies and is due again at the next run.
        """
        pause, found = settings["hours"] * HOUR, {}
        copying = self.over(row, "copied", pause)
        checking = self.over(row, "tried", pause if row.get("problem") else WEEK)
        if not copying and not checking:
            return found
        try:
            self.restic(target, "unlock", limit=ANSWER)
            if copying:
                found = self.copy(target, settings, stage())
        except OSError as error:
            return {"away": str(error)}
        if checking:
            problem = self.problem(target)
            if problem and (away := self.gone(target)):
                return found | {"away": away}
            found |= {"tried": self.now, "problem": problem, **({} if problem else {"checked": self.now})}
        return found

    def run(self) -> None:
        """Returns:
            Nothing; every target whose interval is over has its copy, and
            every copy whose check is a week old is checked, one that failed
            at the next interval.
        """
        settings, rows = self.history.read(SETTINGS), self.history.read(STATUS)
        if not settings or settings["paused"]:
            return
        rows = {row["target"]: rows.get(row["target"], {}) for row in settings["targets"]}
        stage = functools.cache(self.stage)
        for target, row in rows.items():
            row |= self.served(target, row, settings, stage)
            self.history.keep(STATUS, rows)
        self.history.keep(STATUS, rows)


def count(text: str) -> int:
    value = int(text)
    if not 1 <= value <= 1000:
        raise argparse.ArgumentTypeError("a number from 1 to 1000")
    return value


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Copy the agents' notes, encrypted, to a folder outside this machine.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    wanted = commands.add_parser("set")
    for name in ("hours", *KEPT):
        wanted.add_argument(f"--{name}", type=count, required=True)
    wanted.add_argument("--paused", action="store_true")
    wanted.add_argument("--target", action="append", default=[], dest="targets")
    args = vars(parser.parse_args(argv))
    module = loaded_history()
    history = module.History(Path.home(), module.loaded(module.ORGANIZE / "councilroot.py").durable())
    history.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    copies = Copies(history, int(time.time()))
    try:
        if args.pop("command") == "set":
            copies.set(args)
        else:
            with (history.folder / LOCK).open("w", encoding="utf-8") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                copies.run()
    except FileNotFoundError as error:
        print(f"backup: {error.filename} is not installed; install it and run the command again", file=sys.stderr)
        return 2
    except (ChildProcessError, LookupError) as error:
        print(f"backup: {error}; put that right and run the command again", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
