from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ToolError

PAGE_ROWS = 200
KEY_ROWS = 10000
TEXT_LIMIT = 200
FILTER = "f."
JSON_TABLE = "rows"
WITHOUT_ROWID = re.compile(r"\bWITHOUT\s+ROWID\b", re.IGNORECASE)


@dataclass(frozen=True)
class Wanted:
    """Args:
        offset: the first row of the page in newest-first order.
        q: a text any column of a row holds, case ignored; "" for every row.
        filters: per column a text that column holds, case ignored.
        key: the key of a row the page must reach, "" for none.
    """

    offset: int = 0
    q: str = ""
    filters: dict[str, str] = field(default_factory=dict)
    key: str = ""


def wanted(query: dict[str, list[str]]) -> Wanted:
    """Args:
        query: the parsed query of /api/data: offset, q, key and one f.<column> per column filter.

    Returns:
        The page it asks for; a blank filter is left out.
    """
    def one(name: str) -> str:
        return (query.get(name) or [""])[0]

    offset = one("offset")
    if offset and not offset.isdigit():
        raise ToolError("offset: takes a row number")
    texts = {name: one(name) for name in ("q", "key")}
    filters = {name[len(FILTER):]: values[0] for name, values in query.items() if name.startswith(FILTER) and values and values[0].strip()}
    if any(len(text) > TEXT_LIMIT for text in (*texts.values(), *filters, *filters.values())):
        raise ToolError(f"q, key and filters: at most {TEXT_LIMIT} characters each")
    return Wanted(int(offset or 0), texts["q"].strip(), {column: text.strip() for column, text in filters.items()}, texts["key"])


def cell(value: object, limit: int) -> object:
    """Returns:
        value for None and numbers, a string cut at limit otherwise; a list or
        dict as its JSON text, bytes as their length.
    """
    if value is None or isinstance(value, (int, float)):
        return value
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    return (value if isinstance(value, str) else json.dumps(value, sort_keys=True))[:limit]


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def ordering(db: sqlite3.Connection, table: str) -> tuple[str, str]:
    """Returns:
        (key, order): the SQL of a row's key and of the newest-first order of
        table: its rowid, or for a table WITHOUT ROWID its primary key, one
        column as itself and several as a JSON array.
    """
    found = db.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone()
    if not found or not WITHOUT_ROWID.search(found[0] or ""):
        return "rowid", "rowid DESC"
    keys = [quoted(row[1]) for row in sorted((row for row in db.execute(f"PRAGMA table_info({quoted(table)})") if row[5]), key=lambda row: row[5])]
    return (keys[0] if len(keys) == 1 else f"json_array({', '.join(keys)})"), ", ".join(f"{key} DESC" for key in keys)


def table_names(db: sqlite3.Connection) -> list[str]:
    return [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def checked(columns: list[str], filters: dict[str, str]) -> None:
    unknown = sorted(set(filters) - set(columns))
    if unknown:
        raise ToolError(f"filter: no column {', '.join(unknown)}")


def matching(columns: list[str], want: Wanted) -> tuple[str, list[str]]:
    """Returns:
        (where, params): the SQL clause keeping the rows that hold q in any
        column and each filter in its column, case ignored; an absent value
        matches nothing.
    """
    text = [f"lower(CAST({quoted(column)} AS TEXT))" for column in columns]
    clauses, params = [], []
    if want.q:
        clauses.append("(" + " OR ".join(f"instr({column}, ?) > 0" for column in text) + ")")
        params += [want.q.lower()] * len(columns)
    for column, value in want.filters.items():
        clauses.append(f"instr({text[columns.index(column)]}, ?) > 0")
        params.append(value.lower())
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def reach(keys: list[str], key: str, offset: int) -> tuple[int, int, int | None]:
    """Args:
        keys: the keys of the matching rows, newest first, at most KEY_ROWS.
        key: the row the page must reach, "" for none.

    Returns:
        (offset, limit, found): the page from offset; for a key among keys
        every page from the first through the one holding it and found its
        position, else found None.
    """
    if key and key in keys:
        found = keys.index(key)
        return 0, (found // PAGE_ROWS + 1) * PAGE_ROWS, found
    return offset, PAGE_ROWS, None


def sqlite_page(db: sqlite3.Connection, table: str, want: Wanted, limit: int) -> dict:
    """Args:
        db: a read-only connection.
        limit: the cut of a long cell.

    Returns:
        {columns, count, matched, offset, keys, rows, found}: count every row
        of table, matched those want keeps, and from offset the page of keys
        and rows newest first; found the position of want.key, None when it is
        not among the matching rows.
    """
    if table not in table_names(db):
        raise ToolError(f"table: one of {', '.join(table_names(db))}")
    key, order = ordering(db, table)
    columns = [row[1] for row in db.execute(f"PRAGMA table_info({quoted(table)})")]
    checked(columns, want.filters)
    where, params = matching(columns, want)
    count = db.execute(f"SELECT COUNT(*) FROM {quoted(table)}").fetchone()[0]
    matched = db.execute(f"SELECT COUNT(*) FROM {quoted(table)}{where}", params).fetchone()[0] if where else count
    keys = [str(row[0]) for row in db.execute(f"SELECT {key} FROM {quoted(table)}{where} ORDER BY {order} LIMIT ?", (*params, KEY_ROWS))] if want.key else []
    offset, size, found = reach(keys, want.key, want.offset)
    cursor = db.execute(f"SELECT {key}, * FROM {quoted(table)}{where} ORDER BY {order} LIMIT ? OFFSET ?", (*params, size, offset))
    rows = cursor.fetchall()
    return {"columns": [column[0] for column in cursor.description[1:]], "count": count, "matched": matched, "offset": offset,
            "keys": [str(row[0]) for row in rows], "rows": [[cell(value, limit) for value in row[1:]] for row in rows], "found": found}


def record_key(record: dict, at: int) -> str:
    """Returns:
        The key of a JSON record: its id or key, else its line number from 1.
    """
    for name in ("id", "key"):
        if isinstance(record.get(name), (str, int)) and not isinstance(record.get(name), bool):
            return str(record[name])
    return str(at)


def holds(value: object, text: str) -> bool:
    return value is not None and text in str(value).lower()


def json_page(records: list[dict], want: Wanted, limit: int) -> dict:
    """Args:
        records: the dict rows of a JSON store in file order.
        limit: the cut of a long cell.

    Returns:
        What sqlite_page() returns, for the one table of a JSON store, its
        columns every key any record holds.
    """
    columns = sorted({name for record in records for name in record})
    checked(columns, want.filters)
    newest = [(record_key(record, at), [cell(record.get(name), limit) for name in columns]) for at, record in reversed(list(enumerate(records, 1)))]
    needle = want.q.lower()
    wanted_columns = [(columns.index(column), text.lower()) for column, text in want.filters.items()]
    hits = [(key, row) for key, row in newest if (not needle or any(holds(value, needle) for value in row)) and all(holds(row[at], text) for at, text in wanted_columns)]
    offset, size, found = reach([key for key, _ in hits[:KEY_ROWS]], want.key, want.offset)
    page = hits[offset:offset + size]
    return {"columns": columns, "count": len(records), "matched": len(hits), "offset": offset, "keys": [key for key, _ in page], "rows": [row for _, row in page], "found": found}


EMPTY = {"columns": [], "count": 0, "matched": 0, "offset": 0, "keys": [], "rows": [], "found": None}


def connect(file: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True, timeout=5)


def sqlite_rows(file: Path) -> int:
    """Returns:
        The rows of every table of a SQLite store, read through a read-only
        connection.
    """
    db = connect(file)
    try:
        return sum(db.execute(f"SELECT COUNT(*) FROM {quoted(name)}").fetchone()[0] for name in table_names(db))
    finally:
        db.close()


def store_pages(file: Path, records: list[dict] | None, table: str, want: Wanted, limit: int) -> dict:
    """Args:
        file: a store's file.
        records: its records for a JSON store, None for SQLite.
        table: the one table to page, "" for the first page of each.
        limit: the cut of a long cell.

    Returns:
        {table: sqlite_page()} per table without table, else the page of that
        table; {} for a store that does not exist yet or holds no record.
    """
    if records is not None:
        if table and table != JSON_TABLE:
            raise ToolError(f"table: {JSON_TABLE}")
        return {JSON_TABLE: json_page(records, want, limit)} if records else {}
    if not file.is_file():
        return {}
    db = connect(file)
    try:
        return {name: sqlite_page(db, name, want, limit) for name in ([table] if table else table_names(db))}
    finally:
        db.close()
