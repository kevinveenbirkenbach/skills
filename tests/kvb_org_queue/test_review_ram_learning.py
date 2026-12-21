from __future__ import annotations

import unittest

from kvb_org_queue.support import NOW, Passes, everywhere, history_row, job

SIGNATURE = "w: review.py held-all"
LIMITS = {"load_limits": {"mem_percent": 90, "cpu_percent": 90}}
LIGHT, HEAVY = 2.0, 38.0


def run(seq: int, sub: str, ram: float, **fields: object) -> dict:
    return history_row(seq, kind="review", signature=SIGNATURE, subkind=sub, end=NOW - 1000 + seq, mem_before=20,
                       mem_max=20 + ram, tree_ram=ram, **fields)


def bimodal() -> list[dict]:
    heavy = [run(n, "review/l", HEAVY, predicted={"ram": HEAVY / 2, "cpu": 100}) for n in range(5)]
    light = [run(10 + n, "review/s", LIGHT, predicted={"ram": LIGHT, "cpu": 100}) for n in range(5)]
    return heavy + light


class TestReviewRamPerSubkind(Passes, unittest.TestCase):
    def learned(self, rows: list[dict]) -> tuple[dict, dict]:
        signatures, kinds = self.queue.history.learn(rows, NOW, LIMITS)
        return {**signatures, **self.queue.subkinded(rows, NOW, LIMITS)}, kinds

    def review(self, sub: str) -> dict:
        return {**job(1, kind="review"), "aliases": [SIGNATURE], "subkind": sub}

    def test_a_review_learns_the_p95_and_margin_of_its_own_subkind(self):
        signatures, kinds = self.learned(bimodal())
        self.assertEqual(signatures[("review/s", SIGNATURE)]["margin"], 1.0)
        self.assertEqual(signatures[("review/l", SIGNATURE)]["margin"], 2.0)
        self.assertEqual(self.queue.footprint(self.review("review/s"), signatures, kinds)["ram"], LIGHT)
        self.assertEqual(self.queue.footprint(self.review("review/l"), signatures, kinds)["ram"], HEAVY * 2)

    def test_negative_control_a_subkind_without_enough_runs_books_the_pooled_signature(self):
        signatures, kinds = self.learned(bimodal())
        self.assertEqual(signatures[("review", SIGNATURE)]["margin"], 2.0)
        self.assertEqual(self.queue.footprint(self.review("review/m"), signatures, kinds)["ram"], HEAVY * 2)

    def test_the_queue_learns_the_subkind_stats_beside_the_signature_ones(self):
        self.queue.LEARNED.clear()
        self.addCleanup(self.queue.LEARNED.clear)
        with everywhere(self.queue, "history_rows", return_value=bimodal()):
            signatures, _ = self.queue.learned(LIMITS, NOW)
        self.assertEqual(signatures[("review/s", SIGNATURE)]["runs"], 5)
        self.assertEqual(signatures[("review", SIGNATURE)]["runs"], 10)

    def test_only_review_rows_learn_per_subkind(self):
        rows = [history_row(n, subkind="test/unit", end=NOW - 100 + n) for n in range(5)]
        self.assertEqual(self.queue.subkinded(rows, NOW, LIMITS), {})
        entry = {**job(1, kind="test"), "aliases": ["make test"], "subkind": "test/unit"}
        signatures = {("test/unit", "make test"): {"runs": 9}}
        self.assertIs(self.queue.narrowed(signatures, entry), signatures)


if __name__ == "__main__":
    unittest.main()
