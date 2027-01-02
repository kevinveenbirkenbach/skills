"""One thread per message of a channel: who got it, who read it and who answered (374)."""

from __future__ import annotations

import secrets
import sqlite3
from pathlib import Path
from typing import NamedTuple

from .sqlitedb import Database

THREADS_DB = "threads.db"
SQL = {path.stem: path.read_text(encoding="utf-8") for path in (Path(__file__).parent / "sql" / "threads").rglob("*.sql")}
SCHEMA = tuple(part for part in SQL["schema"].split(";\n") if part.strip())
SENT, DELIVERED, READ, REPLIED = MARKS = ("sent", "delivered", "read", "replied")
WORDS, CUT = 300, "…"
NEWEST = 50
LETTERS = "abcdefghijklmnopqrstuvwxyz234567"
LENGTH = 26


def fresh_reference() -> str:
    """Returns:
        128 random bits as 26 characters of base32, whose first holds the
        three bits that are left over.
    """
    bits = secrets.randbits(128)
    return "".join(LETTERS[bits >> 5 * place & 31] for place in reversed(range(LENGTH)))


def fresh_id() -> str:
    """Returns:
        A new id of a thread.
    """
    return f"thr-{fresh_reference()}"


class Recipient(NamedTuple):
    """Args:
        recipient: the radio name or the record id, as channelbook.Member.id.
        transport: the way this message took.
        place: its place among the recipients of that way.
        name: what people read.
        endpoint: the address it went to.
        message: the id of the message in the ledger of its way, "" for none.
        reference: fresh_reference() of a mail, which its Message-ID carries;
            "" on another way.
        problem: why it was not sent, "" for none.
    """

    recipient: str
    transport: str
    place: int
    name: str
    endpoint: str
    message: str
    reference: str
    problem: str


class Answer(NamedTuple):
    """Args:
        id: the id of the reply, the same each time it is read.
        transport: the way it came.
        recipient: the record id of who wrote it, "" for an address no person
            holds.
        name: what people read.
        endpoint: the address it came from.
        words: its text.
        ts: when it was written, as its sender says.
        automatic: whether a program wrote it; such a one marks nobody.
    """

    id: str
    transport: str
    recipient: str
    name: str
    endpoint: str
    words: str
    ts: float
    automatic: bool


def cut(text: str) -> str:
    """Returns:
        The first WORDS characters of text on one line, with CUT behind them
        when there are more.
    """
    line = " ".join(text.split())
    return line if len(line) <= WORDS else f"{line[:WORDS]}{CUT}"


class ThreadBook(Database):
    """Args:
        file: the database of the threads. It keeps ids, marks, the names and
            addresses of the people a message went to, and the first WORDS
            characters of a text, until forget() takes a person out.
    """

    def __init__(self, file: Path) -> None:
        super().__init__(file, SCHEMA)

    def known(self, thread: str) -> bool:
        with self.reading() as db:
            return db.execute(SQL["one"], (thread,)).fetchone() is not None

    def open(self, thread: dict, recipients: list[Recipient]) -> None:
        """Args:
            thread: {"id", "channel", "title", "text", "ts"}.

        Raises:
            sqlite3.IntegrityError: there is such a thread already.
        """
        with self.transaction() as db:
            self.opened(db, thread, recipients)

    @staticmethod
    def opened(db: sqlite3.Connection, thread: dict, recipients: list[Recipient]) -> None:
        db.execute(SQL["open"], (thread["id"], thread["channel"], thread["title"], cut(thread["text"]), thread["ts"]))
        db.executemany(SQL["address"], [(thread["id"], row.recipient, row.transport, row.place, row.name, row.endpoint, row.message, row.reference, "", row.problem) for row in recipients])

    def mark(self, place: tuple[str, str, str], mark: str, ts: float) -> None:
        """Args:
            place: the thread, the recipient and the transport.
            mark: SENT, DELIVERED, READ or REPLIED.
            ts: when it happened; the first time a mark is set stays.
        """
        with self.transaction() as db:
            db.execute(SQL["mark"], (*place, mark, ts))

    def told(self, message: str, transport: str, event: str, problem: str) -> sqlite3.Row | None:
        """Args:
            message: the id of the message in the ledger of its way.
            event: the id the other side gave it, "" for none.
            problem: why it did not get there, "" when it did.

        Returns:
            The recipient it went to, None for a message of no thread.
        """
        with self.transaction() as db:
            db.execute(SQL["told"], (event, problem, message, transport))
            return db.execute(SQL["message"], (message, transport)).fetchone()

    def marked(self, message: str, transport: str, mark: str, ts: float) -> bool:
        """Returns:
            Whether message belongs to a thread, whose recipient has mark now.
        """
        row = self.of_message(message, transport)
        if row is not None:
            self.mark((row["thread"], row["recipient"], transport), mark, ts)
        return row is not None

    def of_message(self, message: str, transport: str) -> sqlite3.Row | None:
        with self.reading() as db:
            return db.execute(SQL["message"], (message, transport)).fetchone()

    def of_event(self, event: str) -> sqlite3.Row | None:
        """Args:
            event: an event the other side names.

        Returns:
            {"thread", "recipient", "transport", "endpoint", "event"} of the
            message that event is, None for an unknown one.
        """
        with self.reading() as db:
            return db.execute(SQL["event"], (event,)).fetchone()

    def of_reference(self, thread: str, transport: str, reference: str) -> sqlite3.Row | None:
        with self.reading() as db:
            return db.execute(SQL["reference"], (thread, transport, reference)).fetchone()

    def loose(self, person: str, transport: str) -> str:
        """Returns:
            The one thread that holds what came in the name of person and
            answers no message of the hub, "" for none yet.
        """
        with self.reading() as db:
            row = db.execute(SQL["loose"], (person, transport)).fetchone()
        return row["id"] if row else ""

    def answered(self, answer: Answer, root: str, seen: float) -> str:
        """Args:
            root: the thread the answer names, or loose(), which shows its
                newest answer; "" for none the hub knows: the answer then
                opens a thread of its own on its sender.
            seen: when the hub read it, the time of its marks and of a thread
                it opens: the time inside an answer is its sender's word.

        Returns:
            The thread that holds it. An answer read before changes nothing.
        """
        with self.transaction() as db:
            before = db.execute(SQL["reply"], (answer.id,)).fetchone()
            if before is not None:
                return before["thread"]
            thread = root
            if not thread:
                thread = fresh_id()
                self.opened(db, {"id": thread, "channel": "", "title": answer.name, "text": answer.words, "ts": seen}, [])
            db.execute(SQL["renew"], (cut(answer.words), seen, thread))
            db.execute(SQL["answer"], (answer.id, thread, answer.recipient, answer.transport, answer.name, cut(answer.words), answer.ts))
            written_to = {(row["recipient"], row["transport"]) for row in db.execute(SQL["recipients"], (thread,))}
            if not answer.automatic and (answer.recipient, answer.transport) in written_to:
                db.execute(SQL["mark"], (thread, answer.recipient, answer.transport, REPLIED, seen))
            return thread

    def of_reply(self, reply: str) -> str:
        """Returns:
            The thread that holds a reply read before, "" for none.
        """
        with self.reading() as db:
            row = db.execute(SQL["reply"], (reply,)).fetchone()
        return row["thread"] if row else ""

    def forget(self, person: str) -> None:
        """Args:
            person: the record id of someone the hub no longer knows: what
                went to them, their marks and their answers go, and so does a
                thread that held nothing else.
        """
        with self.transaction() as db:
            db.execute(SQL["leave"], (person,))
            db.execute(SQL["unsay"], (person,))
            db.execute(SQL["close"])

    def newest(self) -> tuple[list[dict], bool]:
        """Returns:
            (the NEWEST threads, whether there are older ones).
        """
        with self.reading() as db:
            rows = [dict(row) for row in db.execute(SQL["newest"], (NEWEST + 1,))]
        return rows[:NEWEST], len(rows) > NEWEST

    def page(self, thread: str) -> dict | None:
        """Returns:
            {"id", "channel", "title", "words", "ts", "recipients",
            "replies"}: per recipient and way its fields and the marks it has
            as {mark: time}, per reply whether its words are cut; None for no
            such thread.
        """
        with self.reading() as db:
            head = db.execute(SQL["one"], (thread,)).fetchone()
            if head is None:
                return None
            recipients = [{**dict(row), "marks": {}} for row in db.execute(SQL["recipients"], (thread,))]
            held = {(row["recipient"], row["transport"]): row["marks"] for row in recipients}
            for row in db.execute(SQL["marks"], (thread,)):
                held[row["recipient"], row["transport"]][row["mark"]] = row["ts"]
            return {**dict(head), "recipients": recipients, "replies": [{**dict(row), "cut": len(row["words"]) > WORDS} for row in db.execute(SQL["replies"], (thread,))]}
