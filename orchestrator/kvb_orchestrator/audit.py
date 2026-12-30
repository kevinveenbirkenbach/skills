from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from pathlib import Path

from . import datapages
from .errors import ToolError
from .foldreasons import file_item
from .gating import GATES_DB
from .records import read_json, read_jsonl
from .register import REGISTER
from .sqlitedb import Database

AUDIT_DB = "audit.db"
GENESIS = "0" * 64
PAGE = 100
CELL = 2000
SCHEMA = (
    ("CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL, actor TEXT NOT NULL, "
     "item TEXT NOT NULL, payload TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL)"),
    "CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT, 'audit rows are append-only'); END",
    "CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT, 'audit rows are append-only'); END",
    "CREATE INDEX IF NOT EXISTS audit_kind ON audit (kind)",
)
COLUMNS = ("seq", "ts", "kind", "actor", "item", "payload", "prev", "hash")
SHA256 = re.compile(r"[0-9a-f]{64}")


def digest(prev: str, ts: float, kind: str, actor: str, item: str, payload: str) -> str:
    return hashlib.sha256(json.dumps([prev, ts, kind, actor, item, payload]).encode("utf-8")).hexdigest()


def first_broken(rows: list[dict]) -> int | None:
    """Args:
        rows: the audit rows in seq order, from the first.

    Returns:
        The seq of the first row whose prev does not match the row before it
        or whose hash does not match its own fields, None for an intact chain.
    """
    prev = GENESIS
    for row in rows:
        if row["prev"] != prev or row["hash"] != digest(row["prev"], row["ts"], row["kind"], row["actor"], row["item"], row["payload"]):
            return row["seq"]
        prev = row["hash"]
    return None


class Audit(Database):
    def __init__(self, file: Path) -> None:
        super().__init__(file, SCHEMA)

    def append(self, kind: str, actor: str, item: str, payload: dict) -> dict:
        return self.extend(kind, actor, [(item, payload)])[0]

    def extend(self, kind: str, actor: str, entries: list[tuple[str, dict]]) -> list[dict]:
        """Args:
            entries: (item, payload) of each row, chained in order in one
                transaction.

        Returns:
            The rows written, each with its seq and hash.
        """
        rows = []
        with self.transaction() as db:
            last = db.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
            prev = last["hash"] if last else GENESIS
            for item, payload in entries:
                body, ts = json.dumps(payload, sort_keys=True), time.time()
                row = {"ts": ts, "kind": kind, "actor": actor or "hub", "item": item, "payload": body, "prev": prev}
                row["hash"] = digest(prev, ts, row["kind"], row["actor"], item, body)
                row["seq"] = db.execute("INSERT INTO audit (ts, kind, actor, item, payload, prev, hash) VALUES (:ts, :kind, :actor, :item, :payload, :prev, :hash)", row).lastrowid
                rows.append(row)
                prev = row["hash"]
        return rows

    def item_rows(self, item: str) -> list[dict]:
        """Returns:
            Up to PAGE rows of item, newest first.
        """
        with self.reading() as db:
            return [dict(row) for row in db.execute(f"SELECT {', '.join(COLUMNS)} FROM audit WHERE item = ? ORDER BY seq DESC LIMIT ?", (item, PAGE))]

    def last_seq(self, kind: str, below: int | None = None) -> int:
        """Args:
            below: count only rows before this seq; None for every row.

        Returns:
            The seq of the newest row of kind, 0 for none.
        """
        with self.reading() as db:
            found = db.execute("SELECT MAX(seq) AS seq FROM audit WHERE kind = ? AND seq < ?", (kind, below if below is not None else 2**62)).fetchone()
        return int(found["seq"] or 0)

    def count_between(self, start: float, end: float) -> int:
        """Returns:
            How many rows were written from start to end, epoch seconds,
            both included, counted by the store without reading a row.
        """
        with self.reading() as db:
            # nocheck: clean.inline-sql -- every query of the audit store is inline
            found = db.execute("SELECT COUNT(*) AS n FROM audit WHERE ts BETWEEN ? AND ?", (start, end)).fetchone()
        return int(found["n"])

    def rows(self) -> list[dict]:
        with self.reading() as db:
            return [dict(row) for row in db.execute(f"SELECT {', '.join(COLUMNS)} FROM audit ORDER BY seq")]

    def page(self, before: int | None, kind: str, actor: str, q: str, limit: int = PAGE) -> dict:
        """Returns:
            {rows, broken, kinds, actors, next}: up to limit rows newest
            first below seq before that match kind, actor and the search q
            in item or payload; broken is the first broken seq of the whole
            chain; next is the before of the following page or None.
        """
        everything = self.rows()
        broken = first_broken(everything)
        found = [row for row in reversed(everything) if (before is None or row["seq"] < before) and (not kind or row["kind"] == kind)
                 and (not actor or row["actor"] == actor) and (not q or q.lower() in f"{row['item']} {row['payload']}".lower())]
        shown = found[:limit]
        return {
            "rows": shown, "broken": broken, "kinds": sorted({row["kind"] for row in everything}), "actors": sorted({row["actor"] for row in everything}),
            "next": shown[-1]["seq"] if len(found) > limit else None,
        }


def json_records(file: Path) -> list[dict]:
    """Returns:
        The dict rows of a JSON Lines file, or the records of a JSON file that
        maps ids to records, such as the jobs ledger or the register, each
        with its id as key unless it carries that id or a key of its own.
    """
    if not file.is_file():
        return []
    if file.suffix == ".jsonl":
        return [row for row in read_jsonl(file) if isinstance(row, dict)]
    data = read_json(file)
    return [row if "key" in row or row.get("id") == key else {"key": key, **row} for key, row in data.items() if isinstance(row, dict)] if isinstance(data, dict) else []


def is_json(file: Path) -> bool:
    return file.suffix in (".json", ".jsonl")


def changed_at(file: Path) -> float:
    """Returns:
        The newest mtime of file and its SQLite write-ahead log.
    """
    wal = file.with_name(f"{file.name}-wal")
    return max(path.stat().st_mtime for path in (file, wal) if path.is_file())


class Auditing:
    def stores(self) -> dict[str, tuple[Path, str]]:
        """Returns:
            Per hub store of requirement 242 its file and the tool that
            creates it.
        """
        return {
            "audit": (self.audit.file, "the hub on start"),
            "gates": (self.kept / GATES_DB, "kvb-check-gate gates.py"),
            "review": (self.council / "review.sqlite3", "kvb-code-review review.py"),
            "security-accepted": (self.council / "security-accepted.jsonl", "kvb-check-security security.py accept"),
            "aware": (self.council / "aware.sqlite3", "kvb-git-merge-fix aware.py"),
            "flows": (self.flows.file, "the hub on start"),
            "people": (self.humans.file, "the hub on start"),
            "jobs": (self.jobs.file, "the hub with its first runner job"),
            "register": (self.council / REGISTER, "kvb-org-rasci rasci.py"),
        }

    def records_of(self, file: Path) -> list[dict]:
        """Returns:
            json_records() of the JSON store file; of the job ledger with the
            jobs its archive holds, oldest first.
        """
        if file != self.jobs.file:
            return json_records(file)
        with self.jobs.changed:
            found, moved = json_records(file), self.jobs.moved
        by_id = {**moved, **{row["id" if "id" in row else "key"]: row for row in found}}
        return [job for _, job in sorted(by_id.items(), key=lambda entry: ("created_ts" in entry[1], entry[1].get("created_ts"), entry[0]))]

    def store_list(self) -> list[dict]:
        """Returns:
            One {name, file, rows, changed} per store, in stores() order; a
            store whose file does not exist yet also carries created_by.
        """
        listed = []
        for name, (file, creator) in self.stores().items():
            entry = {"name": name, "file": file.name, "rows": 0, "changed": None}
            if not file.is_file():
                listed.append({**entry, "created_by": creator})
                continue
            try:
                listed.append({**entry, "rows": len(self.records_of(file)) if is_json(file) else datapages.sqlite_rows(file), "changed": changed_at(file)})
            except (sqlite3.Error, OSError, ValueError) as error:
                listed.append({**entry, "changed": changed_at(file), "problem": str(error)[:200]})
        return listed

    def audit_page(self, query: dict[str, list[str]]) -> dict:
        def one(key: str) -> str:
            return (query.get(key) or [""])[0]

        before = one("before")
        if before and not before.isdigit():
            raise ToolError("before: takes a row number")
        return self.audit.page(int(before) if before else None, one("kind"), one("actor"), one("q")[:200])

    def file_audit(self, query: dict[str, list[str]]) -> dict:
        """Returns:
            {digest, rows}: the audit rows of the file whose
            foldreasons.file_digest() query names in digest, newest first,
            each {actor, ts, action, digest, path, card, title}; none for a
            file no card decided.
        """
        named = (query.get("digest") or [""])[0]
        if not SHA256.fullmatch(named):
            raise ToolError("digest: takes a sha256 hex digest")
        rows = []
        for row in self.audit.item_rows(file_item(named)):
            payload = json.loads(row["payload"])
            rows.append({"actor": row["actor"], "ts": row["ts"], "action": payload["action"], "digest": named, "path": payload["path"], "card": payload["card"], "title": payload["title"]})
        return {"digest": named, "rows": rows}

    def data_view(self, query: dict[str, list[str]]) -> dict:
        """Args:
            query: db names a store; table, offset, q, key and f.<column>
                page one table (datapages.wanted()).

        Returns:
            {stores} of store_list() without a db in query; {db, tables} with
            the first page of each table of that store without a table; else
            {db, table, **page} of datapages.sqlite_page() for that table,
            filtered and searched over all its rows. Reads only, never writes
            a store.
        """
        name = (query.get("db") or [""])[0]
        found = self.stores()
        if not name:
            return {"stores": self.store_list()}
        if name not in found:
            raise ToolError(f"db: one of {', '.join(found)}")
        file = found[name][0]
        table = (query.get("table") or [""])[0]
        try:
            pages = datapages.store_pages(file, self.records_of(file) if is_json(file) else None, table, datapages.wanted(query), CELL)
        except (sqlite3.Error, OSError) as error:
            raise ToolError(f"{name}: {error}") from None
        return {"db": name, "table": table, **pages.get(table, datapages.EMPTY)} if table else {"db": name, "tables": pages}
