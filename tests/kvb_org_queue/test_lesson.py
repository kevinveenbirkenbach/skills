"""Exercise what the queue learns outside its store lock (requirement 429)."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import signal
import time
import types
from collections.abc import Iterator
from unittest import TestCase, main, mock

from queue_support import STOPPED, Polls

from kvb_org_queue import support as fixtures

COMMAND = "w: make compose-deploy"
RARE = "w: once"


class Lessons(Polls):
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    write_history = fixtures.Commands.write_history
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.start_polls()
        self.lesson = self.root / "queue-learned.json"
        self.ran(10.0)

    def ran(self, ram: float) -> None:
        """Args:
            ram: the RAM share in percent each run of the history took.
        """
        end = time.time() - 60
        self.write_history(self.history_file, [
            fixtures.history_row(n, kind="deploy", signature=COMMAND, end=end + n, tree_ram=ram, tree_cpu=5.0) for n in range(5)
        ])

    def ran_once(self) -> None:
        row = fixtures.history_row(9, kind="deploy", signature=RARE, end=time.time() - 10)
        with self.history_file.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")

    def process(self) -> object:
        """Returns:
            queue.py as a further process loads it, with nothing cached.
        """
        queue = fixtures._load(fixtures.QUEUE)
        self.enterContext(fixtures.everywhere(queue, "HISTORIES", (self.history_file, self.kept)))
        return queue

    def share(self, queue: object, patience: float) -> float:
        return queue.learned(self.cfg, time.time(), patience)[0]["deploy", COMMAND]["ram_share"]

    def recalled(self) -> float:
        """Returns:
            share() of a further process that fails once it reads the history.
        """
        queue = self.process()
        with mock.patch.object(queue.history, "read", side_effect=AssertionError("read the history again")):
            return self.share(queue, 0)

    def lock_free(self) -> bool:
        with open(self.root / "queue.lock", "w", encoding="utf-8") as handle:
            return self.queue.nofollow.try_lock(handle)


class TestLock(Lessons, TestCase):
    def test_a_poll_and_a_list_learn_while_the_store_lock_is_free_and_only_the_poll_may_lag(self):
        self.write_store([self.stored(1, "waiting"), self.stored(2, "active")])
        seen = []

        def learned(_cfg: dict, _now: float, patience: float) -> tuple[dict, dict]:
            seen.append((self.lock_free(), patience))
            return {}, {}

        with fixtures.everywhere(self.queue, "learned", side_effect=learned), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.polled("deploy-1", 1), STOPPED)
            self.queue.cmd_list(argparse.Namespace(json=True, trace=False))
        self.assertEqual(seen, [(True, self.queue.LESSON_LAG), (True, 0)])

    def test_negative_control_the_probe_meets_the_lock_a_pass_holds(self):
        with self.queue.store():
            self.assertFalse(self.lock_free())

    def test_a_poll_that_waited_for_the_lock_counts_from_the_moment_it_holds_it(self):
        self.write_store([self.stored(1, "waiting"), self.stored(2, "active")])
        clock, store = [time.time()], self.queue.store

        @contextlib.contextmanager
        def late() -> Iterator[dict]:
            clock[0] += 90
            with store() as data:
                yield data

        with mock.patch.object(time, "time", side_effect=lambda: clock[0]), fixtures.everywhere(self.queue, "store", late):
            self.assertEqual(self.polled("deploy-1", 1), STOPPED)
        self.assertEqual(self.entries()[0]["polled"], clock[0])


class TestShared(Lessons, TestCase):
    def test_one_process_learns_and_every_other_reads_its_lesson_until_the_history_changes(self):
        self.assertEqual(self.share(self.process(), 0), 10.0)
        self.assertEqual(self.recalled(), 10.0)
        self.ran(20.0)
        self.assertEqual(self.share(self.process(), 0), 20.0)

    def test_the_row_the_kept_copy_gets_later_outdates_no_lesson(self):
        self.share(self.process(), 0)
        self.write_history(self.kept, [fixtures.history_row(1)])
        self.assertEqual(self.recalled(), 10.0)

    def test_a_waiting_poll_takes_a_lesson_behind_the_newest_run_until_that_lesson_is_a_minute_old(self):
        lag = self.queue.LESSON_LAG
        self.share(self.process(), 0)
        self.ran(20.0)
        self.assertEqual(self.share(self.process(), lag), 10.0)
        for age in (lag + 1, -lag):
            with self.subTest(age=age):
                self.lesson.unlink()
                self.ran(10.0)
                self.share(self.process(), 0)
                self.ran(20.0)
                dated = time.time() - age
                os.utime(self.lesson, (dated, dated))
                self.assertEqual(self.share(self.process(), lag), 20.0)

    def test_a_job_that_just_ended_takes_a_lesson_of_any_age(self):
        self.share(self.process(), 0)
        self.ran(20.0)
        os.utime(self.lesson, (1.0, 1.0))
        self.assertEqual(self.share(self.process(), math.inf), 10.0)

    def test_a_lesson_that_is_broken_or_of_other_code_is_learned_anew(self):
        self.share(self.process(), 0)
        bound, seen, body = self.lesson.read_text(encoding="utf-8").split("\n")
        wrong = body.replace("10.0", "99.0")
        for name, lines in {"empty": [""], "no maps": [bound, seen, "{}"], "cut off": [bound, seen, wrong[:40]], "other code": ["[]", seen, wrong]}.items():
            with self.subTest(name=name):
                self.lesson.write_text("\n".join(lines), encoding="utf-8")
                self.assertEqual(self.share(self.process(), 0), 10.0)
        self.lesson.write_text("\n".join([bound, seen, wrong]), encoding="utf-8")
        self.assertEqual(self.share(self.process(), 0), 99.0)

    def test_a_process_that_can_neither_keep_a_lesson_nor_get_its_lock_learns_on_its_own(self):
        self.lesson.mkdir()
        self.assertEqual(self.share(self.process(), 0), 10.0)
        self.lesson.rmdir()
        queue = self.process()
        with fixtures.everywhere(queue, "LESSON_WAIT", 0.0), open(self.root / "queue-learned.lock", "w", encoding="utf-8") as handle:
            self.assertTrue(queue.nofollow.try_lock(handle))
            self.assertEqual(self.share(queue, 0), 10.0)
        self.assertFalse(self.lesson.exists())

    def test_a_finished_job_leaves_the_lesson_that_counts_its_own_run(self):
        done = self.run_queue("hold", "--kind", "deploy", "--task", "work/a", "--session", "s1", "--", "true")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(self.history_file.read_text(encoding="utf-8").splitlines()), 6)
        _, seen, body = self.lesson.read_text(encoding="utf-8").split("\n")
        self.assertEqual(seen, self.queue.mark())
        self.assertEqual(json.loads(body)["kinds"]["deploy"]["runs"], 6)


class TestBroken(Lessons, TestCase):
    def reason_after(self, polls: int) -> str:
        with contextlib.redirect_stderr(io.StringIO()):
            self.polled("deploy-1", polls)
        return self.entries()[0]["reason"]

    def test_a_pass_that_meets_wrong_values_drops_the_lesson_and_the_next_one_learns_anew(self):
        self.share(self.process(), 0)
        bound, seen, body = self.lesson.read_text(encoding="utf-8").split("\n")
        wrong = json.loads(body)
        for stats in (*(row[2] for row in wrong["signatures"]), *wrong["kinds"].values()):
            stats["ram_share"] = "x"
        for name, kept in {"wrong values": json.dumps(wrong), "nested too deep": "[" * 100_000}.items():
            with self.subTest(name=name):
                self.write_store([{**self.stored(1, "waiting"), "aliases": [COMMAND]}, self.stored(2, "active")])
                self.queue.LEARNED.clear()
                self.lesson.write_text("\n".join([bound, seen, kept]), encoding="utf-8")
                self.assertTrue(self.reason_after(1).startswith(self.queue.failsafe.REASON))
                self.assertFalse(self.reason_after(1).startswith(self.queue.failsafe.REASON))
                self.assertEqual(self.recalled(), 10.0)

    def test_a_run_that_cannot_be_learned_is_told_and_a_signal_ends_the_hold_itself_again(self):
        caught, told = mock.Mock(), io.StringIO()
        for signum in self.queue.forwarded():
            self.addCleanup(signal.signal, signum, signal.signal(signum, caught))
        with fixtures.everywhere(self.queue, "learned", side_effect=ValueError("no lesson")), contextlib.redirect_stderr(told):
            self.queue.teach(types.SimpleNamespace(running=[None], cfg=self.cfg))
        self.assertIn("ValueError: no lesson", told.getvalue())
        self.assertEqual({signal.getsignal(signum) for signum in self.queue.forwarded()}, {signal.SIG_DFL})


class TestRare(Lessons, TestCase):
    def test_a_command_with_fewer_runs_than_it_takes_to_learn_stays_out_of_the_lesson(self):
        self.ran_once()
        signatures, kinds = self.queue.learned(self.cfg, time.time(), 0)
        self.assertEqual(sorted({command for _, command in signatures}), [COMMAND])
        self.assertEqual(kinds["deploy"]["runs"], 6)

    def test_the_commands_that_only_show_what_was_learned_name_it_and_write_nothing(self):
        self.ran_once()
        before = sorted(path.name for path in self.root.iterdir())
        shown = self.run_queue("learned", "--json")
        self.assertEqual({row["signature"] for row in json.loads(shown.stdout)["signatures"]}, {COMMAND, RARE})
        self.assertIn(RARE, self.run_queue("history").stdout)
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), before)


if __name__ == "__main__":
    main()
