from __future__ import annotations

import contextlib
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path

TIMEOUT = 10


class Database:
    """Args:
        file: the SQLite file, created on first open.
        schema: idempotent statements (CREATE ... IF NOT EXISTS) run once on
            open in one transaction.
    """

    def __init__(self, file: Path, schema: tuple[str, ...]) -> None:
        self.file = file
        self.lock = threading.RLock()
        with self.transaction() as db:
            for statement in schema:
                db.execute(statement)

    def connect(self) -> sqlite3.Connection:
        """Returns:
            A connection that keeps foreign keys and overwrites what it
            deletes, so the file holds nothing of it any more.
        """
        db = sqlite3.connect(self.file, timeout=TIMEOUT)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA secure_delete = ON")
        return db

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Returns:
            A connection under the store's lock that commits when the block
            ends, rolls back when it raises, and closes either way.
        """
        with self.lock, contextlib.closing(self.connect()) as db, db:
            yield db

    @contextlib.contextmanager
    def reading(self) -> Iterator[sqlite3.Connection]:
        with contextlib.closing(self.connect()) as db:
            yield db
