from __future__ import annotations

import contextlib
import io
import json
import unittest.mock

from _cleanup_round_support import WINDOW, QueueCleanupCase

mock = unittest.mock


def ids_of(entries: list[dict]) -> list[str]:
    return [entry["id"] for entry in entries]


class Killed(BaseException):
    pass


class TestQueueCleanup(QueueCleanupCase):
    def ids(self) -> list[str]:
        return ids_of(self.entries())

    def silence(self) -> None:
        hush = {"since": self.clock.wall, "until": self.clock.wall + 7200, "by": "IAM", "text": "disk full"}
        (self.root / "radio-silence.json").write_text(json.dumps(hush), encoding="utf-8")

    def test_a_round_that_fails_names_what_nobody_was_told(self):
        said = io.StringIO()
        with (
            mock.patch.object(self.cleanup, "publish", side_effect=OSError("disk full")),
            mock.patch.object(self.cleanup, "send", side_effect=RuntimeError("no radio")),
            mock.patch.object(self.cleanup, "register") as registered, contextlib.redirect_stderr(said),
        ):
            code = self.cleanup.abort({"round": "r1", "chair": "Main"}, ValueError("broken entry"))
        self.assertEqual((code, registered.call_count), (self.cleanup.FAILED, 1))
        self.assertIn("ValueError('broken entry'); not told everywhere: OSError('disk full'); not told everywhere: RuntimeError('no radio')", said.getvalue())

    def test_a_killed_round_counts_as_dead_and_blocks_no_next_one(self):
        self.queue(self.dead("waiting"))

        def die() -> None:
            raise Killed

        self.actions[("need", 0)] = die
        with contextlib.suppress(Killed), contextlib.redirect_stdout(io.StringIO()):
            self.cleanup.run_round(WINDOW, self.clock)
        self.actions = {}
        self.assertEqual(self.round()[0], 3)
        self.clock.wall += self.cleanup.DEAD_SECONDS + 1
        self.assertEqual(self.cli("status")[1], "no open round\n")
        code, out = self.round()
        self.assertEqual((code, self.classes().count("pan-pan")), (0, 2))
        self.ends(out, ": deleted test-1; left the queue none")

    def test_a_stall_above_the_dead_limit_ends_the_round_without_deleting(self):
        job = self.dead("active")
        self.queue(job)
        self.jumps[("need", 5)] = (self.cleanup.DEAD_SECONDS + 30, 0)
        code, out = self.round()
        self.assertEqual((code, self.ids()), (0, [job["id"]]))
        self.ends(out, f": not deleted, the round stalled for {self.cleanup.DEAD_SECONDS + 35} s {job['id']}; left the queue none")
        self.assertEqual(self.register()["status"], "stopped")

    def test_a_gap_of_exactly_the_dead_limit_is_no_stall(self):
        self.queue(self.dead("waiting"))
        self.jumps[("need", 5)] = (self.cleanup.DEAD_SECONDS - self.cleanup.POLL_SECONDS, 0)
        code, out = self.round()
        self.assertEqual((code, self.entries()), (0, []))
        self.ends(out, ": deleted test-1; left the queue none")

    def test_the_round_age_limits_are_inclusive(self):
        cleanup, beat = self.cleanup, 1000.0
        dead = cleanup.DEAD_SECONDS
        self.assertTrue(cleanup.alive({"phase": "warn", "beat": beat}, beat + dead))
        self.assertFalse(cleanup.alive({"phase": "warn", "beat": beat}, beat + dead + 1))
        self.assertFalse(cleanup.alive({"phase": "closing", "beat": beat}, beat))
        self.assertTrue(cleanup.busy({"phase": "closing", "beat": beat}, beat + dead))
        self.assertFalse(cleanup.busy({"phase": "closing", "beat": beat}, beat + dead + 1))
        self.assertFalse(cleanup.busy({"phase": "done", "beat": beat}, beat))
        self.assertFalse(cleanup.busy({}, beat))
        self.assertIsNone(cleanup.stalled({"beat": beat}, beat + dead))
        self.assertEqual(cleanup.stalled({"beat": beat}, beat + dead + 1), f"the round stalled for {dead + 1} s")

    def test_a_round_taken_over_by_a_newer_one_stops_without_deleting(self):
        job = self.dead("waiting")
        self.queue(job)
        self.actions[("need", 2)] = lambda: self.write_state({**self.state(), "start": self.state()["start"] + 1})
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = self.cleanup.run_round(WINDOW, self.clock)
        self.assertEqual((code, self.entries(), self.classes()), (0, [job], ["pan-pan"]))
        self.assertEqual(err.getvalue(), "queue-cleanup: a newer round took over this one; nothing more is deleted\n")

    def test_radio_silence_at_the_start_on_a_poll_or_on_the_last_poll_deletes_nothing(self):
        for when in ("start", "poll", "last poll"):
            with self.subTest(when):
                (self.root / "radio-silence.json").unlink(missing_ok=True)
                (self.root / "news.jsonl").unlink(missing_ok=True)
                self.slept.clear()
                job = self.dead("waiting")
                self.queue(job)
                if when == "start":
                    self.silence()
                self.actions = {"poll": {("need", 1): self.silence}, "last poll": {("warn", self.last): self.silence}}.get(when, {})
                code, out = self.round()
                self.assertEqual((code, self.entries()), (0, [job]))
                self.ends(out, f": not deleted, radio silence by IAM holds {job['id']}; left the queue none")
                self.assertEqual(self.register()["status"], "stopped")
                expected = {"start": ["post"], "poll": ["pan-pan", "post"], "last poll": ["pan-pan", "security", "post"]}
                self.assertEqual(self.classes(), expected[when])

    def test_radio_silence_found_by_the_close_deletes_nothing(self):
        job = self.dead("waiting")
        self.queue(job)
        code, out, _ = self.at_the_close(self.silence)
        self.assertEqual((code, self.entries()), (0, [job]))
        self.ends(out, f": not deleted, radio silence by IAM holds {job['id']}; left the queue none")

    def test_a_stall_after_the_closing_publish_deletes_nothing(self):
        job = self.dead("active")
        self.queue(job)

        def stall() -> None:
            self.clock.wall += self.cleanup.DEAD_SECONDS + 10

        code, out, _ = self.at_the_close(stall)
        self.assertEqual((code, self.ids()), (0, [job["id"]]))
        self.ends(out, f": not deleted, the round stalled for {self.cleanup.DEAD_SECONDS + 10} s {job['id']}; left the queue none")

    def test_a_newer_round_found_right_before_the_delete_deletes_nothing(self):
        job = self.dead("waiting")
        self.queue(job)
        code, _, err = self.at_the_close(lambda: self.write_state({**self.state(), "start": self.state()["start"] + 1}))
        self.assertEqual((code, self.entries(), self.classes()), (0, [job], ["pan-pan", "security"]))
        self.assertEqual(err, "queue-cleanup: a newer round took over this one; nothing more is deleted\n")

    def test_an_unexpected_error_after_the_claim_stops_the_round_posts_once_and_fails(self):
        job = self.dead("waiting")
        self.queue(job)
        err = io.StringIO()
        with mock.patch.object(self.cleanup, "standing", side_effect=RuntimeError("boom")), contextlib.redirect_stderr(err), \
                contextlib.redirect_stdout(io.StringIO()):
            code = self.cleanup.run_round(WINDOW, self.clock)
        self.assertEqual((code, self.entries()), (1, [job]))
        self.assertEqual(self.classes(), ["pan-pan", "post"])
        self.assertRegex(self.rows()[-1]["text"], r"^queue cleanup \d\d:\d\d: the round failed \(RuntimeError\); nothing more is deleted$")
        self.assertEqual((self.state()["phase"], self.register()["status"]), ("stopped", "stopped"))
        self.assertIn("RuntimeError('boom')", err.getvalue())
        self.assertEqual(self.round()[0], 0)

    def test_a_queue_store_gone_invalid_mid_round_stops_it_posts_once_and_fails(self):
        cases = {"invalid JSON": ("{", "SystemExit"), "too deep": ("[" * 100000 + "]" * 100000, "RecursionError"),
                 "no entries": ("{}", "KeyError"), "a list": ("[]", "TypeError")}
        for name, (text, kind) in cases.items():
            with self.subTest(name):
                (self.root / "news.jsonl").unlink(missing_ok=True)
                self.slept.clear()
                self.queue(self.dead("waiting"))
                self.actions = {("need", 0): lambda text=text: (self.root / "queue.json").write_text(text, encoding="utf-8")}
                with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                    code = self.cleanup.run_round(WINDOW, self.clock)
                self.assertEqual((code, self.classes()), (1, ["pan-pan", "post"]))
                self.assertRegex(self.rows()[-1]["text"], rf"^queue cleanup \d\d:\d\d: the round failed \({kind}\); nothing more is deleted$")
                self.assertEqual((self.state()["phase"], self.register()["status"]), ("stopped", "stopped"))
                self.assertEqual((self.root / "queue.json").read_text(encoding="utf-8"), text)

    def test_a_queue_lock_won_past_the_stall_limit_or_after_a_newer_round_deletes_nothing(self):
        original = self.cleanup.queue.store
        cases = {
            "stall": (lambda: setattr(self.clock, "wall", self.clock.wall + self.cleanup.DEAD_SECONDS + 10),
                      f": not deleted, the round stalled for {self.cleanup.DEAD_SECONDS + 10} s test-1; left the queue none\n"),
            "newer round": (lambda: self.write_state({**self.state(), "start": self.state()["start"] + 1}), ""),
        }
        for name, (wait, tail) in cases.items():
            with self.subTest(name):
                job = self.dead("waiting")
                self.queue(job)

                @contextlib.contextmanager
                def slow(wait=wait):
                    if (self.kept / "queue-cleanup.json").exists() and self.state()["phase"] == "closing":
                        wait()
                    with original() as data:
                        yield data

                with mock.patch.object(self.cleanup.queue, "store", slow):
                    code, out = self.round()
                self.assertEqual((code, self.entries()), (0, [job]))
                self.assertTrue(out.endswith(tail), out)

    def test_a_chair_gone_before_the_delete_stops_the_round_and_deletes_nothing(self):
        job = self.dead("waiting")
        self.queue(job)
        self.actions[("warn", 0)] = lambda: self.chair("gone")
        code, out = self.round()
        self.assertEqual((code, self.entries()), (0, [job]))
        self.ends(out, ": not deleted, the chair gone is stale test-1; left the queue none")
        self.assertEqual(self.register()["status"], "stopped")


if __name__ == "__main__":
    unittest.main()
