"""The Notes view of Controls: the versions of the agents' notes, their changes and their copies."""

from __future__ import annotations

import difflib
import itertools
import sys
import threading
import time
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .errors import Missing, ToolError, Unavailable
from .fields import decode, expect, single
from .jobs import NOTES_JOB, argv_items
from .records import read_json
from .signed import notes
from .skill_scripts import script_module

NOTES_ROUTE = "/api/notes"
VERSIONS_ROUTE = "/api/notes/versions"
CHANGES_ROUTE = "/api/notes/changes"
NOTES_READS = {NOTES_ROUTE: "notes_view", VERSIONS_ROUTE: "note_versions", CHANGES_ROUTE: "note_changes"}
NOTES_TASK = "notes"
HISTORY = "kvb-dream/scripts/history.py"
SETTINGS = "memory-backup.json"
COPIES = "memory-copy.json"
ROUNDS = "memory-history.json"
START = {"targets": [], "hours": 24, "daily": 7, "weekly": 4, "monthly": 12, "paused": False}
ROUND = ("at", "commit", "notes", "held", "unread")
COPY = ("copied", "checked", "away", "problem", "added")
VERSIONS = 200
CONTEXT = 3
HIDDEN = "a line with a finding of the leak check"
KEY_FINDING = "private-key"
UNREAD = "the leak check cannot read this note"
KEYED = "the note holds a private key"
NO_HISTORY = "the installed kvb-dream skill keeps no history; run make install"
NO_NOTES = "the laptop has not looked at the notes yet; kvb-memory-history.timer does it every four minutes"
AGENT = "Memory copy"
LOOK = "I look at it"
LEAVE = "Leave it"
OPTIONS = [
    {"label": LOOK, "description": "Plug in the disk, reach the server or repair the copy; the next run copies and checks again."},
    {"label": LEAVE, "description": "Nothing changes; the next card comes for the next copy that fails."},
]
HOUR = 3600
COPY_SCAN = 300.0
PATIENCE = 9
UNREADABLE = (ToolError, OSError, LookupError, ValueError, TypeError, AttributeError)
DAMAGED = "the kept notes cannot be read, {}: {}; look at memory-history.git and the memory-*.json files in the council root, put the named one right and open this page again"


def why_unread(error: Exception) -> str:
    """Args:
        error: one of UNREADABLE: the words of a ToolError, or a git that
            failed or a kept file that is broken or of another shape.

    Returns:
        The problem a page shows for it.
    """
    return str(error) if isinstance(error, ToolError) else DAMAGED.format(type(error).__name__, error)


@contextmanager
def readable() -> Iterator[None]:
    """Raises:
        Unavailable: the kept notes the block reads are damaged; why_unread()
            names the cause and the next step.
    """
    try:
        yield
    except ToolError:
        raise
    except UNREADABLE as error:
        raise Unavailable(why_unread(error)) from error


def notes_request(raw: object) -> bool:
    return isinstance(raw, list) and bool(raw) and all(isinstance(entry, dict) and entry.get("kind") == NOTES_JOB for entry in raw)


def shown_command(argv: list[str]) -> str:
    return " ".join([notes.SCRIPTS[argv[0]], *argv])


def day(at: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(at))


def complaint(row: dict, hours: int, now: float) -> str:
    """Args:
        row: a target of copies_of().
        hours: the interval of the copies.
        now: the current time in epoch seconds.

    Returns:
        The question of the card this target needs, the same one until the
        next good copy or check, "" when it needs none.
    """
    if row["problem"]:
        return f"The copy of the agents' notes in {row['target']} is damaged, the last good check was {day(row['checked']) if row['checked'] else 'never'}; Controls › Notes shows what the check found."
    newest = row["copied"] or row["since"]
    if now - newest > 2 * hours * HOUR:
        return f"No copy of the agents' notes reached {row['target']} since {day(newest)}, more than twice the {hours} hours set."
    return ""


def withheld(found: list[list[dict]]) -> str:
    """Args:
        found: per side of a change the history's held() of it.

    Returns:
        Why no line of the change may be shown, "" when one may.
    """
    rows = list(itertools.chain(*found))
    if any(row["line"] == 0 for row in rows):
        return UNREAD
    return KEYED if any(row["name"] == KEY_FINDING for row in rows) else ""


def masked(side: bytes, rows: list[dict]) -> list[str]:
    lines = side.decode("utf-8", "replace").splitlines()
    for row in rows:
        lines[row["line"] - 1] = HIDDEN
    return lines


def two_sides(history: object, note: str, commit: str) -> list[bytes]:
    """Returns:
        The content of a note before a version and at it, empty where the
        version before or this one does not exist or deleted it.

    Raises:
        Missing: the history holds no such version of the note.
    """
    versions = history.versions(note)
    at = next((at for at, row in enumerate(versions) if row["commit"] == commit), None)
    if at is None:
        raise Missing(commit)
    return [history.text(row["commit"], note) if row and not row["gone"] else b"" for row in (*versions[at + 1:at + 2], *[None] * (at + 2 > len(versions)), versions[at])]


class Notes:
    def note_history(self) -> object:
        """Returns:
            history.History over the laptop's store, for reading only.

        Raises:
            ToolError: the script is not installed, or no round ran yet.
        """
        module = script_module(self.scripts.skills / HISTORY)
        if module is None:
            raise ToolError(NO_HISTORY)
        history = module.History(Path("/"), self.kept)
        if not history.head():
            raise ToolError(NO_NOTES)
        return history

    def note_copies(self) -> dict:
        """Returns:
            The settings of the copies, START before the first, their targets
            as {"target", "since"} with COPY of the last run: the times
            None and the texts "" until it says something.
        """
        settings = {**START, **(read_json(self.kept / SETTINGS) or {})}
        rows = read_json(self.kept / COPIES) or {}
        targets = [{**row, "copied": None, "checked": None, "away": "", "problem": "", "added": None, **{key: value for key, value in rows.get(row["target"], {}).items() if key in COPY}} for row in settings["targets"]]
        now = time.time()
        return {**{key: settings[key] for key in START}, "targets": [{**row, "complaint": complaint(row, settings["hours"], now)} for row in targets]}

    def notes_view(self, query: dict[str, list[str]]) -> dict:
        """Returns:
            {"round", "copies", "notes", "problem"}: ROUND of the last look at
            the notes, note_copies(), per note the history knows {"note",
            "gone"}, and why there is no history or what of it cannot be read
            (why_unread()), "" otherwise. The round is {} until the first look
            at the notes ended.
        """
        expect(query, ())
        view = {"round": {}, "copies": START, "notes": [], "problem": ""}
        try:
            view["copies"] = self.note_copies()
            history = self.note_history()
            now = history.tree(history.head())
            found = {key: value for key, value in (read_json(self.kept / ROUNDS) or {}).items() if key in ROUND}
            return {**view, "round": found, "notes": [{"note": note, "gone": note not in now} for note in history.names()]}
        except UNREADABLE as error:
            return {**view, "problem": why_unread(error)}

    def note_versions(self, query: dict[str, list[str]]) -> dict:
        """Returns:
            {"note", "versions", "more"}: the newest VERSIONS of history
            versions() of the note the query names, and how many are older.
        """
        expect(query, ("note",))
        note = single(query, "note")
        with readable():
            versions = self.note_history().versions(note)
        if not versions:
            raise Missing(note)
        return {"note": note, "versions": versions[:VERSIONS], "more": len(versions[VERSIONS:])}

    def note_changes(self, query: dict[str, list[str]]) -> dict:
        """Returns:
            {"note", "commit", "lines", "withheld"}: what the version changed
            against the one before it, as unified diff lines; a line with a
            finding of the leak check reads HIDDEN. withheld says why no line
            is shown at all, "" when they are: the check cannot read a side,
            or a side holds a private key, whose lines after the first one
            the check does not name.
        """
        expect(query, ("note", "commit"))
        note, commit = single(query, "note"), single(query, "commit")
        with readable():
            history = self.note_history()
            sides = two_sides(history, note, commit)
            found = [history.held(note, side) for side in sides]
        reason = withheld(found)
        lines = [] if reason else list(difflib.unified_diff(*map(masked, sides, found), n=CONTEXT, lineterm=""))[2:]
        return {"note": note, "commit": commit, "lines": lines, "withheld": reason}

    def notes_changes(self, raw: object) -> list[dict]:
        """Returns:
            The signed items of the page's notes changes (notes_argv()).
        """
        items = argv_items(raw, lambda argv: notes.notes_item(notes.notes_argv(argv)), "notes change")
        self.circle_changes(items)
        return items

    def save_notes(self, body: bytes) -> dict:
        """Args:
            body: {"items", "proof"}: a note or the whole memory brought back,
                the settings of the copies, a circle or a release, signed with
                the passkey.

        Returns:
            {"jobs": ids, "status": "queued"} (queued_changes()).
        """
        payload = decode(body)
        expect(payload, ("items", "proof"))
        items = self.notes_changes(payload["items"])
        proof = self.proven(payload["proof"], items)
        self.take_circles(items, proof)
        return self.queued_changes(items, proof, NOTES_JOB, NOTES_TASK, shown_command)

    def copy_cards(self, stood: dict[str, int]) -> dict[str, int]:
        """Args:
            stood: per complaint() how many looks in a row it stands, as the
                look before returned it.

        Returns:
            The same after this look, none while the copies pause. A complaint
            that stands for PATIENCE looks becomes a decision card unless one,
            open or answered, has asked it before: a laptop that was off
            first gets the time for the copy it missed. A card the hub
            refuses is printed and asked for again at the next look; the
            other targets get theirs.
        """
        copies = self.note_copies()
        before = Counter(stood)
        now = {row["complaint"]: before[row["complaint"]] + 1 for row in copies["targets"] if row["complaint"] and not copies["paused"]}
        asked = {record["question"] for record in self.decisions.listed()}
        for question, looks in now.items():
            if looks < PATIENCE or question in asked:
                continue
            try:
                self.decision_request({"question": question, "options": OPTIONS, "agent": AGENT, "recommended": LOOK}, "")
            except UNREADABLE as error:
                print(f"memory copy: no card for {question!r}: {type(error).__name__}: {error}; check the target on Controls › Notes, the next look asks again", file=sys.stderr, flush=True)
        return now


def copy_watch(hub: Notes, stop: threading.Event) -> threading.Thread:
    """Args:
        hub: the hub whose copies are watched.
        stop: ends the thread once set.

    Returns:
        The started daemon thread that runs copy_cards() at the start and
        every COPY_SCAN seconds; a failed pass is printed and the next one
        runs as usual.
    """

    def run() -> None:
        stood: dict[str, int] = {}
        while True:
            try:
                stood = hub.copy_cards(stood)
            except UNREADABLE as error:
                print(f"memory copy: {type(error).__name__}: {error}; the next look follows in {COPY_SCAN:.0f} seconds, check {SETTINGS} and {COPIES} in the council root if this repeats", file=sys.stderr, flush=True)
            if stop.wait(COPY_SCAN):
                return

    thread = threading.Thread(target=run, name="memory copy", daemon=True)
    thread.start()
    return thread
