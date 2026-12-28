from __future__ import annotations

import json
import tempfile
import unittest.mock
from pathlib import Path

from _acks_support import EARLY, NOW, T
from kvb_orchestrator import receipts, records

mock = unittest.mock


class TestReceiptNames(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / receipts.NAMES

    def sessions(self, store: receipts.ReceiptNames) -> set[str]:
        return {entry["session"] for entry in store.entries}

    def test_a_session_gone_longer_than_kept_loses_its_entries_and_comes_back_when_sighted_again(self):
        store = receipts.ReceiptNames(self.file)
        receipts.session_directory(store, {"s1": {"name": "One"}, "s2": {"name": "Two"}}, NOW)
        receipts.session_directory(store, {"s1": {"name": "One"}}, NOW + receipts.KEPT)
        self.assertEqual(self.sessions(store), {"s1", "s2"})
        names = receipts.session_directory(store, {"s1": {"name": "One"}}, NOW + receipts.KEPT + 1)
        self.assertEqual((self.sessions(store), names.aliases("Two")), ({"s1"}, set()))
        again = receipts.ReceiptNames(self.file)
        self.assertEqual((self.sessions(again), set(again.observed), again.sighted), ({"s1"}, {"s1\x00session"}, {"s1": NOW + receipts.KEPT}))
        receipts.session_directory(again, {"s2": {"name": "Two"}}, NOW + receipts.KEPT + 2)
        self.assertEqual(self.sessions(again), {"s1", "s2"})

    def test_a_sighting_is_stored_at_most_every_step(self):
        store = receipts.ReceiptNames(self.file)
        receipts.session_directory(store, {"s1": {"name": "One"}}, NOW)
        with mock.patch.object(store, "save", wraps=store.save) as saves:
            receipts.session_directory(store, {"s1": {"name": "One"}}, NOW + receipts.STEP - 1)
            self.assertEqual((saves.call_count, store.sighted), (0, {"s1": NOW}))
            receipts.session_directory(store, {"s1": {"name": "One"}}, NOW + receipts.STEP)
        self.assertEqual((saves.call_count, store.sighted), (1, {"s1": NOW + receipts.STEP}))

    def test_past_the_entry_cap_the_sessions_sighted_longest_ago_go_first_and_the_file_stays_readable(self):
        with mock.patch.object(receipts, "ENTRIES", 3):
            store = receipts.ReceiptNames(self.file)
            for n in range(5):
                receipts.session_directory(store, {f"s{n}": {"name": f"N{n}"}}, NOW + n)
        self.assertEqual(self.sessions(store), {"s2", "s3", "s4"})
        crowd = {f"{n:0128d}": {"name": "N" * receipts.NAME_CHARS} for n in range(receipts.ENTRIES + 500)}
        store = receipts.ReceiptNames(self.file)
        receipts.session_directory(store, {**crowd, "long": {"name": "N" * (receipts.NAME_CHARS + 1)}}, NOW + 10)
        self.assertEqual(len(store.entries), receipts.ENTRIES)
        self.assertNotIn("long", self.sessions(store))
        self.assertLess(self.file.stat().st_size, records.JSON_LIMIT // 2)
        self.assertEqual(len(receipts.ReceiptNames(self.file).entries), receipts.ENTRIES)

    def test_a_store_with_malformed_values_keeps_only_its_valid_entries(self):
        good = {"session": "s1", "name": "One", "first_seen": EARLY, "source": "session"}
        self.file.write_text(json.dumps({
            "entries": [
                good, {**good, "session": 7}, {**good, "session": ""}, {**good, "name": ["One"]}, {**good, "first_seen": "soon"},
                {**good, "first_seen": True}, {**good, "first_seen": float("nan")}, {**good, "source": None}, {**good, "extra": 1}, "junk",
                {**good, "session": "bad id!"}, {**good, "session": "s" * 129}, {**good, "name": "N" * (receipts.NAME_CHARS + 1)},
            ],
            "observed": {"s1\x00session": "One", "s2\x00session": ["Two"], "bad id!\x00session": "X", "s4\x00session": "N" * (receipts.NAME_CHARS + 1)},
            "sighted": {"s1": T + 1e6, "s2": "x", "s3": None, "bad id!": EARLY},
        }), encoding="utf-8")
        store = receipts.ReceiptNames(self.file)
        self.assertEqual((store.entries, store.observed, store.sighted), ([good], {"s1\x00session": "One"}, {"s1": T + 1e6}))
        names = receipts.session_directory(store, {"s2": {"name": "Two"}, "bad id!": {"name": "X"}, "s3": {"name": 3}}, T)
        self.assertEqual((names.at("s1", T), names.at("s2", T), names.aliases("X"), names.at("s3", T)), ("One", "Two", set(), ""))
        self.assertEqual((store.sighted["s1"], receipts.ReceiptNames(self.file).sighted["s1"]), (T, T))
        self.file.write_text(json.dumps(["not", "a", "store"]), encoding="utf-8")
        self.assertEqual(receipts.ReceiptNames(self.file).payload(), {"entries": [], "observed": {}, "sighted": {}})


class TestReceiptReads(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / receipts.READS

    def test_rows_covered_at_the_first_pass_of_a_process_keep_no_time_and_later_ones_their_first_sighting_across_restarts(self):
        reads = receipts.ReceiptReads(self.file)
        reads.see({("s2", T + 1)}, NOW, T, True)
        reads.see({("s2", T + 1), ("s2", T + 2)}, NOW + 15, T, True)
        reads.see({("s2", T + 1), ("s2", T + 2)}, NOW + 30, T, True)
        self.assertEqual(reads.listed(NOW + 99), {("s2", T + 1): None, ("s2", T + 2): NOW + 15})
        again = receipts.ReceiptReads(self.file)
        self.assertEqual(again.listed(NOW + 99), reads.listed(NOW + 99))
        again.see({("s2", T + 2), ("s3", T + 2)}, NOW + 45, T + 2, True)
        again.see({("s4", T + 3), ("s5", T + 1)}, NOW + 60, T + 2, True)
        self.assertEqual(again.listed(NOW + 99), {("s2", T + 2): NOW + 15, ("s3", T + 2): None, ("s4", T + 3): NOW + 60})
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"reads": [["s2", T + 2, NOW + 15], ["s3", T + 2, None], ["s4", T + 3, NOW + 60]]})

    def test_the_baseline_waits_for_a_pass_with_a_fresh_snapshot_and_comes_back_after_a_stale_one(self):
        reads = receipts.ReceiptReads(self.file)
        covered: set[tuple[str, float]] = set()
        for n, fresh in enumerate((False, False, True, True, False, True, True)):
            covered.add(("s7", T + n))
            reads.see(set(covered), NOW + 15 * n, T, fresh)
        self.assertEqual(reads.listed(NOW + 999), {
            ("s7", T): None, ("s7", T + 1): None, ("s7", T + 2): None, ("s7", T + 3): NOW + 45,
            ("s7", T + 4): NOW + 60, ("s7", T + 5): None, ("s7", T + 6): NOW + 90,
        })

    def test_a_pass_after_a_gap_longer_than_two_sighting_intervals_stamps_nothing(self):
        reads = receipts.ReceiptReads(self.file)
        moments = (NOW, NOW + 2 * receipts.SIGHTING, NOW + 2 * receipts.SIGHTING + 3600, NOW + 3 * receipts.SIGHTING + 3600)
        for n, now in enumerate(moments):
            reads.see({("s7", T + k) for k in range(n + 1)}, now, T, True)
        self.assertEqual(reads.listed(NOW + 9999), {("s7", T): None, ("s7", T + 1): moments[1], ("s7", T + 2): None, ("s7", T + 3): moments[3]})

    def test_past_the_entry_cap_the_oldest_rows_go_whole_and_never_come_back_with_a_later_time(self):
        pairs = {("a", T + 1), ("b", T + 2), ("c", T + 2), ("d", T + 3), ("e", T + 4)}
        with mock.patch.object(receipts, "READ_ENTRIES", 3):
            reads = receipts.ReceiptReads(self.file)
            reads.see(set(), NOW, T, True)
            reads.see(pairs, NOW + 15, T, True)
            reads.see(pairs, NOW + 30, T, True)
        self.assertEqual(reads.listed(NOW + 99), {("d", T + 3): NOW + 15, ("e", T + 4): NOW + 15})

    def test_a_store_with_malformed_values_keeps_only_its_valid_entries_and_clamps_a_future_sighting(self):
        self.file.write_text(json.dumps({"reads": [
            ["s1", T, T + 5], ["s1", T + 1, None], ["bad id!", T, T], ["s2", "x", T], ["s3", T, "soon"], ["s4", T, 9e10],
            ["s5", T], ["s6", True, T], ["s7", T, True], [7, T, T], "junk", ["s8", T, T - 1], ["s9", T, T],
        ]}), encoding="utf-8")
        reads = receipts.ReceiptReads(self.file)
        self.assertEqual(reads.listed(NOW), {("s1", T): T + 5, ("s1", T + 1): None, ("s4", T): NOW, ("s9", T): T})
        reads.see(set(), NOW, T, True)
        self.assertEqual(receipts.ReceiptReads(self.file).listed(9e10), {("s1", T): T + 5, ("s1", T + 1): None, ("s4", T): NOW, ("s9", T): T})
        self.file.write_text(json.dumps(["not", "a", "store"]), encoding="utf-8")
        self.assertEqual(receipts.ReceiptReads(self.file).listed(NOW), {})


if __name__ == "__main__":
    unittest.main()
