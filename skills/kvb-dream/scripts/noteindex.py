from __future__ import annotations

import contextlib
import functools
import importlib.util
import itertools
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Iterator
    from types import ModuleType

HERE = Path(__file__).resolve().parent
RADIO_ACL = HERE.parents[1] / "kvb-org-radio" / "scripts" / "acl.py"
FILE = "memory-index.sqlite3"
CONTENTS = "MEMORY.md"
SUFFIX = ".md"
WAIT = 0.2
HEAD, RULES = "head", "rules"
UNKNOWN = "unknown"
HIDDEN = "withheld by the leak check"
USES = "memory-uses.json"
SQL = HERE.parent / "sql"


@functools.cache
def loaded(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"kvb_dream_{path.parent.parent.name}_{path.stem}".replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Text(NamedTuple):
    """Args:
        stamp: what says whether the index holds this text already.
        written: when it was written, in epoch seconds.
        data: its bytes.
    """

    stamp: str
    written: float
    data: bytes


class Row(NamedTuple):
    """Args:
        note: the path of the note below the home.
        release: the ledger row of the released text this is, None for the
            text that lies in the note now.
        blob: the text's id in the history.
        written: when it was written, in epoch seconds.
        head: head_of() it.
        author: who wrote it: the history's agent for exactly this text, else
            the by: of its head, UNKNOWN without one.
        commit: the commit of the history that brought exactly this text, ""
            while there is none.
    """

    note: str
    release: dict | None
    blob: str
    written: float
    head: dict[str, str]
    author: str
    commit: str


def author_of(agent: str | None, head: dict[str, str]) -> str:
    """Args:
        agent: whom the history names for a text, None while it does not hold
            that text.
        head: notehead.fields() of the text.

    Returns:
        That agent; the by: of the head when the history knows nobody,
        UNKNOWN without one.
    """
    history = loaded(HERE / "history.py")
    nobody = {None, history.FOUND, history.RESTORED, loaded(HERE / "writers.py").UNKNOWN}
    return agent if agent not in nobody else head.get("by") or UNKNOWN


def newest(history: object, since: str, head: str) -> dict[str, dict]:
    """Args:
        history: a history.History.
        since: a commit of the history, "" for its start.
        head: the commit up to which it is read, "" for none.

    Returns:
        Per note changed after since its newest version {"commit", "at",
        "agent", "blob"}, blob "" for a deleted one.
    """
    if not head or head == since:
        return {}
    found: dict[str, dict] = {}
    commit = at = agent = ""
    rows = iter(history.git("log", "-z", "--raw", "--no-abbrev", "--no-renames", "--format=%H %ct %an", f"{since}..{head}" if since else head).split(b"\0"))
    for row in (row.lstrip(b"\n") for row in rows):
        if row.startswith(b":"):
            blob = row.split(b" ")[3].decode()
            note = os.fsdecode(next(rows))
            if note.isprintable():
                found.setdefault(note, {"commit": commit, "at": int(at), "agent": agent, "blob": blob if blob.strip("0") else ""})
        elif row:
            commit, at, agent = row.decode("utf-8", "replace").split(" ", 2)
    return found


def first_writer(history: object, note: str) -> str:
    """Returns:
        Whom the history names for the oldest version of a note since it was
        last gone, "" while it holds none.
    """
    versions = list(itertools.takewhile(lambda row: not row["gone"], history.versions(note)))
    return versions[-1]["agent"] if versions else ""


def head_of(history: object, note: str, text: str) -> dict[str, str]:
    """Returns:
        notehead.fields() of a note; a value in which the leak check finds
        something is HIDDEN.
    """
    heads = loaded(HERE / "notehead.py")
    lines = heads.said(text)
    hits = {row["line"] for row in history.held(note, "\n".join(lines.values()).encode())}
    return {name: HIDDEN if hits & {0, at} else heads.value(line) for at, (name, line) in enumerate(lines.items(), start=1)}


def title_of(note: str, head: dict[str, str]) -> str:
    """Returns:
        The name the head gives a note, its file name for a head without one.
    """
    name = loaded(HERE / "notehead.py").NAME
    return head[name] if name in head else Path(note).stem


def standing(history: object) -> list[Row]:
    """Args:
        history: history.History, whose folder may be read only.

    Returns:
        Every note as the history keeps it now, the newest first, read
        without an index.
    """
    latest = {note: row for note, row in newest(history, "", history.head()).items() if row["blob"] and note.endswith(SUFFIX) and Path(note).name != CONTENTS}
    texts = history.texts(sorted({row["blob"] for row in latest.values()}))
    found = []
    for note, row in latest.items():
        head = head_of(history, note, texts[row["blob"]].decode("utf-8", "replace"))
        found.append(Row(note, None, row["blob"], float(row["at"]), head, author_of(row["agent"], head), row["commit"]))
    return sorted(found, key=lambda row: (-row.written, row.note))


class Index:
    """Args:
        ledger: circles.Ledger, whose history names the home and the store.
        file: where the index lies, ":memory:" for one that lives as long as
            this process.
    """

    def __init__(self, ledger: object, file: str) -> None:
        self.ledger, self.history = ledger, ledger.history
        self.db = sqlite3.connect(file, timeout=WAIT, isolation_level=None)
        with contextlib.suppress(sqlite3.OperationalError):
            self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(self.sql("schema"))

    @staticmethod
    def sql(name: str) -> str:
        return (SQL / f"{name}.sql").read_text(encoding="utf-8")

    def refresh(self) -> None:
        """Returns:
            Nothing; what changed since the refresh before is in the index,
            unless another process refreshes it in this moment.
        """
        try:
            self.db.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            return
        try:
            self.follow_rules()
            self.take_files()
            self.take_releases()
            self.take_authors()
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def state(self, name: str) -> str:
        row = self.db.execute(self.sql("state"), (name,)).fetchone()
        return row[0] if row else ""

    def follow_rules(self) -> None:
        """Returns:
            Nothing; every note is read anew when the leak check or the way a
            head is read is another one than before.
        """
        history = loaded(HERE / "history.py")
        rules = history.blob_of(b"".join(path.read_bytes() for path in (history.LEAKS, HERE / "history.py", HERE / "notehead.py", Path(__file__))))
        if self.state(RULES) == rules:
            return
        for note, release, _ in self.db.execute(self.sql("known")).fetchall():
            self.forget(note, release)
        self.db.execute(self.sql("keep/state"), (RULES, rules))

    def files(self) -> Iterator[tuple[str, str, float]]:
        """Yields:
            Per note its path below the home, what tells a change of it, and
            when it was written; none for a path with a sign that cannot be
            printed.
        """
        history = loaded(HERE / "history.py")
        listed = loaded(HERE / "notefiles.py")
        home = self.history.home
        for memory in sorted((home / history.PROJECTS).glob(f"*/{history.MEMORY}")):
            if memory.is_symlink():
                continue
            for count, (note, reason) in enumerate(listed.files_of(home, memory)):
                if count >= listed.FOLDER_FILES:
                    break
                if reason or not note.isprintable() or not note.endswith(SUFFIX) or Path(note).name == CONTENTS:
                    continue
                with contextlib.suppress(OSError):
                    stat = (home / note).lstat()
                    yield note, f"{stat.st_mtime_ns} {stat.st_size} {stat.st_ino}", stat.st_mtime

    def take_files(self) -> None:
        history, listed = loaded(HERE / "history.py"), loaded(HERE / "notefiles.py")
        nofollow = history.loaded(history.ORGANIZE / "nofollow.py")
        known = {note: stamp for note, release, stamp in self.db.execute(self.sql("known")) if not release}
        there = set()
        for note, stamp, written in self.files():
            there.add(note)
            if known.get(note) == stamp:
                continue
            data = listed.content(nofollow, self.history.home, note, listed.FOLDER_BYTES)[0]
            if data is None:
                there.discard(note)
                continue
            self.keep(note, "", Text(stamp, written, data))
        for note in known.keys() - there:
            self.forget(note, "")

    @staticmethod
    def keys_of(releases: dict[str, dict]) -> dict[str, str]:
        """Args:
            releases: circles.Ledger's releases().

        Returns:
            Per released note the release as the index keeps it, without its
            text.
        """
        return {note: json.dumps({**row, "text": ""}, sort_keys=True) for note, row in releases.items()}

    def take_releases(self) -> None:
        releases = self.ledger.releases()
        known = {note: release for note, release, _ in self.db.execute(self.sql("known")) if release}
        rows = self.keys_of(releases)
        for note, release in known.items() - rows.items():
            self.forget(note, release)
        for note, release in rows.items() - known.items():
            row = releases[note]
            self.keep(note, release, Text(row["blob"], row["written"], row["text"].encode()))

    def take_authors(self) -> None:
        head, since = self.history.head(), self.state(HEAD)
        if head in ("", since):
            return
        try:
            self.history.known(since)
        except LookupError:
            since = ""
        for note, found in newest(self.history, since, head).items():
            self.db.execute(self.sql("keep/author"), (note, found["agent"], found["at"], found["blob"], found["commit"]))
        self.db.execute(self.sql("keep/state"), (HEAD, head))

    def keep(self, note: str, release: str, found: Text) -> None:
        self.forget(note, release)
        heads = loaded(HERE / "notehead.py")
        text = found.data.decode("utf-8", "replace")
        head = head_of(self.history, note, text)
        blob = loaded(HERE / "history.py").blob_of(found.data)
        number = self.db.execute(self.sql("keep/note"), (note, release, found.stamp, blob, found.written, json.dumps(head))).lastrowid
        body = "\n".join(heads.parted(text)[1])
        self.db.execute(self.sql("keep/words"), (number, title_of(note, head), head.get(heads.DESCRIPTION, ""), body))

    def forget(self, note: str, release: str) -> None:
        self.db.execute(self.sql("forget"), (note, release))

    def rows(self, name: str, given: tuple) -> Iterator[Row]:
        """Yields:
            What the query finds, no released text whose release the ledger
            does not hold any more: a refresh that was left out does not know.
        """
        signed = self.keys_of(self.ledger.releases())
        for note, release, blob, written, head, agent, known, version in self.db.execute(self.sql(name), given):
            if release and signed.get(note) != release:
                continue
            fields, ledger, same = json.loads(head), json.loads(release) if release else None, known == blob
            writer = ledger["agent"] if ledger else agent if same else None
            yield Row(note, ledger, blob, written, fields, author_of(writer, fields), version if same else "")

    def all(self) -> Iterator[Row]:
        return self.rows("all", ())

    def attributed(self, note: str) -> Iterator[Row]:
        """Args:
            note: a note's path below the home.

        Yields:
            The text that lies in the note now, when its author is known.
        """
        return (row for row in self.all() if row.note == note and row.release is None and row.author != UNKNOWN)

    def tagged(self) -> Iterator[Row]:
        """Yields:
            Every text whose head says which files or repository it is about.
        """
        return self.rows("tagged", ())

    def matching(self, query: str) -> Iterator[Row]:
        """Args:
            query: an FTS5 query.

        Yields:
            The texts that match, the best first.
        """
        return self.rows("matching", (query,))
