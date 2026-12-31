from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import time
from unittest import TestCase, main, mock

from queue_support import STOPPED, Polls

from kvb_org_queue import support as fixtures

DAY = 86400
NOW = fixtures.NOW


class Council(Polls, fixtures.Commands):
    def setUp(self) -> None:
        super().setUp()
        self.start_polls()
        self.cfg["exclusive_kinds"] = ["deploy"]
        self.write_config()

    def ran(self, name: str, minutes: float) -> list[dict]:
        """Returns:
            Two history rows of the deploy command name that took minutes.
        """
        end = time.time() - 3600
        return [fixtures.history_row(f"{name}-{n}", kind="deploy", signature=name, start=end - 60 * minutes, end=end, minutes=minutes) for n in range(2)]

    def waiting(self, n: int, **fields: object) -> dict:
        return {**self.stored(n, "waiting", workdir=f"/w{n}", claims=[f"/w{n}"], aliases=[f"w: make {n}"]), **self.living(), **fields}

    def running(self, n: int, minutes_ago: float, **fields: object) -> dict:
        return self.stored(n, "active", workdir=f"/w{n}", claims=[f"/w{n}"], aliases=[f"w: make {n}"], granted=time.time() - 60 * minutes_ago, **fields)

    def living(self) -> dict:
        pid, start = self.me
        return {"pid": pid, "pid_start": start}


class TestExpectedWait(Council, TestCase):
    def line(self, **fields: object) -> str | None:
        """Returns:
            wait_line() of a deploy of a worktree of its own.
        """
        arriving = {**self.waiting(9), "task": "work/a", **fields}
        return self.queue.wait_line(self.queue.config(), {key: value for key, value in arriving.items() if key not in ("id", "seq", "polled")}, time.time())

    def test_it_sums_what_the_running_job_has_left_and_what_the_waiting_ones_take(self):
        self.write_history(self.history_file, [*self.ran("w: make 1", 10), *self.ran("w: make 2", 30)])
        self.write_store([self.running(1, 4), self.waiting(2)])
        self.assertEqual(self.line(), "expected wait 36 min: 1 running and 1 waiting before it, as if one ran after another")

    def test_a_job_that_was_never_measured_makes_it_unknown_and_is_named(self):
        self.write_history(self.history_file, self.ran("w: make 1", 10))
        self.write_store([self.running(1, 4), self.waiting(2)])
        self.assertEqual(self.line(), "expected wait unknown: deploy-2 never measured; the other 1 before it take 6 min")
        self.write_history(self.history_file, [])
        self.assertEqual(self.line(), "expected wait unknown: deploy-1, deploy-2 never measured")

    def test_a_job_that_starts_at_once_says_nothing_and_leaves_the_stderr_of_its_command_alone(self):
        self.write_store([])
        self.assertIsNone(self.line())
        done = self.run_queue("hold", "--kind", "deploy", "--task", "work/a", "--need-gb", "0", "--session", "s1", "--", "true")
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_parked_job_and_a_holder_that_left_count_for_nothing(self):
        self.write_history(self.history_file, self.ran("w: make 1", 10))
        self.write_store([self.running(1, 4), self.waiting(2, parked={"ts": 1.0, "reason": "a review"}), self.waiting(3, polled=time.time() - 600)])
        self.assertEqual(self.line(), "expected wait 6 min: 1 running and 0 waiting before it, as if one ran after another")

    def test_a_paused_queue_says_so(self):
        self.write_store([])
        self.keep({**self.store(), "seq": 3, "pause": {"since": time.time(), "by": "Operator", "until": None}})
        self.assertRegex(self.line(), "^expected wait unknown: .*paused")

    def test_a_job_that_passes_the_pause_and_waits_for_the_load_alone_gets_its_line(self):
        self.write_history(self.history_file, self.ran("w: make 1", 10))
        found = {"halt": {"since": NOW}, "entries": [self.running(1, 4), self.waiting(2)], "verdicts": {"deploy-2": None}, "signatures": {}, "kinds": {}}
        self.assertEqual(self.queue.ahead_line(found, "deploy-2", time.time()), "expected wait 6 min: 1 running and 0 waiting before it, as if one ran after another")

    def test_a_short_command_hears_that_the_lane_may_start_it_sooner(self):
        self.write_history(self.history_file, self.ran("w: make 1", 10))
        found = {"halt": None, "entries": [self.running(1, 4), self.waiting(2, command_id="x")], "verdicts": {"deploy-2": "waits"}, "signatures": {("deploy", "w: make 2"): {"small": ["x"]}}, "kinds": {}}
        self.assertTrue(self.queue.ahead_line(found, "deploy-2", time.time()).endswith("as if one ran after another; the lane for short jobs may start it sooner"))

    def test_the_arriving_job_is_never_stored_by_its_estimate(self):
        self.write_store([self.running(1, 4)])
        self.line()
        self.assertEqual([entry["id"] for entry in self.entries()], ["deploy-1"])

    def test_hold_says_it_before_it_waits(self):
        self.write_history(self.history_file, self.ran("w: make 1", 10))
        self.write_store([self.running(1, 4)])
        hold, err = self.blocked_hold("true")
        self.wait_for(lambda: len(self.entries()) == 2 and self.entries()[1].get("polled"))
        hold.send_signal(signal.SIGTERM)
        hold.wait(timeout=30)
        said = err.read_text(encoding="utf-8").splitlines()
        self.assertEqual(said[0], "queue: expected wait 6 min: 1 running and 0 waiting before it, as if one ran after another; see queue.py list")
        self.assertRegex(said[1], "^queue: deploy-[0-9]+ waits at position 1: ")

    def test_a_job_only_the_load_of_the_host_holds_says_it_once_at_its_first_poll(self):
        self.cfg["load_limits"]["cpu_percent"] = 90
        self.write_config()
        self.write_store([self.waiting(1)])
        stderr = io.StringIO()
        with mock.patch.object(self.queue.watch, "load", return_value=(99.0, 20.0)), contextlib.redirect_stderr(stderr), fixtures.everywhere(self.queue, "pause", side_effect=[None, None, KeyboardInterrupt]), \
                self.assertRaises(KeyboardInterrupt):
            self.queue.wait(self.queue.config(), "deploy-1", self.queue.Listening([], -1), True)
        said = [line for line in stderr.getvalue().splitlines() if "expected wait" in line]
        self.assertEqual(said, ["queue: expected wait unknown: no job is before it; see queue.py list"])
        self.assertLess(stderr.getvalue().index("expected wait"), stderr.getvalue().index("waits at position"))

    def test_a_failed_estimate_is_told_and_holds_nothing_up(self):
        with fixtures.everywhere(self.queue, "ranked", side_effect=TypeError("broken")), mock.patch.object(self.queue.failsafe, "told") as told:
            self.assertTrue(self.queue.foretold(self.queue.config(), {"kind": "deploy"}))
        self.assertIsInstance(told.call_args.args[0], TypeError)


class TestParked(Council, TestCase):
    def test_a_parked_job_shows_its_reason_and_lets_the_others_pass_until_it_is_back_in_its_old_place(self):
        self.write_store([self.waiting(1), self.waiting(2)])
        parked = self.run_queue("park", "deploy-1", "--session", "s1", "--reason", "the CI run\nof its commit")
        self.assertEqual(parked.returncode, 0, parked.stderr)
        rows = {row["id"]: row for row in json.loads(self.run_queue("list", "--json").stdout)}
        self.assertEqual((rows["deploy-1"]["parked"], rows["deploy-1"]["reason"], rows["deploy-2"]["parked"]),
                         ("the CI run of its commit", "parked: the CI run of its commit", None))
        self.assertEqual((self.polled("deploy-1", 1), self.polled("deploy-2", 1)), (STOPPED, None))
        self.write_store([self.store()["entries"][0], self.waiting(2)])
        self.assertEqual(self.run_queue("unpark", "deploy-1", "--session", "s1").returncode, 0)
        self.assertEqual([row["id"] for row in json.loads(self.run_queue("list", "--json").stdout)], ["deploy-1", "deploy-2"])
        self.assertEqual((self.polled("deploy-2", 1), self.polled("deploy-1", 1)), (STOPPED, None))

    def test_negative_control_without_the_parking_the_first_job_starts_and_holds_the_second(self):
        self.write_store([self.waiting(1), self.waiting(2)])
        self.assertEqual((self.polled("deploy-2", 1), self.polled("deploy-1", 1)), (STOPPED, None))

    def test_only_the_holding_session_parks_its_waiting_job_and_only_with_a_reason(self):
        self.write_store([self.waiting(1), self.running(2, 1), self.waiting(3, override={"ts": 1.0, "at": 0, "mode": "flexible"})])
        before = self.store()
        for args in (("deploy-1", "--session", "s2", "--reason", "x"), ("deploy-1", "--session", "s1", "--reason", " \n"), ("deploy-2", "--session", "s1", "--reason", "x"),
                     ("deploy-3", "--session", "s1", "--reason", "x"), ("deploy-9", "--session", "s1", "--reason", "x")):
            with self.subTest(args=args):
                self.assertEqual(self.run_queue("park", *args).returncode, 2)
        self.assertEqual(self.run_queue("unpark", "deploy-1", "--session", "s1").returncode, 2)
        self.assertEqual(self.store(), before)

    def test_a_start_now_of_the_operator_ends_the_parking(self):
        self.write_store([self.waiting(1, parked={"ts": time.time() - 30, "reason": "a review"})])
        self.assertEqual(self.run_queue("override", "deploy-1").returncode, 0)
        self.assertIsNone(self.polled("deploy-1", 1))
        [entry] = self.entries()
        self.assertNotIn("parked", entry)
        self.assertAlmostEqual(entry["parked_s"], 30, delta=5)

    def test_the_time_it_was_parked_reaches_its_history_row_and_a_restart_keeps_it(self):
        entry = self.waiting(1, parked={"ts": 100.0, "reason": "a review"})
        self.assertTrue(self.queue.unparked(entry, 160.0))
        entry["parked"] = {"ts": 200.0, "reason": "again"}
        self.assertTrue(self.queue.unparked(entry, 230.0))
        self.assertFalse(self.queue.unparked(entry, 300.0))
        self.assertEqual(self.queue.finished(entry, "w: make 1", None, False, None)["parked_s"], 90)
        self.write_store([{**entry, "parked": {"ts": 300.0, "reason": "third"}, "pid": os.getpid()}])
        self.queue.hand_over("deploy-1")
        kept = self.queue.enqueue({"kind": "deploy", "pid": os.getpid(), "session": entry["session"], "cmd": entry["cmd"], "enqueued": time.time()})
        self.assertEqual((kept["id"], kept["parked"]["reason"], kept["parked_s"]), ("deploy-1", "third", 90))


class TestLateWaits(fixtures.Passes, TestCase):
    def row(self, start: float, waited: float, **fields: object) -> dict:
        return fixtures.history_row(start, start=start, end=start + 60, enqueued=start - waited, **fields)

    def late(self, rows: list[dict], now: float) -> dict:
        return self.queue.shortlane.late_waits(rows, now)

    def test_it_compares_the_jobs_before_the_first_start_in_the_lane_with_those_since(self):
        rows = [self.row(NOW - DAY - 60 * n, 700 if n < 3 else 600) for n in range(1, 5)]
        rows += [self.row(NOW - DAY, 5, lane=True), *(self.row(NOW - 600 * n, 601 if n == 1 else 0) for n in range(1, 4))]
        found = self.late(rows, NOW)
        self.assertEqual(found, {"minutes": 10, "since": NOW - DAY, "before": {"jobs": 4, "late": 2, "percent": 50.0}, "after": {"jobs": 4, "late": 1, "percent": 25.0}})

    def test_until_a_day_has_passed_there_is_no_after(self):
        rows = [self.row(NOW - 2 * DAY, 900), self.row(NOW - DAY + 1, 5, lane=True)]
        self.assertEqual((self.late(rows, NOW)["before"]["jobs"], self.late(rows, NOW)["after"]), (1, None))
        self.assertEqual((self.late(rows[:1], NOW)["since"], self.late(rows[:1], NOW)["after"], self.late([], NOW)["before"]), (None, None, None))

    def test_a_parked_job_is_no_late_one_and_a_row_without_its_enqueue_time_or_with_a_broken_one_counts_nowhere(self):
        rows = [self.row(NOW - 2 * DAY, 900, parked_s=400), fixtures.history_row(1, start=NOW - 2 * DAY, end=NOW), self.row(NOW - 2 * DAY, 900, parked_s=None), {**self.row(NOW - 2 * DAY, 900), "start": None}]
        self.assertEqual(self.late(rows, NOW)["before"], {"jobs": 1, "late": 0, "percent": 0.0})


if __name__ == "__main__":
    main()
