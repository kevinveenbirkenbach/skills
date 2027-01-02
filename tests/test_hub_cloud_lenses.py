from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

import _review_runs_fake as fake
from _match_support import MatchCase, git, staged_repo
from kvb_orchestrator import cloudlenses

HEAD, TREE = "a" * 40, "b" * 40
SENDS = "pkgmgr change push /w"


class TestCloudLenses(MatchCase):
    def commit(self) -> tuple[str, str]:
        repo = staged_repo(self.work)
        return self.add(repo), git(repo, "write-tree").strip()

    def shown(self, review: str) -> list[str] | None:
        return self.card(f"review:{review}").get("cloud_lenses")

    def test_a_commit_card_names_each_lens_its_tree_was_read_by_in_the_cloud(self):
        review, tree = self.commit()
        self.assertIsNone(self.shown(review))
        fake.stored(self.council, "clouds", {tree: {"head": HEAD, "lenses": ["standards", "legal"]}}, time.time())
        self.assertEqual(self.shown(review), ["legal", "standards"])

    def test_a_card_names_nothing_for_another_tree_or_a_review_read_here(self):
        review, tree = self.commit()
        fake.stored(self.council, "clouds", {TREE: {"head": HEAD, "lenses": ["legal"]}, tree: {"head": HEAD, "lenses": []}}, time.time())
        self.assertIsNone(self.shown(review))

    def test_a_row_of_another_form_is_left_out_and_the_card_stays(self):
        review, tree = self.commit()
        for value in (["legal"], {"lenses": "legal"}, {"lenses": [1, "<b>", "x" * 41]}):
            with self.subTest(value=value):
                fake.stored(self.council, "clouds", {tree: value}, time.time())
                self.assertIsNone(self.shown(review))
        (self.council / "review.sqlite3").write_bytes(b"no store")
        self.assertIsNone(self.shown(review))


class TestCardThatSends(unittest.TestCase):
    def test_the_newest_stamp_of_a_head_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            council = Path(folder)
            cards = [{"kind": "command", "command": SENDS, "heads": [HEAD]}, {"kind": "ask"}]
            fake.stored(council, "clouds", {TREE: {"head": HEAD, "lenses": ["legal"]}}, 100.0)
            self.assertEqual([card.get("cloud_lenses") for card in cloudlenses.with_lenses(cards, council)], [["legal"], None])
            fake.stored(council, "clouds", {"c" * 40: {"head": HEAD, "lenses": []}}, 200.0)
            self.assertEqual(cloudlenses.with_lenses(cards, council), cards)


if __name__ == "__main__":
    unittest.main()
