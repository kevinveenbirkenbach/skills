from __future__ import annotations

import contextlib
import sqlite3
import time
import unittest

from review_support import STORE, ReviewCase, git, store_module

RECEIPT = {"place": "cloud", "sender": "reader@example.invalid", "receipt": "0" * 64}


class TestOrigin(ReviewCase):
    def stored(self, query: str) -> list[tuple]:
        with contextlib.closing(sqlite3.connect(self.root / STORE)) as db:
            return db.execute(query).fetchall()

    def imported(self, lens: str, at: float) -> None:
        """Args:
            lens: a judging lens whose answers are marked as taken in with a receipt.
            at: when the receipt was taken in.
        """
        before = {key for key, in self.stored("SELECT key FROM records WHERE section = 'files'")}
        self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", lens)
        self.record(lens, [])
        keys = {key for key, in self.stored("SELECT key FROM records WHERE section = 'files'")} - before
        self.assertTrue(keys)
        store = store_module()
        with store.opened(self.root / STORE) as connection:
            store.written(connection, "origins", [(key, RECEIPT, None) for key in keys], at=at)

    def stamped(self) -> dict:
        self.ok("stamp", "--repo", str(self.repo), "--target", self.target)
        store = store_module()
        tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        with store.opened(self.root / STORE) as connection:
            return store.fetched(connection, "clouds", [tree])[tree]["value"]

    def test_a_stamp_names_the_lens_whose_answer_came_with_a_receipt_and_no_other(self):
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        self.imported("legal", time.time() + 3600)
        self.record("standards", [])
        self.assertEqual(self.stamped(), {"head": git(self.repo, "rev-parse", "HEAD").strip(), "lenses": ["legal"]})

    def test_an_answer_given_here_after_the_receipt_counts_as_read_here(self):
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        self.imported("legal", time.time() - 60)
        self.record("standards", [])
        self.assertEqual(self.stamped()["lenses"], [])


if __name__ == "__main__":
    unittest.main()
