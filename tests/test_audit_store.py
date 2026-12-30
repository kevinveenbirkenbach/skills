from __future__ import annotations

import contextlib
import importlib
import sqlite3
import tempfile
import unittest.mock
from collections.abc import Iterator
from pathlib import Path

importlib.import_module("hub_support")
from kvb_orchestrator import audit


class TestAuditChain(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = audit.Audit(Path(tmp.name) / audit.AUDIT_DB)
        for index in range(4):
            self.store.append("decision.created" if index % 2 else "score.set", f"agent-{index % 2}", f"decision:{index}", {"n": index, "text": f"row {index}"})

    def test_an_intact_chain_has_no_broken_row(self):
        rows = self.store.rows()
        self.assertEqual([row["seq"] for row in rows], [1, 2, 3, 4])
        self.assertEqual(rows[0]["prev"], audit.GENESIS)
        self.assertEqual([row["prev"] for row in rows[1:]], [row["hash"] for row in rows[:-1]])
        self.assertIsNone(audit.first_broken(rows))

    def test_rows_are_append_only_and_an_altered_row_is_named(self):
        with sqlite3.connect(self.store.file) as db:
            for statement in ("UPDATE audit SET payload = '{}' WHERE seq = 2", "DELETE FROM audit WHERE seq = 2"):
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(statement)
        with sqlite3.connect(self.store.file) as db:
            db.execute("DROP TRIGGER audit_no_update")
            db.execute("UPDATE audit SET payload = '{\"n\": 99}' WHERE seq = 3")
        self.assertEqual(audit.first_broken(self.store.rows()), 3)
        self.assertEqual(self.store.page(None, "", "", "")["broken"], 3)

    def test_page_is_newest_first_filters_and_pages(self):
        first = self.store.page(None, "", "", "", limit=3)
        self.assertEqual(([row["seq"] for row in first["rows"]], first["next"]), ([4, 3, 2], 2))
        self.assertEqual([row["seq"] for row in self.store.page(first["next"], "", "", "", limit=3)["rows"]], [1])
        self.assertEqual([row["seq"] for row in self.store.page(None, "score.set", "", "")["rows"]], [3, 1])
        self.assertEqual([row["seq"] for row in self.store.page(None, "", "agent-1", "")["rows"]], [4, 2])
        self.assertEqual([row["seq"] for row in self.store.page(None, "", "", "ROW 2")["rows"]], [3])
        self.assertEqual(self.store.page(None, "", "", "")["kinds"], ["decision.created", "score.set"])

    def steps(self, kind: str) -> int:
        """Returns:
            How many instructions the store runs for one last_seq(kind).
        """
        ran = []
        reading = self.store.reading

        @contextlib.contextmanager
        def counted() -> Iterator[sqlite3.Connection]:
            with reading() as db:
                db.set_progress_handler(lambda: ran.append(1), 1)
                yield db

        with unittest.mock.patch.object(self.store, "reading", counted):
            self.store.last_seq(kind)
        return len(ran)

    def test_the_newest_row_of_a_kind_is_found_without_a_look_at_the_others(self):
        self.assertEqual([self.store.last_seq(kind) for kind in ("score.set", "decision.created", "passkey.on")], [3, 4, 0])
        self.assertEqual(self.store.last_seq("score.set", 3), 1)
        before = [self.steps(kind) for kind in ("score.set", "passkey.on")]
        self.store.extend("decision.created", "agent-1", [(f"decision:{index}", {}) for index in range(500)])
        self.assertEqual([self.steps(kind) for kind in ("score.set", "passkey.on")], before)


if __name__ == "__main__":
    unittest.main()
