#!/usr/bin/env python3
"""Args:
    file PATH --agent NAME [--session ID]: the notes that fit a file.
    text TEXT --agent NAME [--session ID]: those that fit a task.
    used NOTE --agent NAME: NAME used that note.
    mark NOTE --agent NAME [--level agent|circle] [--circle ID]
        [--applies TAGS] [--script PATH] [--evidence TEXT]: write the note's
        fields: NAME stands behind it now. TAGS are brief.py's applies: tags,
        such as path:src/app.py.
    show NOTE: the text of it that was released.
    page --agent NAME: ten lines on its circles.
    hook: the same as a hook of an agent runtime: reads a PreToolUse or
        SessionStart event on standard input and answers as Claude Code
        expects.

Returns:
    At most five notes, the best first, each with its level, its author and
    its date; with --session no note twice unless its text changed. A note
    whose file changed after it was written is marked. Every note is a hint
    of the agent it names: no order, no approval and no right. Until
    circles.py handing is on, which the operator signs in the hub, hook does
    nothing and file, text, page and show refuse. Exit 0 when done, also
    without a fitting note; 2 with the reason.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

HERE = Path(__file__).resolve().parent
TAGS = HERE.parents[1] / "kvb-org-parallel" / "scripts" / "tags.py"
RASCI = "rasci.json"
MOST = 5
SHORTEST = 4
WORDS = 24
HANDED = "memory-handed"
HANDED_DAYS = 14
SESSION = re.compile(r"[A-Za-z0-9_-]{1,128}")
OWNED = re.compile(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/*$")
WORD = re.compile(r"[^\W_]+")
GIT_SECONDS = 1.0
QUIET = ("core.fsmonitor=false", f"core.hooksPath={os.devnull}", "log.showSignature=false")
PATH_KEYS = ("file_path", "notebook_path")
READ_TOOL = "Read"
HEADER = "Notes of other agents on {}. {}"
CHECK = "to be checked: {} changed on {}, after this note"
DAY = "%Y-%m-%d"
NOT_COUNTED = "hand: what this session got is not kept: {}"
NOT_USED = "the use is not kept: {}; the hook counts it when the agent reads the note, or call it outside of the sandbox"
NOT_RELEASED = "{} is not released to the repository you stand in"
NOT_YOURS = "{} is a note of another agent and not for you to mark"
NOT_NARROWER = "{} was not written by you first, so you cannot take it from agents that see it; ask its author or the operator"
NO_TRUST = "no folder of PATH is safe from other programs, so no git is started"
HANDS_OUT = ("file", "text", "page", "show")
SWITCHED_OFF = "handing out notes is switched off until the operator signs its switch on Controls › Circles of the hub"
NO_CIRCLE = "--level circle needs --circle, {} names none"
FAILURES = (OSError, LookupError, ValueError, ChildProcessError, sqlite3.Error)


def sibling(path: Path) -> ModuleType:
    if "kvb_dream_noteindex" not in sys.modules:
        spec = importlib.util.spec_from_file_location("kvb_dream_noteindex", HERE / "noteindex.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return sys.modules["kvb_dream_noteindex"].loaded(path)


def day(at: float) -> str:
    return time.strftime(DAY, time.gmtime(at))


def told(about: str, lines: list[str]) -> list[str]:
    """Returns:
        The lines below a head that says what they are about and that they
        allow nothing, none without a line.
    """
    page = sibling(HERE / "circlepage.py")
    return [HEADER.format(page.short(about), page.HINT), *lines] if lines else []


class Place:
    """Args:
        path: a file an agent opens, or a folder it works in.
    """

    def __init__(self, path: Path) -> None:
        there = Path(path)
        self.path = there.resolve() if there.is_dir() else there.parent.resolve() / there.name
        folder = self.path if self.path.is_dir() else self.path.parent
        while not folder.is_dir():
            folder = folder.parent
        self.top = Path(self.git(folder, "rev-parse", "--show-toplevel") or folder)
        hit = OWNED.search(self.git(folder, "config", "--get", "remote.origin.url"))
        self.repository = hit.group(1) if hit else ""
        self.file = self.path.relative_to(self.top).as_posix() if self.path.is_relative_to(self.top) else self.path.name

    @staticmethod
    def git(folder: Path, *args: str) -> str:
        """Returns:
            What git prints, "" when it fails or takes longer than
            GIT_SECONDS. No program the configuration of that repository
            names is started: the commands used run no filter, no transport
            is allowed, and the options switch the others off.
        """
        env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")} | {"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "", "GIT_OPTIONAL_LOCKS": "0"}
        options = [part for name in QUIET for part in ("-c", name)]
        try:
            done = subprocess.run(["git", *options, "-C", str(folder), *args], env=env, capture_output=True, text=True, timeout=GIT_SECONDS, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return done.stdout.strip() if done.returncode == 0 else ""

    def changed(self) -> float:
        """Returns:
            When the file changed last: its newest commit, its time on the
            disk when its bytes differ from that one or git does not answer
            in time, 0 for a file that does not exist. A file that a filter
            or a rule for line ends of the repository changes on its way to
            the disk differs; the filter is not started to find out.
        """
        if not self.path.is_file():
            return 0
        committed = self.git(self.top, "log", "-1", "--format=%ct", "--", self.file)
        blob = self.git(self.top, "rev-parse", f"HEAD:{self.file}")
        if committed and blob and blob == self.git(self.top, "hash-object", "--no-filters", "--", self.file):
            return float(committed)
        return self.path.stat().st_mtime


def file_query(place: Place) -> str:
    """Returns:
        The FTS5 query for a note that names the file and, for a file in a
        folder, one of the folders or the repository beside it; "" for a
        name without a word.
    """
    name = " ".join(WORD.findall(Path(place.file).stem))
    around = sorted({word for part in (*Path(place.file).parent.parts, place.repository.partition("/")[2]) for word in [" ".join(WORD.findall(part))] if word})
    beside = " OR ".join(f'"{word}"' for word in around)
    return f'"{name}"' + (f" AND ({beside})" if beside else "") if name else ""


def text_query(text: str) -> str:
    words = sorted({word.lower() for word in WORD.findall(text) if len(word) >= SHORTEST}, key=lambda word: (-len(word), word))[:WORDS]
    return " OR ".join(f'"{word}"' for word in words)


class Desk:
    """Args:
        home: the home whose notes count.
        agent: the name of the agent that asks.
        repository: owner/name of the repository it works in, "" for none.
    """

    def __init__(self, home: Path, agent: str, repository: str) -> None:
        circles, history = sibling(HERE / "circles.py"), sibling(HERE / "history.py")
        self.levels, self.council = sibling(HERE / "levels.py"), history.loaded(history.ORGANIZE / "councilroot.py")
        self.history = history.History(home, self.council.durable())
        self.ledger = circles.Ledger(self.history)
        self.folded = sibling(sys.modules["kvb_dream_noteindex"].RADIO_ACL).folded
        self.agent = agent
        self.circles = self.ledger.circles()
        self.reader = self.levels.Reader(self.folded(agent), self.levels.circles_of(self.circles, agent, self.folded), repository)

    def index(self) -> object:
        """Returns:
            The refreshed index of the durable council root; one for this
            process alone where that folder cannot be written.
        """
        noteindex = sys.modules["kvb_dream_noteindex"]
        try:
            self.history.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            index = noteindex.Index(self.ledger, str(self.history.folder / noteindex.FILE))
        except (OSError, sqlite3.OperationalError):
            index = noteindex.Index(self.ledger, ":memory:")
        index.refresh()
        return index

    def level(self, row: object) -> str:
        if row.release is not None:
            return self.levels.released_to(row.release, self.reader.repository)
        return self.levels.seen_as(row.head, self.folded(row.author), self.reader)

    def visible(self, rows: Iterator[object]) -> Iterator[tuple[object, str]]:
        """Args:
            rows: texts, the best first.

        Yields:
            Per note its first text the agent may see, with the level by
            which it does.
        """
        seen = set()
        for row in rows:
            level = "" if row.note in seen else self.level(row)
            if level:
                seen.add(row.note)
                yield row, level

    def for_file(self, index: object, place: Place) -> list[tuple[object, str, bool]]:
        """Returns:
            The texts that fit a file, those that name it in applies: before
            those that name its folder and those that only speak of it, each
            with its level and whether applies: names the file.
        """
        tags = sibling(TAGS)
        ranked = [(tags.rank(tags.tags_of(row.head["applies"]), place.repository, [place.file]), row) for row in index.tagged()]
        by_tag = [row for rank, row in sorted(((rank, row) for rank, row in ranked if rank), key=lambda pair: -pair[0])]
        named = {(row.note, row.blob) for rank, row in ranked if rank == tags.RANK["path"]}
        query = file_query(place)
        rows = [*by_tag, *(index.matching(query) if query else ())]
        return [(row, level, (row.note, row.blob) in named) for row, level in self.visible(iter(rows))]

    def for_text(self, index: object, text: str) -> list[tuple[object, str, bool]]:
        query = text_query(text)
        return [(row, level, False) for row, level in self.visible(index.matching(query))] if query else []

    def line(self, row: object, level: str, warning: str) -> str:
        short = sibling(HERE / "circlepage.py").short
        circle = self.circles.get(row.head.get("circle", ""), {}).get("name", "")
        where = f"circle {short(circle)}" if level == self.levels.CIRCLE and circle else level
        name = short(row.head.get("name", "") or Path(row.note).stem)
        said = short(row.head.get("description", ""))
        place = f"hand.py show {row.note}" if row.release and self.differs(row) else f"~/{row.note}"
        return f"- [{where} · {short(row.author)} · {day(row.written)}] {name}{f': {said}' if said else ''} ({place})" + (f" [{warning}]" if warning else "")

    def differs(self, row: object) -> bool:
        with contextlib.suppress(OSError):
            return sibling(HERE / "history.py").blob_of((self.history.home / row.note).read_bytes()) != row.blob
        return True

    @contextlib.contextmanager
    def kept(self, name: str) -> Iterator[dict]:
        """Args:
            name: a JSON file of the durable council root.

        Yields:
            What it holds, written back when it changed, while no other
            process changes it.
        """
        path = self.history.folder / name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path.with_suffix(".lock").open("w", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            held = self.history.read(name)
            before = json.dumps(held, sort_keys=True)
            yield held
            if json.dumps(held, sort_keys=True) != before:
                sibling(HERE / "notefiles.py").write_state(path, held)

    def unseen(self, found: list[tuple[object, str, bool]], session: str) -> list[tuple[object, str, bool]]:
        """Args:
            found: the texts that fit, the best first.
            session: whose agent gets them, "" for one that keeps no count.

        Returns:
            The first MOST of them this session did not get yet, noted as
            handed out; the first MOST, said on stderr, where the durable
            council root cannot be written, as in a sandbox.
        """
        if not session:
            return found[:MOST]
        if not SESSION.fullmatch(session):
            raise ValueError(f"{session!r} is no session id")
        name = f"{HANDED}/{session}.json"
        try:
            if not (self.history.folder / name).is_file():
                self.expire()
            with self.kept(name) as handed:
                new = [one for one in found if handed.get(one[0].note) != one[0].blob][:MOST]
                handed.update({row.note: row.blob for row, _, _ in new})
        except OSError as error:
            print(NOT_COUNTED.format(error), file=sys.stderr)
            return found[:MOST]
        return new

    def expire(self) -> None:
        oldest = time.time() - HANDED_DAYS * 24 * 3600
        for path in (self.history.folder / HANDED).glob("*"):
            with contextlib.suppress(OSError):
                if path.stat().st_mtime < oldest:
                    path.unlink()

    def file(self, path: Path, session: str) -> list[str]:
        """Returns:
            The lines on a file, none without a note that fits.
        """
        place = Place(path)
        found = self.unseen(self.for_file(self.index(), place), session)
        changed = place.changed() if any(about for _, _, about in found) else 0
        lines = [self.line(row, level, CHECK.format(sibling(HERE / "circlepage.py").short(place.file), day(changed)) if about and changed > row.written else "") for row, level, about in found]
        return told(place.file, lines)

    def text(self, text: str, session: str) -> list[str]:
        lines = [self.line(row, level, "") for row, level, _ in self.unseen(self.for_text(self.index(), text), session)]
        return told("this task", lines)

    def used(self, note: str) -> None:
        """Returns:
            Nothing; the note counts as used by the agent, once per text.

        Raises:
            PermissionError: the durable council root cannot be written, as
                in a sandbox.
        """
        blob = sibling(HERE / "history.py").blob_of((self.history.home / note).read_bytes())
        try:
            with self.kept(sys.modules["kvb_dream_noteindex"].USES) as uses:
                mine = uses.setdefault(note, {})
                if mine.get(self.reader.agent, {}).get("blob") != blob:
                    mine[self.reader.agent] = {"name": self.agent, "at": int(time.time()), "blob": blob}
        except OSError as error:
            raise PermissionError(NOT_USED.format(error)) from None

    def show(self, note: str) -> str:
        """Returns:
            The text of the note that was released, whatever it says by now.

        Raises:
            LookupError: the note is not released to the repository of the
                desk.
        """
        release = self.ledger.releases().get(note)
        if not self.levels.released_to(release, self.reader.repository):
            raise LookupError(NOT_RELEASED.format(note))
        return release["text"]

    def join(self, head: dict[str, str]) -> None:
        if self.levels.claimed(head) == self.levels.CIRCLE and head["circle"] not in self.reader.circles:
            raise LookupError(f"{self.agent} is in no circle {head['circle']}")

    def mark(self, note: str, given: dict[str, str]) -> None:
        """Args:
            note: a note's path below the home.
            given: the fields to write, by their names in notehead.WRITABLE.

        Raises:
            LookupError: the agent may not see the note, is not in the circle
                it goes to, names none for that level or takes the note of
                another agent from those that see it; or it changed just now.
        """
        if any(not self.level(row) for row in self.index().attributed(note)):
            raise LookupError(NOT_YOURS.format(note))
        heads, history = sibling(HERE / "notehead.py"), sibling(HERE / "history.py")
        nofollow = history.loaded(history.ORGANIZE / "nofollow.py")
        before = nofollow.read_text(self.history.home, self.history.home / note)
        text = heads.written(before, {**given, heads.BY: self.agent, heads.AT: day(time.time())})
        head = heads.fields(text)
        if head.get(heads.LEVEL) == self.levels.CIRCLE and not head.get(heads.CIRCLE):
            raise LookupError(NO_CIRCLE.format(note))
        if given.keys() & {heads.LEVEL, heads.CIRCLE}:
            self.join(head)
        first = sys.modules["kvb_dream_noteindex"].first_writer(self.history, note)
        if first and self.folded(first) != self.reader.agent and self.levels.narrowed(heads.fields(before), head):
            raise LookupError(NOT_NARROWER.format(note))
        sibling(HERE / "notefiles.py").rewrite(nofollow, self.history.home, note, (before, text), history.NOTE_MODE)

    def page(self) -> list[str]:
        """Returns:
            circlepage.lines() of the circles the agent is in.
        """
        pages, council = sibling(HERE / "circlepage.py"), sibling(HERE / "history.py")
        claims = council.loaded(council.ORGANIZE / "council.py").claims()
        try:
            register = json.loads((self.council.root() / RASCI).read_text(encoding="utf-8"))
        except FileNotFoundError:
            register = {}
        rows, found = list(self.index().all()), []
        for circle in sorted(self.reader.circles):
            names = self.levels.reach(self.circles, circle)
            found.append({"name": self.circles[circle]["name"], "agents": names, "tasks": pages.tasks_of(names, register, claims, self.folded), **pages.shared(circle, rows)})
        return pages.lines(found)


def session_name(session: str) -> str:
    """Returns:
        The name of the agent that runs in a session of this laptop, the id
        for one without a name.
    """
    history = sibling(HERE / "history.py")
    return history.loaded(history.ORGANIZE / "council.py").live_sessions().get(session) or session


def answer(event: dict) -> str:
    """Args:
        event: a PreToolUse or SessionStart event.

    Returns:
        What the agent reads, "" for nothing. An agent that reads a note
        itself has used it.
    """
    session, given = event["session_id"], event.get("tool_input") or {}
    folder = Path(event["cwd"])
    if event["hook_event_name"] == "SessionStart":
        return "\n".join(Desk(Path.home(), session_name(session), Place(folder).repository).page())
    path = next((given[key] for key in PATH_KEYS if isinstance(given.get(key), str)), "")
    if not path:
        return ""
    desk = Desk(Path.home(), session_name(session), Place(folder / path).repository)
    try:
        note = desk.history.note(folder / path)
    except LookupError:
        return "\n".join(desk.file(folder / path, session))
    if event.get("tool_name") == READ_TOOL and (desk.history.home / note).is_file():
        desk.used(note)
    return ""


def handing() -> bool:
    circles, history = sibling(HERE / "circles.py"), sibling(HERE / "history.py")
    return circles.Ledger(history.History(Path.home(), history.loaded(history.ORGANIZE / "councilroot.py").durable())).handing()


def hook() -> int:
    if not handing():
        return 0
    history = sibling(HERE / "history.py")
    hookpath = history.loaded(history.ORGANIZE / "parts" / "hookpath.py")
    trusted = hookpath.trusted(os.environ["PATH"])
    if trusted == hookpath.NOWHERE:
        raise LookupError(NO_TRUST)
    os.environ["PATH"] = trusted
    event = json.load(sys.stdin)
    text = answer(event)
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event["hook_event_name"], "additionalContext": text}}))
    return 0


def parsed(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hand an agent the notes it needs now.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, what in (("file", "path"), ("text", "text"), ("used", "note"), ("mark", "note"), ("show", "note"), ("page", ""), ("hook", "")):
        command = commands.add_parser(name)
        if what:
            command.add_argument(what)
        if name == "show":
            command.set_defaults(agent="")
        elif name != "hook":
            command.add_argument("--agent", required=True)
        if name in {"file", "text"}:
            command.add_argument("--session", default="")
    mark = commands.choices["mark"]
    mark.add_argument("--level", choices=("agent", "circle"))
    for field in ("circle", "applies", "script", "evidence"):
        mark.add_argument(f"--{field}")
    return parser.parse_args(argv)


def carried_out(args: argparse.Namespace) -> list[str]:
    desk = Desk(Path.home(), args.agent, Place(Path(args.path if args.command == "file" else ".")).repository)
    if args.command == "file":
        return desk.file(Path(args.path), args.session)
    if args.command == "text":
        return desk.text(args.text, args.session)
    if args.command == "page":
        return desk.page()
    note = desk.history.note(Path(args.note))
    if args.command == "used":
        desk.used(note)
        return [f"{note} counts as used by {args.agent}"]
    if args.command == "show":
        return [desk.show(note)]
    desk.mark(note, {name: value for name in ("level", "circle", "applies", "script", "evidence") if (value := getattr(args, name)) is not None})
    return [f"{note} is marked by {args.agent}"]


def main(argv: list[str]) -> int:
    args = parsed(argv)
    try:
        if args.command == "hook":
            return hook()
        if args.command in HANDS_OUT and not handing():
            raise LookupError(SWITCHED_OFF)
        lines = carried_out(args)
    except FAILURES as error:
        print(f"hand: {error}; put that right and run hand.py again", file=sys.stderr)
        return 2 if args.command != "hook" else 1
    if lines:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
