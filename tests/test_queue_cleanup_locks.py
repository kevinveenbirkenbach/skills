from __future__ import annotations

import os
import unittest.mock

from _cleanup_round_support import QueueCleanupCase

mock = unittest.mock
FORGED = {"session": "s9", "name": "Main", "pid": 1, "pid_start": "1", "child": 2, "child_start": "2", "beat": 0,
          "host": True, "granted": 0, "workdir": "/elsewhere"}


class TestQueueCleanup(QueueCleanupCase):
    def verdict(self, job: dict) -> str:
        [found] = [verdict for verdict, jobs in self.cleanup.locks.judge(self.cleanup.queue, [job]).items() if jobs]
        return found

    def nothing(self, held: int, unclear: int, malformed: int) -> tuple[int, str]:
        return 0, f"queue-cleanup: no queue job without a living lock holder ({held} held, {unclear} unclear, {malformed} malformed); nothing sent\n"

    def test_a_hold_that_died_while_its_child_keeps_the_inherited_lock_is_not_deleted(self):
        inherited = self.entry("active")
        self.kill(self.holder(self.lock_file(inherited), "child"))
        dead = self.dead("waiting")
        self.queue(inherited, dead)
        self.assertEqual(self.cleanup.locks.lock_file(self.cleanup.queue, inherited["lock"]), self.cleanup.HELD)
        code, out = self.round()
        self.assertEqual((code, self.entries()), (0, [inherited]))
        self.assertTrue(self.rows()[1]["text"].endswith(": test-2; held by a living process, not deleted: test-1."), self.rows()[1]["text"])
        self.ends(out, ": deleted test-2; left the queue none")

    def test_waiting_and_active_jobs_with_a_living_holder_of_any_lock_type_stay_whatever_their_entry_says(self):
        living = [{**self.held(status, mode), **FORGED} for status, mode in
                  (("waiting", "flock"), ("active", "flock"), ("waiting", "posix"), ("active", "ofd"))]
        self.queue(*living)
        self.assertEqual(self.round(), self.nothing(4, 0, 0))
        self.assertEqual((self.entries(), self.rows()), (living, []))
        dead = self.dead("waiting")
        self.queue(*living, dead)
        code, out = self.round()
        self.assertEqual((code, self.entries()), (0, living))
        self.assertTrue(self.rows()[1]["text"].endswith("; held by a living process, not deleted: test-1, test-2, test-3, test-4."))
        self.ends(out, ": deleted test-5; left the queue none")

    def test_a_lock_file_swapped_linked_redirected_unreadable_or_odd_is_never_dead(self):
        swapped = self.entry("waiting", born=-60)
        self.holder(self.lock_file(swapped))
        fresh = self.holds / "fresh"
        fresh.write_text("", encoding="utf-8")
        fresh.rename(self.lock_file(swapped))
        left, right = self.held("waiting"), self.held("active")
        self.lock_file(left).rename(self.holds / "spare")
        self.lock_file(right).rename(self.lock_file(left))
        (self.holds / "spare").rename(self.lock_file(right))
        redirected = self.dead("waiting")
        self.lock_file(redirected).rename(self.root / "target.lock")
        self.lock_file(redirected).symlink_to(self.root / "target.lock")
        linked = self.dead("waiting")
        os.link(self.lock_file(linked), self.root / "second.lock")
        unreadable = self.dead("active")
        self.lock_file(unreadable).chmod(0)
        directory, fifo = self.entry("waiting"), self.entry("active")
        self.lock_file(directory).mkdir()
        os.mkfifo(self.lock_file(fifo))
        future = self.dead("waiting", born=60)
        untagged = {**self.dead("waiting"), "lock": "1-2-3"}
        cases = {
            "swapped after its hold started": (swapped, "unclear"), "exchanged with another living one": (left, "held"),
            "the other one exchanged": (right, "held"), "a symlink": (redirected, "unclear"), "a second link": (linked, "unclear"),
            "unreadable": (unreadable, "unclear"), "a directory": (directory, "unclear"), "a fifo": (fifo, "unclear"),
            "a tag from the future": (future, "unclear"), "no lock tag": (untagged, "unclear"),
        }
        for name, (job, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.verdict(job), expected)
        jobs = [job for job, _ in cases.values()]
        self.queue(*jobs)
        self.assertEqual(self.round(), self.nothing(2, 8, 0))
        self.assertEqual((self.entries(), self.rows()), (jobs, []))

    def test_proc_locks_unreadable_unparsable_or_without_the_rounds_own_flock_makes_nothing_dead(self):
        job = self.dead("waiting")
        self.queue(job)
        info = os.stat(self.holds)
        own = f"1: FLOCK  ADVISORY  READ  1 {os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino} 0 EOF\n"
        fakes = {
            "missing": None, "a directory": "", "empty": "", "without the round's flock": "1: FLOCK  ADVISORY  WRITE 9 00:01:5 0 EOF\n",
            "with a line without an inode": own + "2: FLOCK  ADVISORY  WRITE 9 <none>:0 0 EOF\n", "with garbage": own + "garbage\n",
        }
        for index, (name, text) in enumerate(fakes.items()):
            with self.subTest(name):
                proc = self.home / f"proc-{index}"
                proc.mkdir()
                if name == "a directory":
                    (proc / "locks").mkdir()
                elif text is not None:
                    (proc / "locks").write_text(text, encoding="utf-8")
                with mock.patch.object(self.cleanup.locks, "PROC", proc):
                    self.assertEqual(self.round(), self.nothing(0, 1, 0))
        self.assertEqual((self.entries(), self.rows()), ([job], []))
        control = self.home / "control"
        control.mkdir()
        (control / "locks").write_text(own, encoding="utf-8")
        with mock.patch.object(self.cleanup.locks, "PROC", control):
            self.assertEqual(self.verdict(job), "dead")

    def test_lock_lines_name_every_line_of_any_type_pid_or_waiting_state_and_refuse_any_other(self):
        proc = self.home / "proc"
        proc.mkdir()
        first = "1: FLOCK  ADVISORY  WRITE 100 00:2d:555 0 EOF\n"
        (proc / "locks").write_text(
            first
            + "1: -> FLOCK  ADVISORY  WRITE 101 00:2d:556 0 EOF\n"
            "2: POSIX  ADVISORY  WRITE 102 00:2d:557 0 0\n"
            "3: OFDLCK ADVISORY  WRITE -1 00:2d:558 10 10\n"
            "4: FLOCK  ADVISORY  READ  0 fd:01:777 0 EOF\n"
            "5: LEASE  ACTIVE    READ  105 103:02:888 0 EOF\n"
            "6: POSIX  ADVISORY  WRITE 106 00:2d:12345678901 0 EOF\n",
            encoding="utf-8",
        )
        self.assertEqual(
            self.cleanup.locks.lock_lines(proc),
            {(0, 0x2D, 555), (0, 0x2D, 556), (0, 0x2D, 557), (0, 0x2D, 558), (0xFD, 1, 777), (0x103, 2, 888), (0, 0x2D, 12345678901)},
        )
        odd = {"garbage": "garbage\n", "no inode": "7: FLOCK  ADVISORY  WRITE 106 <none>:0 0 EOF\n", "blank": "\n",
               "two devices": "8: FLOCK  ADVISORY  WRITE 1 00:2d:1 00:2d:2 EOF\n"}
        for name, line in odd.items():
            with self.subTest(name):
                (proc / "locks").write_text(first + line, encoding="utf-8")
                self.assertIsNone(self.cleanup.locks.lock_lines(proc))
        (proc / "locks").write_text("", encoding="utf-8")
        self.assertEqual(self.cleanup.locks.lock_lines(proc), set())
        (proc / "locks").unlink()
        self.assertIsNone(self.cleanup.locks.lock_lines(proc))


if __name__ == "__main__":
    unittest.main()
