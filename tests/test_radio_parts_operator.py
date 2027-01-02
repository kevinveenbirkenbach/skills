from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import time
import unittest
from unittest import mock

import test_operator
import test_queue_cleanup
from kvb_org_queue import support as fixtures
from radio_parts_support import news, reassembled, refusing, untrusted, words

LONG = words(untrusted.LIMIT // 4, "w")
SHORT = "frees the slot"


class TestOperatorParts(unittest.TestCase):
    setUp = test_operator.TestOperator.setUp
    _feedback_settings = test_operator.TestOperator._feedback_settings
    _run = test_operator.TestOperator._run
    _out = test_operator.TestOperator._out
    _register = test_operator.TestOperator._register
    _messages = test_operator.TestOperator._messages

    def released(self, echoed: str) -> tuple[str, subprocess.CompletedProcess]:
        command = f"echo {echoed}"
        self.assertEqual(self._out("add", "later", "--dir", str(self.base), "--command", command, "--reason", "r", "--check", "manual", "--in", "1h"), ["added operator/later"])
        tasks = self._register()
        tasks["operator/later"]["gate"]["not_before"] = int(time.time()) - 1
        (self.root / "rasci.json").write_text(json.dumps(tasks), encoding="utf-8")
        return f"operator/later released: its gates opened, `{command}` may run now", self._run("release")

    def told(self, text: str) -> str:
        with mock.patch.dict(os.environ, self.env):
            return test_operator.operator_script.told([("One", "s1")], text, "the result", "call", None)

    def test_a_release_post_over_the_radio_limit_goes_out_in_numbered_parts_holding_the_whole_command_in_order(self):
        text, done = self.released(LONG)
        self.assertEqual((done.returncode, done.stdout), (0, "released operator/later\n"), done.stderr)
        posts = self._messages()
        self.assertEqual({(cls, sender, tuple(to)) for cls, sender, to, _ in posts}, {("post", "One", ("Operator", "One"))})
        self.assertEqual(reassembled([sent for *_, sent in posts]), text.split())

    def test_negative_control_a_short_release_post_goes_out_as_one_unnumbered_row(self):
        text, done = self.released(SHORT)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([sent for *_, sent in self._messages()], [text])

    def test_a_refused_release_part_ends_the_post_and_names_the_radio_reason_on_stderr(self):
        refusal = refusing(self.root, "One")
        _, done = self.released(LONG)
        self.assertEqual((done.returncode, done.stdout, self._messages()), (0, "released operator/later\n", []))
        self.assertIn(refusal, done.stderr)

    def test_a_call_over_the_radio_limit_goes_out_in_numbered_parts_and_names_its_wake_line_once(self):
        self.assertEqual(self.told(LONG), f"the result went to One queued as a call; {test_operator.TestOperator.WAKE}")
        calls = self._messages()
        self.assertEqual({(cls, sender, tuple(to)) for cls, sender, to, _ in calls}, {("call", "Operator", ("One",))})
        self.assertEqual(reassembled([sent for *_, sent in calls]), LONG.split())

    def test_negative_control_a_short_call_goes_out_as_one_unnumbered_row(self):
        self.assertEqual(self.told(SHORT), f"the result went to One queued as a call; {test_operator.TestOperator.WAKE}")
        self.assertEqual(self._messages(), [("call", "Operator", ["One"], SHORT)])

    def test_a_call_whose_text_starts_with_a_dash_goes_out_as_text_not_as_an_option(self):
        dashed = "-failed"
        self.assertEqual(self.told(dashed), f"the result went to One queued as a call; {test_operator.TestOperator.WAKE}")
        self.assertEqual(self._messages(), [("call", "Operator", ["One"], dashed)])

    def test_a_refused_call_part_reaches_the_report_with_the_radio_reason(self):
        refusal = refusing(self.root, "Operator")
        self.assertEqual((self.told(LONG), self._messages()), (f"the message to One failed: {refusal}", []))


class TestQueueCancelParts(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue

    def cancelled(self, reason: str) -> tuple[str, subprocess.CompletedProcess]:
        queue = fixtures._load(fixtures.QUEUE)
        me, mine = os.getpid(), queue.identity(os.getpid())
        self.write_store([{**fixtures.stored(1, "waiting", (me, mine), (None, None)), "session": "s9", "name": "Stage", "cmd": "make test"}])
        return f"Operator cancelled queue job test-1 (make test): {reason}", self.run_queue("cancel", "test-1", "--operator", "--reason", reason)

    def test_a_cancel_call_over_the_radio_limit_goes_out_in_numbered_parts_holding_the_whole_reason_in_order(self):
        text, done = self.cancelled(LONG)
        self.assertEqual((done.returncode, done.stdout, self.entries()), (0, "cancelled test-1\n", []), done.stderr)
        calls = news(self.root)
        self.assertEqual({(row["class"], row["from"], tuple(row["to"])) for row in calls}, {("call", "Operator", ("Stage",))})
        self.assertEqual(reassembled([row["text"] for row in calls]), text.split())

    def test_negative_control_a_short_cancel_call_goes_out_as_one_unnumbered_row(self):
        text, done = self.cancelled(SHORT)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([row["text"] for row in news(self.root)], [text])

    def test_a_refused_cancel_call_is_logged_and_the_job_stays_gone(self):
        refusing(self.root, "Operator")
        _, done = self.cancelled(LONG)
        self.assertEqual((done.returncode, done.stdout, self.entries(), news(self.root)), (0, "cancelled test-1\n", [], []))
        self.assertIn("queue: called Stage failed:", done.stderr)


class TestCleanupParts(unittest.TestCase):
    setUp = test_queue_cleanup.TestQueueCleanup.setUp
    tick = test_queue_cleanup.TestQueueCleanup.tick
    state = test_queue_cleanup.TestQueueCleanup.state
    chair = test_queue_cleanup.TestQueueCleanup.chair
    entry = test_queue_cleanup.TestQueueCleanup.entry
    lock_file = test_queue_cleanup.TestQueueCleanup.lock_file
    holder = test_queue_cleanup.TestQueueCleanup.holder
    kill = test_queue_cleanup.TestQueueCleanup.kill
    dead = test_queue_cleanup.TestQueueCleanup.dead
    queue = test_queue_cleanup.TestQueueCleanup.queue
    entries = test_queue_cleanup.TestQueueCleanup.entries
    register = test_queue_cleanup.TestQueueCleanup.register
    ends = test_queue_cleanup.TestQueueCleanup.ends

    def sent(self, text: str) -> str:
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.cleanup.send("pan-pan", [], text)
        return err.getvalue()

    def test_a_row_over_the_radio_limit_goes_out_in_numbered_parts_holding_every_word_once_in_order(self):
        self.assertEqual(self.sent(LONG), "")
        rows = news(self.root)
        self.assertEqual({(row["class"], row["from"], tuple(row["to"])) for row in rows}, {("pan-pan", self.cleanup.STATION, ())})
        self.assertEqual(reassembled([row["text"] for row in rows]), LONG.split())

    def test_negative_control_a_short_row_goes_out_as_one_unnumbered_row(self):
        self.assertEqual(self.sent(SHORT), "")
        self.assertEqual([row["text"] for row in news(self.root)], [SHORT])

    def test_a_round_whose_alarm_the_radio_refuses_stops_without_deleting(self):
        job = self.dead("waiting")
        self.queue(job)
        refusing(self.root, self.cleanup.STATION)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = self.cleanup.run_round(test_queue_cleanup.WINDOW, self.clock)
        self.assertEqual((code, self.entries(), news(self.root)), (0, [job], []))
        self.ends(out.getvalue(), ": not deleted, the radio refused the pan-pan test-1; left the queue none")
        self.assertEqual(self.register()["status"], "stopped")

    def test_negative_control_a_round_whose_alarms_go_out_deletes_the_dead_job(self):
        self.queue(self.dead("waiting"))
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            code = self.cleanup.run_round(test_queue_cleanup.WINDOW, self.clock)
        self.assertEqual((code, self.entries(), [row["class"] for row in news(self.root)]), (0, [], ["pan-pan", "security", "post"]))
        self.ends(out.getvalue(), ": deleted test-1; left the queue none")


if __name__ == "__main__":
    unittest.main()
