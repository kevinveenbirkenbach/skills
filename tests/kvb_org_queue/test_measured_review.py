from __future__ import annotations

import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from review_support import script

from kvb_org_queue.support import NOW, QUEUE, Commands, _load, everywhere, history_row

SAMPLE = {"free_gb": 100.0, "mem": 10.0, "cpu": 10.0}


def review(seq: int, share: float | None, **fields: object) -> dict:
    return history_row(seq, kind="review", signature="review.py held-staged", end=NOW - 1000 + seq, mem_before=0.0, mem_max=90.0,
                       **({} if share is None else {"tree_ram": share, "tree_cpu": 3.0}), **fields)


def waiting(**fields: object) -> dict:
    return {"id": "j1", "status": "waiting", "kind": "review", "workdir": "/new-sidetree", "aliases": ["review.py held-staged"], **fields}


class TestReviewLearning(Commands, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.queue = _load(QUEUE)

    def learn(self, rows: list[dict]) -> tuple[dict, dict]:
        return self.queue.history.learn(self.queue.learnable(rows), NOW, self.cfg)

    def test_a_review_row_without_a_tree_measurement_leaves_the_learned_ram_unchanged(self):
        measured = [review(n, 10.0) for n in range(5)]
        unmeasured = review(9, None)
        self.assertEqual(self.queue.history.used(unmeasured, "mem"), 90.0)
        before, after = self.learn(measured)[1]["review"], self.learn([*measured, unmeasured])[1]["review"]
        self.assertEqual((after["ram_share"], after["runs"]), (before["ram_share"], before["runs"]))
        self.assertEqual(after["ram_share"], 10.0)

    def test_negative_control_a_deploy_row_without_a_tree_measurement_still_learns_the_host_wide_rise(self):
        rows = [history_row(n, kind="deploy", signature="make deploy", end=NOW - n, mem_before=0.0, mem_max=30.0) for n in range(5)]
        self.assertEqual(self.learn(rows)[1]["deploy"]["ram_share"], 30.0)

    def test_negative_control_a_review_row_with_a_tree_measurement_counts(self):
        signatures, kinds = self.learn([review(n, 10.0) for n in range(4)])
        self.assertEqual(kinds["review"]["runs"], 4)
        self.assertEqual(signatures[("review", "review.py held-staged")]["runs"], 4)

    def test_three_large_runs_book_their_weighted_share_and_a_small_run_without_history_books_the_wider_layer(self):
        rows = [review(n, share, subkind="review/l", repository="skills") for n, share in enumerate((6.0, 7.0, 8.0))]
        signatures, kinds = self.learn(rows)
        large = self.queue.footprint(waiting(subkind="review/l", repository="skills"), signatures, kinds)
        small = self.queue.footprint(waiting(subkind="review/s", repository="skills"), signatures, kinds)
        self.assertEqual(large["ram"], 7.25)
        self.assertEqual(small["ram"], 7.25)
        self.assertGreater(small["ram"], self.queue.history.MIN_SHARE_PERCENT)

    def test_negative_control_without_any_history_the_run_books_no_learned_share(self):
        signatures, kinds = self.learn([])
        self.assertIsNone(self.queue.footprint(waiting(subkind="review/s", repository="skills"), signatures, kinds))

    def test_a_new_sidetree_of_a_repository_books_the_pooled_layer_not_the_minimum_share(self):
        rows = [review(n, share, subkind="review/l", repository="skills") for n, share in enumerate((6.0, 7.0, 8.0))]
        signatures, kinds = self.learn(rows)
        entry = waiting(subkind="review/l", repository="skills", workdir="/skills/.state/req-999")
        self.assertEqual(self.queue.footprint(entry, signatures, kinds)["ram"], 7.25)
        other = waiting(subkind="review/m", repository="elsewhere")
        self.assertEqual(self.queue.footprint(other, signatures, kinds)["ram"], 7.25)

    def test_every_sidetree_of_one_origin_repository_names_the_same_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            origin = base / "skills"
            subprocess.run(["git", "init", "-q", str(origin)], check=True)
            for name in ("side-a", "side-b"):
                subprocess.run(["git", "clone", "-q", "--shared", str(origin), str(base / name)], check=True, capture_output=True)
            names = {self.queue.origin(str(base / name)) for name in ("side-a", "side-b")}
            self.assertEqual(names, {"skills"})
            self.assertEqual({self.queue.repository(str(base / name)) for name in ("side-a", "side-b")}, {"side-a", "side-b"})


class TestLensStop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queue = _load(QUEUE)

    def supervised(self, available: float, floor: float | None) -> tuple[tuple[int, dict | None], list, object]:
        gb = self.queue.memcap.GB
        child = subprocess.Popen(["sleep", "3"], start_new_session=True)
        self.addCleanup(child.wait)
        marks: list = []
        cap = self.queue.memcap.Cap(None, floor)
        with (everywhere(self.queue, "POLL_SECONDS", 0.2),
              mock.patch.object(self.queue.standstill, "KILL_GRACE_SECONDS", 0.5),
              everywhere(self.queue, "measure", return_value=SAMPLE),
              everywhere(self.queue, "tree_memory", return_value=(3 * gb, False)),
              mock.patch.object(self.queue.watch, "memory", return_value={"available": available}),
              mock.patch.object(self.queue.cores, "append"),
              everywhere(self.queue, "update", side_effect=lambda entry_id, **fields: marks.append((entry_id, fields))),
              contextlib.redirect_stderr(io.StringIO())):
            result = self.queue.supervise({}, child, [], ("j1", [], Path("/nonexistent"), None), cap)
        return result, marks, cap

    def test_a_lens_is_stopped_when_mem_available_falls_under_the_floor_and_the_row_carries_its_peak(self):
        gb = self.queue.memcap.GB
        (code, _), marks, cap = self.supervised(10.0, 20.0)
        self.assertEqual(code, self.queue.memcap.CAPPED_EXIT)
        hit = [fields[self.queue.memcap.CAPPED] for _, fields in marks if self.queue.memcap.CAPPED in fields]
        self.assertEqual(hit, [{"floor": 20.0, "available": 10.0, "rss": 3 * gb}])
        self.assertIn("MemAvailable fell to 10 %, under the floor 20 %", cap.reason())

    def test_negative_control_enough_available_or_no_floor_runs_the_job_to_its_end(self):
        for available, floor in ((30.0, 20.0), (5.0, None)):
            with self.subTest(available=available, floor=floor):
                (code, _), marks, cap = self.supervised(available, floor)
                self.assertEqual(code, 0)
                self.assertIsNone(cap.hit)
                self.assertFalse(any(self.queue.memcap.CAPPED in fields for _, fields in marks))


class TestSizeBucket(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lenses = script("review_lenses")

    def test_changed_files_name_the_bucket_at_20_and_150(self):
        buckets = [(count, self.lenses.size_bucket(count)) for count in (0, 20, 21, 150, 151, 900)]
        self.assertEqual(buckets, [(0, "s"), (20, "s"), (21, "m"), (150, "m"), (151, "l"), (900, "l")])

    def test_the_hold_names_review_and_the_bucket_as_its_kind(self):
        for count, kind in ((3, "review/s"), (80, "review/m"), (400, "review/l")):
            with self.subTest(files=count):
                hold = self.lenses.hold(["review.py"], "work/a", count, [])
                self.assertEqual(hold[hold.index("--kind") + 1], kind)


if __name__ == "__main__":
    unittest.main()
