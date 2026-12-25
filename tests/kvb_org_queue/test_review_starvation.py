"""Exercise what a review books and when it may hold the line (requirement 428)."""

from __future__ import annotations

import json
import sys
from unittest import TestCase, main, mock

from kvb_org_queue.support import CHILD, NOW, everywhere, history_row
from kvb_org_queue.test_measured import SAMPLE, Measured

SIGNATURE = "pr4401: review.py held-base"
MEASURED = ((12.9, 4.8, 2.6, 3.6), (25.7, 10.3, 2.8, 3.1), (20.7, 7.2, 2.9, 3.0), (35.1, 31.6, 3.4, 3.6), (5.6, 20.0, 2.9, 2.8))
CAP = 51.2


def reviewed(seq: int, taken: tuple[float, float, float, float], **fields: object) -> dict:
    """Args:
        seq: the run's place, the oldest first.
        taken: RAM used and booked, then CPU used and booked, in percent.
        fields: any row field.
    """
    ram, booked_ram, cpu, booked_cpu = taken
    return history_row(seq, kind="review", signature=SIGNATURE, end=NOW - 1000 + seq, tree_ram=ram, tree_cpu=cpu,
                       predicted={"ram": booked_ram, "cpu": booked_cpu}, **fields)


def measured() -> list[dict]:
    return [reviewed(n, taken) for n, taken in enumerate(MEASURED)]


class Reviews(Measured):
    def pass_of(self, entries: list[dict], rows: list[dict], available: float, drain: str | None = None) -> tuple[dict, str | None]:
        """Args:
            entries: the queue entries.
            rows: the history rows learned from.
            available: MemAvailable in percent; the rest counts as load.
            drain: the entry the pass before drained for.

        Returns:
            (the verdicts, the entry the next pass drains for).
        """
        signatures, kinds = self.queue.history.learn(rows, NOW, self.cfg)
        load = {"ram": 100.0 - available, "cpu": 10.0}
        poll = self.queue.Poll(118.0, NOW, signatures, kinds, {}, load, drain, target=None, memory={**SAMPLE, "available": available}, granted=None, hot=None)
        verdicts, drained, _ = self.queue.decide(self.cfg, entries, poll)
        return verdicts, drained

    def review(self, seq: int, **fields: object) -> dict:
        return self.entry(seq, **{"kind": "review", "aliases": [SIGNATURE], "workdir": f"/w{seq}", **fields})

    def booked(self, entry: dict, rows: list[dict]) -> float:
        signatures, kinds = self.queue.history.learn(rows, NOW, self.cfg)
        return self.queue.need_of(self.cfg, entry, signatures, kinds)["ram"]


class TestMargin(Reviews, TestCase):
    def test_a_cpu_overshoot_never_raises_the_ram_margin(self):
        history = self.queue.history
        self.assertEqual(history.margin(measured(), "ram"), 1.0)
        self.assertGreater(history.margin(measured(), "cpu"), 1.0)
        self.assertAlmostEqual(self.booked(self.review(1), measured()), history.p95([ram for ram, *_ in MEASURED]))

    def test_a_ram_overshoot_still_raises_it_and_leaves_the_cpu_margin_alone(self):
        rows = [reviewed(1, (30.0, 20.0, 3.0, 3.0))]
        self.assertEqual((self.queue.history.margin(rows, "ram"), self.queue.history.margin(rows, "cpu")), (1.5, 1.0))

    def test_a_run_that_took_a_quarter_of_its_booked_ram_lowers_the_ram_margin_alone(self):
        history = self.queue.history
        rows = [reviewed(1, (30.0, 20.0, 4.5, 3.0)), reviewed(2, (10.0, 40.0, 3.0, 3.0))]
        self.assertEqual([(history.margin(rows[:n], "ram"), history.margin(rows[:n], "cpu")) for n in (1, 2)], [(1.5, 1.5), (1.0, 1.5)])

    def test_the_review_that_waited_two_hours_starts_at_58_percent_available(self):
        self.assertEqual(self.pass_of([self.review(1)], measured(), 58.0)[0], {"test-1": None})

    def test_negative_control_one_margin_over_both_resources_books_66_percent_and_starves_it(self):
        history = self.queue.history

        def largest(rows: list[dict], _resource: str) -> float:
            value = history.MARGIN[0]
            for row in sorted(rows, key=lambda r: r["end"]):
                value = min(history.MARGIN[1], max(history.MARGIN[0], value * max(history.ratio(row, resource) for resource in history.MARGINS)))
            return value

        with mock.patch.object(history, "margin", largest):
            verdicts, _ = self.pass_of([self.review(1)], measured(), 58.0)
        self.assertEqual(verdicts, {"test-1": "review RAM floor 20 %: books 66 % of 58 % available"})

    def test_a_run_the_floor_cut_short_teaches_nothing_and_one_its_own_cap_ended_does(self):
        cut = [reviewed(n, (3.0, 5.0, 1.0, 1.0), capped={"floor": 20.0, "available": 12.0, "rss": 1}) for n in range(5, 10)]
        ended = reviewed(10, (CAP, 30.0, 3.0, 3.0), capped={"max_gb": 32.0, "rss": 1})
        learnable = self.queue.learnable([*measured(), *cut, ended])
        self.assertEqual(learnable, [*measured(), ended])
        self.assertEqual(self.booked(self.review(1), self.queue.learnable([*measured(), *cut])), self.booked(self.review(1), measured()))
        self.assertGreater(self.booked(self.review(1), learnable), self.booked(self.review(1), measured()))


class TestCap(Reviews, TestCase):
    def overshot(self) -> list[dict]:
        return [reviewed(n, (38.0, 19.0, 3.0, 3.0)) for n in range(5)]

    def test_a_hold_with_a_memory_cap_never_books_more_than_the_cap(self):
        self.assertEqual(self.booked(self.review(1, cap_ram=CAP), self.overshot()), CAP)
        self.assertEqual(self.booked(self.review(1, cap_ram=CAP), []), CAP)

    def test_negative_control_without_a_cap_the_margin_and_the_budget_stand(self):
        self.assertEqual(self.booked(self.review(1), self.overshot()), 76.0)
        self.assertEqual(self.booked(self.review(1), []), self.cfg["budget_percent"]["ram"])

    def test_a_job_whose_ram_a_daemon_may_hold_books_what_it_learned_whatever_its_cap(self):
        rows = [history_row(n, kind="deploy", signature="w: make deploy") for n in range(5)]
        self.assertEqual(self.booked(self.entry(1, kind="deploy", aliases=["w: make deploy"], cap_ram=5.0), rows), 10.0)

    def test_a_limit_of_the_kind_also_binds_what_a_command_nobody_ran_yet_starts_with(self):
        seed = {"seed_ram": 32.0}
        for start, rows, unbound in ((seed, measured(), 32.0), (seed, [], 32.0), ({}, [], CAP)):
            for limits, expected in (({}, unbound), ({"review": 20.0}, 20.0)):
                with self.subTest(start=start, runs=len(rows), limits=limits):
                    self.cfg["ram_cap_percent"] = limits
                    self.assertEqual(self.booked(self.review(1, aliases=["new: review.py held-base"], cap_ram=CAP, **start), rows), expected)

    def test_a_real_hold_stores_the_ram_its_cap_and_its_seed_name(self):
        seen = self.base / "seen.json"
        bounds = ("--max-gb", "8", "--seed-gb", "4")
        self.run_queue("hold", "--kind", "test", "--task", "work/a", "--session", "s1", *bounds, "--", sys.executable, "-c", CHILD, str(self.root / "queue.json"), str(seen))
        [entry] = json.loads(seen.read_text(encoding="utf-8"))
        gigabyte = 100 * 1024**2 / 16_000_000
        self.assertAlmostEqual(entry["cap_ram"], 8 * gigabyte)
        self.assertAlmostEqual(entry["seed_ram"], 4 * gigabyte)

    def test_a_hold_without_either_stores_none(self):
        with everywhere(self.queue, "host_ram", return_value=100 * 1024**3):
            self.assertEqual(self.queue.ram_bounds(None, None), {})
            self.assertEqual(self.queue.ram_bounds(None, 32.0), {"cap_ram": 32.0})


class TestLine(Reviews, TestCase):
    def setUp(self):
        super().setUp()
        self.rows = [
            *measured(),
            *(history_row(20 + n, kind="review", signature="small: review.py held-base", end=NOW - 500 + n, tree_ram=2.0, tree_cpu=1.0) for n in range(5)),
            *(history_row(40 + n, kind="test", signature="w: pytest", minutes=1, end=NOW - 300 + n, tree_ram=1.0, tree_cpu=1.0) for n in range(5)),
            *(history_row(60 + n, kind="review", signature="run: review.py held-base", minutes=10, end=NOW - 200 + n, tree_ram=12.0, tree_cpu=2.0) for n in range(5)),
            *(history_row(80 + n, kind="test", signature="big: pytest", minutes=10, end=NOW - 100 + n, tree_ram=60.0, tree_cpu=1.0) for n in range(5)),
        ]

    def running(self, **fields: object) -> dict:
        """Args:
            fields: any field of the job that runs since a minute, booked
                with 12 percent of the RAM and 10 minutes.
        """
        return self.entry(1, kind="review", status="active", workdir="/a", granted=NOW - 60, aliases=["run: review.py held-base"], footprint={"ram": 12.0, "cpu": 2.0}, **fields)

    def waiting(self) -> list[dict]:
        small = self.review(3, aliases=["small: review.py held-base"])
        test = self.entry(4, kind="test", aliases=["w: pytest"], workdir="/t")
        return [self.review(2, fits_since=NOW - 60), small, test]

    def test_an_older_review_at_the_floor_keeps_its_slot_from_a_later_one_and_lets_a_short_test_pass(self):
        entries = [self.running(), *self.waiting()]
        first, drained = self.pass_of(entries, self.rows, 50.0)
        self.assertEqual((first["test-2"], drained), ("review RAM floor 20 %: books 33 % of 50 % available", "test-2"))
        verdicts, _ = self.pass_of(entries, self.rows, 50.0, drained)
        self.assertEqual(verdicts, {"test-2": first["test-2"], "test-3": "drained for test-2", "test-4": None})

    def test_negative_control_without_the_drain_the_later_review_takes_the_slot(self):
        self.assertIsNone(self.pass_of([self.running(), *self.waiting()], self.rows, 50.0)[0]["test-3"])

    def test_a_review_no_ending_job_can_help_reserves_nothing(self):
        verdicts, drained = self.pass_of(self.waiting(), self.rows, 50.0, "test-2")
        self.assertEqual((verdicts["test-3"], verdicts["test-4"], drained), (None, None, None))

    def test_a_hotfix_review_no_ending_job_can_help_holds_nobody_back(self):
        _, *others = self.waiting()
        verdicts, drained = self.pass_of([self.review(2, hotfix="hotfix/x"), *others], self.rows, 50.0)
        self.assertEqual((verdicts["test-3"], verdicts["test-4"], drained), (None, None, None))

    def test_a_running_job_gives_back_what_it_holds_once_it_settled_never_what_it_booked(self):
        for held, expected in ((1.0, (None, None, None)), (None, ("drained for test-2", None, "test-2"))):
            with self.subTest(held=held):
                settled = self.running(**{self.queue.SETTLED: True, self.queue.HELD_RAM: held})
                verdicts, drained = self.pass_of([settled, *self.waiting()], self.rows, 45.0, "test-2")
                self.assertEqual((verdicts["test-3"], verdicts["test-4"], drained), expected)

    def test_a_reading_that_moves_around_the_floor_never_costs_the_waiting_head_its_place(self):
        entries = [self.running(), *self.waiting()[:2]]
        for available, expected in ((41.4, ("drained for test-2", "test-2")), (40.6, ("drained for test-2", "test-2")), (37.0, (None, None))):
            with self.subTest(available=available):
                verdicts, drained = self.pass_of(entries, self.rows, available, "test-2")
                self.assertEqual((verdicts["test-3"], drained), expected)

    def long(self) -> tuple[dict, list[dict]]:
        """Returns:
            (a waiting test of two hours, the history that says so).
        """
        runs = (history_row(200 + n, kind="test", signature="long: pytest", minutes=120, end=NOW - 50 + n, tree_ram=8.0, tree_cpu=1.0) for n in range(5))
        return self.entry(4, kind="test", aliases=["long: pytest"], workdir="/l"), [*self.rows, *runs]

    def test_a_long_job_never_takes_the_memory_a_review_at_the_floor_waits_for(self):
        long, rows = self.long()
        verdicts, _ = self.pass_of([self.running(), self.waiting()[0], long], rows, 50.0, "test-2")
        self.assertEqual(verdicts["test-4"], "drained for test-2")

    def test_a_review_that_waits_for_a_review_slot_lets_a_long_job_start_and_goes_first_once_one_is_free(self):
        long, rows = self.long()
        for urgent in ({}, {"hotfix": "hotfix/x"}):
            with self.subTest(urgent=urgent):
                head, second = self.review(2, **urgent), {**self.running(), "id": "test-9", "workdir": "/i"}
                verdicts, drained = self.pass_of([self.running(), second, head, long], rows, 50.0, "test-2")
                self.assertEqual((verdicts, drained), ({"test-2": "review slots 2/2", "test-4": None}, "test-2"))
                self.assertEqual(next(iter(self.pass_of([second, head, long], rows, 55.0, "test-2")[0].items())), ("test-2", None))

    def test_two_reviews_never_start_on_the_same_free_memory(self):
        pair = [self.review(n, aliases=["run: review.py held-base"]) for n in (2, 3)]
        verdicts, _ = self.pass_of(pair, self.rows, 40.0)
        self.assertEqual(verdicts, {"test-2": None, "test-3": "review RAM floor 20 %: books 12 % of 28 % available"})

    def test_a_review_no_ending_job_can_help_leaves_the_draining_to_the_next_job(self):
        settled = self.running(**{self.queue.SETTLED: True, self.queue.HELD_RAM: 1.0})
        big = self.entry(5, kind="test", aliases=["big: pytest"], workdir="/b")
        verdicts, drained = self.pass_of([settled, self.review(2), big], self.rows, 50.0)
        self.assertEqual((verdicts["test-5"], drained), ("would reach 110 % RAM > 100 %", "test-5"))


if __name__ == "__main__":
    main()
