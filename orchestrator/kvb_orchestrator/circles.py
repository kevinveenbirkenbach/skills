from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import NamedTuple

from .council import read_claims
from .errors import ToolError
from .fields import expect
from .notes import UNREADABLE, masked, why_unread, withheld
from .placing import check_ranked
from .records import read_json, write_atomic
from .register import REGISTER, read_register
from .signed import notes, signing
from .skill_scripts import script_module
from .sqlitedb import Database

CIRCLES_ROUTE = "/api/circles"
CIRCLES_READS = {CIRCLES_ROUTE: "circles_view"}
SQL = {path.stem: path.read_text(encoding="utf-8") for path in (Path(__file__).parent / "sql" / "circles").glob("*.sql")}
SCHEMA = tuple(part for part in SQL["schema"].split(";\n") if part.strip())
KINDS = {notes.AGENT: "agent", notes.PERSON: "person", notes.INNER: "circle"}
FIELDS = {"agent": "agents", "person": "people", "circle": "circles"}
DEEPEST = 8
CIRCLES_SCRIPT = "kvb-dream/scripts/circles.py"
NO_CIRCLES = "the installed kvb-dream skill knows no circles; run make install"
CYCLE = "circle {} would hold itself"
TOO_DEEP = f"circles nest at most {DEEPEST} deep"
UNKNOWN_CIRCLE = "there is no circle {}"
HELD_BY = "circle {} is part of circle {}"
CLIMB = "climb.json"
DAY = "%Y-%m-%d"
FIRST = (
    ("core-tests", "Core and tests"),
    ("store-interface", "Store and interface"),
    ("skills-hub", "Skills and hub"),
    ("security-quality", "Security and quality"),
    ("robot-storage", "Robot and storage"),
    ("media-marketing", "Media and marketing"),
)


class Kept(NamedTuple):
    """Args:
        module: the installed circles.py of kvb-dream.
        history: the history of the notes.
        ledger: the Ledger with what the runner wrote on the laptop.
        rows: noteindex.standing(): every note as the history keeps it now,
            the newest first.
    """

    module: object
    history: object
    ledger: object
    rows: list[object]


def check_nesting(circles: dict[str, dict]) -> None:
    """Args:
        circles: per circle at least {"circles"}: its subcircles.

    Raises:
        ToolError: a circle holds itself, or more than DEEPEST lie in each
            other.
    """
    levels: dict[str, int] = {}

    def count(at: str, above: tuple[str, ...]) -> int:
        if at in above:
            raise ToolError(CYCLE.format(at))
        if at not in levels:
            levels[at] = 1 + max((count(inner, (*above, at)) for inner in circles[at]["circles"]), default=0)
        if levels[at] + len(above) > DEEPEST:
            raise ToolError(TOO_DEEP)
        return levels[at]

    for circle in circles:
        count(circle, ())


def without(circles: dict[str, dict], circle: str) -> dict[str, dict]:
    """Raises:
        ToolError: there is no such circle, or another one holds it.
    """
    if circle not in circles:
        raise ToolError(UNKNOWN_CIRCLE.format(circle))
    holder = next((other for other, row in circles.items() if circle in row["circles"]), None)
    if holder:
        raise ToolError(HELD_BY.format(circle, holder))
    return {other: row for other, row in circles.items() if other != circle}


def changed(circles: dict[str, dict], argv: list[str]) -> dict[str, dict]:
    """Args:
        circles: CircleBook.listed().
        argv: a circle or drop change notes.notes_argv() accepted.

    Returns:
        The circles after it.

    Raises:
        ToolError: it names a circle that does not exist, or drops one
            another circle holds.
    """
    circle = argv[1]
    if argv[0] == notes.DROP:
        return without(circles, circle)
    members = notes.members(argv)
    after = {**circles, circle: {"name": argv[3], **{FIELDS[KINDS[kind]]: found for kind, found in members.items()}}}
    missing = next((inner for inner in members[notes.INNER] if inner not in after), None)
    if missing:
        raise ToolError(UNKNOWN_CIRCLE.format(missing))
    return after


def of_circles(items: list[dict]) -> list[dict]:
    return [item for item in items if item["argv"][0] in (notes.CIRCLE, notes.DROP)]


def check_changes(circles: dict[str, dict], items: list[dict]) -> None:
    """Args:
        circles: CircleBook.listed().
        items: of_circles() of one signature, in their order.

    Raises:
        ToolError: from changed() for one of them after the ones before it,
            or from check_nesting() after the last.
    """
    for item in items:
        circles = changed(circles, item["argv"])
    check_nesting(circles)


def circles_in(db: sqlite3.Connection) -> dict[str, dict]:
    found = {row["id"]: {"name": row["name"], "agents": [], "people": [], "circles": []} for row in db.execute(SQL["circles"])}
    for row in db.execute(SQL["members"]):
        found[row["circle"]][FIELDS[row["kind"]]].append(row["member"])
    return found


def hidden_in(data: bytes) -> str:
    """Args:
        data: the content of a note that may be released.

    Returns:
        signing.hidden_problem() of the first line that has one, with its
        number, "" when the page shows every character of it as itself.
    """
    lines = enumerate(data.decode("utf-8", "replace").split("\n"), 1)
    return next((f"{problem} (line {number})" for number, line in lines if (problem := signing.hidden_problem({"text": line}, "text"))), "")


class CircleBook(Database):
    """Args:
        file: the people database, whose tables circles and circle_members
            this writes.
    """

    def __init__(self, file: Path) -> None:
        super().__init__(file, SCHEMA)

    def listed(self) -> dict[str, dict]:
        """Returns:
            Per circle {"name", "agents", "people", "circles"}, as circles.py
            of the laptop keeps it, in the order of their names.
        """
        with self.reading() as db:
            return circles_in(db)

    def take(self, items: list[dict], proof: dict, ts: float) -> None:
        """Args:
            items: of_circles() of one signature; all of them are written, or
                none.
            proof: the passkey proof kept with each.

        Raises:
            ToolError: from check_changes(), for the circles as another
                signature left them since.
        """
        with self.transaction() as db:
            check_changes(circles_in(db), items)
            for item in items:
                self.write(db, item, json.dumps(proof), ts)

    @staticmethod
    def write(db: sqlite3.Connection, item: dict, proof: str, ts: float) -> None:
        argv = item["argv"]
        db.execute(SQL["drop"], (argv[1],))
        if argv[0] == notes.DROP:
            return
        db.execute(SQL["make"], (argv[1], argv[3], json.dumps(item), proof, ts))
        pairs = [(KINDS[kind], member) for kind, found in notes.members(argv).items() for member in found]
        db.executemany(SQL["join"], [(argv[1], kind, member, place) for place, (kind, member) in enumerate(pairs)])


class ClimbDesk:
    """Args:
        file: the card of the day and what was asked before.
    """

    def __init__(self, file: Path) -> None:
        self.file = file
        self.lock = threading.Lock()

    def card(self, day: str, proposed: object) -> list[dict]:
        """Args:
            day: today.
            proposed: called with {note: blob} of every text asked for
                before, returns the proposals {"note", "commit", "blob",
                "why"} of today.

        Returns:
            The proposals of the one card of today; a day whose card holds
            some gets no second one.
        """
        with self.lock:
            kept = read_json(self.file)
            if kept and kept["day"] == day:
                return kept["notes"]
            before = kept["asked"] if kept else {}
            found = proposed(before)
            if found:
                asked = {**before, **{row["note"]: row["blob"] for row in found}}
                write_atomic(self.file, json.dumps({"day": day, "notes": found, "asked": asked}).encode("utf-8"))
            return found


class Circles:
    def circle_script(self) -> object:
        """Returns:
            The installed circles.py; ToolError NO_CIRCLES without it.
        """
        module = script_module(self.scripts.skills / CIRCLES_SCRIPT)
        if module is None:
            raise ToolError(NO_CIRCLES)
        return module

    def circle_changes(self, items: list[dict]) -> None:
        """Args:
            items: signed or yet to be signed notes changes.

        Raises:
            ToolError: a change of a circle does not fit the circles after
                the ones before it, it drops one a channel reaches or that is
                mapped, or a text is not releasable().
        """
        self.kept_by_channels(of_circles(items))
        check_changes(self.circle_book.listed(), of_circles(items))
        check_ranked(self.circle_book.listed(), items)
        for argv in (item["argv"] for item in items):
            if argv[0] == notes.RELEASE:
                self.releasable(argv[1], argv[2])

    def releasable(self, commit: str, note: str) -> None:
        """Raises:
            ToolError: the history does not give the text, the leak check
                names something in it, or it is hidden_in().
        """
        history = self.note_history()
        try:
            data = history.text(commit, note)
        except (LookupError, ChildProcessError) as error:
            raise ToolError(str(error)) from None
        found = history.held(note, data)
        if found:
            raise ToolError(f"{note}: the leak check finds {found[0]['name']} in line {found[0]['line']}; it cannot be released")
        hidden = hidden_in(data)
        if hidden:
            raise ToolError(f"{note}: {hidden}; take it out of the note and release the new version")

    def take_circles(self, items: list[dict], proof: dict) -> None:
        self.circle_book.take(of_circles(items), proof, time.time())

    def kept_notes(self, module: object, ledger: object) -> Kept:
        history = self.note_history()
        return Kept(module, history, ledger, module.sibling("noteindex").standing(history))

    def circles_view(self, query: dict[str, list[str]]) -> dict:
        """Returns:
            {"circles", "leaving", "first", "handing", "agents", "people",
            "climb", "released", "problem"}: per circle circle_page() with its
            own "members" and whether it "waits" for the laptop; the names of
            those that are gone here and still count on the laptop; FIRST as
            [{"id", "name"}] while there is none; whether notes are handed
            out; the agents and people that can join; the card of today; the
            released notes; and why there are no notes or what of them cannot
            be read (why_unread()), "" otherwise.
        """
        expect(query, ())
        circles = self.circle_book.listed()
        view = {"circles": [], "leaving": [], "first": [] if circles else [{"id": key, "name": name} for key, name in FIRST], "handing": False, "agents": sorted(set(self.session_names(False)) | {claim["address"] for claim in read_claims(self.council) if claim["address"]}),
                "people": [{"id": person["id"], "name": person["name"]} for person in self.humans.listed()], "climb": [], "released": [], "ranked": [], "problem": ""}
        rows, module, there = [], None, {}
        try:
            module = self.circle_script()
            ledger = module.Ledger(script_module(self.scripts.skills / "kvb-dream/scripts/history.py").History(Path("/"), self.kept))
            there, view["handing"] = dict(ledger.circles()), ledger.handing()
            view["ranked"] = ledger.order()
            view["leaving"] = [there[circle]["name"] for circle in sorted(there.keys() - circles.keys())]
            kept = self.kept_notes(module, ledger)
            rows = kept.rows
            view["released"] = self.released_rows(kept)
            view["climb"] = self.climb_card(kept, circles)
        except UNREADABLE as error:
            view["problem"] = why_unread(error)
        view["circles"] = [{**self.circle_page(module, circles, circle, rows), "members": row, "waits": there.get(circle) != row} for circle, row in circles.items()]
        return view

    def circle_page(self, module: object | None, circles: dict[str, dict], circle: str, rows: list[object]) -> dict:
        """Args:
            module: the installed circles.py of kvb-dream, None while it is
                not there.
            circles: every circle by its id.
            circle: the id of the one to show.
            rows: the notes, the newest first.

        Returns:
            {"id", "name", "agents", "tasks", "lessons", "scripts"}: its
            agents with those of its subcircles, the tasks as circlepage.py's
            tasks_of() gives them and the last two as its shared().
        """
        about = {"id": circle, "name": circles[circle]["name"]}
        if module is None:
            return {**about, "agents": circles[circle]["agents"], "tasks": [], "lessons": [], "scripts": []}
        pages, names = module.sibling("circlepage"), module.sibling("levels").reach(circles, circle)
        claims = [(claim["office"], {"name": claim["address"], "work": claim["work"]}) for claim in read_claims(self.council)]
        tasks = pages.tasks_of(names, read_register(self.council / REGISTER), claims, self.radio_names().folded)
        return {**about, "agents": sorted(names), "tasks": tasks, **pages.shared(circle, rows)}

    @staticmethod
    def released_rows(kept: Kept) -> list[dict]:
        now = {row.note: row.blob for row in kept.rows}
        return [{"note": note, "level": row["level"], "repository": row["repository"], "at": row["at"], "changed": now.get(note) != row["blob"]} for note, row in sorted(kept.ledger.releases().items())]

    def climb_card(self, kept: Kept, circles: dict[str, dict]) -> list[dict]:
        """Returns:
            The proposals of today's card but those the history no longer
            holds, each {"note", "commit", "why",
            "name", "author", "at", "evidence", "applies", "level", "text",
            "withheld", "held", "hidden", "released"}: the text without the
            lines the leak check names, what it names, and hidden_in() of it.
        """
        climb, levels, index, heads = (kept.module.sibling(name) for name in ("climb", "levels", "noteindex", "notehead"))
        folded = self.radio_names().folded
        releases, by_note = kept.ledger.releases(), {row.note: row for row in kept.rows}

        def proposed(asked: dict[str, str]) -> list[dict]:
            waiting = [row for row in kept.rows if releases.get(row.note, {}).get("blob") != row.blob]
            texts = kept.history.texts(sorted({row.blob for row in waiting}))
            known = {row.note: {"blob": row.blob, "author": folded(row.author) if row.author != index.UNKNOWN else "", "text": "\n".join(heads.parted(texts[row.blob].decode("utf-8", "replace"))[1])} for row in waiting}
            found = climb.proposals(known, read_json(self.kept / index.USES) or {}, asked, lambda agent: levels.circles_of(circles, agent, folded), {key: row["name"] for key, row in circles.items()})
            return [{**row, "blob": by_note[row["note"]].blob, "commit": by_note[row["note"]].commit} for row in found]

        rows = []
        for proposal in self.climb_desk.card(time.strftime(DAY), proposed):
            with contextlib.suppress(LookupError):
                rows.append(self.climb_row(kept, proposal, releases))
        return rows

    @staticmethod
    def climb_row(kept: Kept, proposal: dict, releases: dict[str, dict]) -> dict:
        module, history = kept.module, kept.history
        data = history.text(proposal["commit"], proposal["note"])
        found = history.held(proposal["note"], data)
        reason = withheld([found])
        version = next(row for row in history.versions(proposal["note"]) if row["commit"] == proposal["commit"])
        head = module.sibling("noteindex").head_of(history, proposal["note"], data.decode("utf-8", "replace"))
        return {"note": proposal["note"], "commit": proposal["commit"], "why": proposal["why"], "name": head.get("name", ""), "author": module.sibling("noteindex").author_of(version["agent"], head), "at": version["at"], "evidence": head.get("evidence", ""),
                "applies": head.get("applies", ""), "level": module.sibling("levels").claimed(head), "text": "" if reason else "\n".join(masked(data, found)), "withheld": reason,
                "held": [{"line": row["line"], "name": row["name"]} for row in found], "hidden": hidden_in(data), "released": releases.get(proposal["note"], {}).get("blob") == proposal["blob"]}
