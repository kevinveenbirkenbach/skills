from __future__ import annotations

import unittest

import test_operator as base


class TestOperatorAdding(unittest.TestCase):
    setUp = base.TestOperator.setUp
    _feedback_settings = base.TestOperator._feedback_settings
    _run = base.TestOperator._run
    _out = base.TestOperator._out
    _add = base.TestOperator._add
    _feed = base.TestOperator._feed
    _as = base.TestOperator._as
    _register = base.TestOperator._register
    _messages = base.TestOperator._messages

    def test_refused_keeps_the_row_open_and_calls_the_adder_once_with_the_reason(self):
        work = self.base / "work"
        work.mkdir()
        self._add("push", work, "true", "r", "manual")
        shown = ("--command", "true", "--dir", str(work))
        for content, text in (("full", f"Operator approved operator/push (true in {work}), but it did not start: it moved. The row stays open and its card waits for a new approval."), ("code", "⛔ push did not start: it moved")):
            with self.subTest(content=content):
                self._feedback_settings({"failure": {"channel": "call", "content": content}})
                before = len(self._messages())
                self.assertEqual(self._as(None, "refused", "push", "--why", "it\nmoved", *shown).returncode, 0)
                self.assertEqual(self._messages()[before:], [("call", "Operator", ["One"], text)])
                entry = self._register()["operator/push"]
                self.assertEqual((entry["status"], entry["refused"]), ("queued", "it moved"))
        self._out("ran", "push", *shown)
        self.assertNotIn("refused", self._register()["operator/push"])
        self.assertEqual(self._as(None, "refused", "push", "--why", " ", *shown).returncode, 2)

    def test_a_report_for_an_older_adding_of_the_row_changes_nothing(self):
        work = self.base / "work"
        work.mkdir()
        shown = ("--command", "true", "--dir", str(work))
        self._add("push", work, "true", "r", "manual")
        older = self._register()["operator/push"]["adding"]
        self._add("push", work, "true", "r", "manual")
        added = self._register()["operator/push"]
        self.assertNotEqual(added["adding"], older)
        for report in (("ran", "push"), ("failed", "push", "--why", "exit 1"), ("cli", "push", "--why", "it asks"), ("refused", "push", "--why", "it moved")):
            with self.subTest(report=report[0]):
                self.assertEqual(self._as(None, *report, *shown, "--adding", older).returncode, 0)
                self.assertEqual((self._register()["operator/push"], self._messages()), (added, []))
        self._out("ran", "push", *shown, "--adding", added["adding"])
        self.assertEqual(self._register()["operator/push"]["status"], "done")

    def test_a_reason_keeps_its_lines_in_the_register_and_is_one_line_in_the_terminal(self):
        work = self.base / "work"
        work.mkdir()
        self._add("ship", work, "true", "  Ship it.\n \nTakes   away:\r\n- nothing\n    at all\n- no\trow\n", "manual")
        self.assertEqual(self._register()["operator/ship"]["description"], "Ship it.\n\nTakes away:\n- nothing\n  at all\n- no row")
        [row] = [line for line in self._out("list") if line.startswith("| 1 |")]
        self.assertIn("| Ship it. Takes away: - nothing at all - no row |", row)
        shown = self._feed("s\n").stdout.splitlines()
        self.assertIn("  why        Ship it. Takes away: - nothing at all - no row", shown)

    def test_a_point_continued_with_tabs_goes_on_and_one_space_starts_a_line_of_its_own(self):
        self._add("ship", self.base, "true", "Takes away:\n- nothing\n\tat all\n \t- still\n- no\n row\n", "manual")
        self.assertEqual(self._register()["operator/ship"]["description"], "Takes away:\n- nothing\n  at all\n  - still\n- no\nrow")

    def test_a_reason_of_empty_lines_is_refused(self):
        done = self._run("add", "ship", "--dir", str(self.base), "--command", "true", "--reason", " \n\t\n", "--check", "manual", "--kind", "operator")
        self.assertEqual(done.returncode, 2)
        self.assertIn("must not be empty", done.stderr)


if __name__ == "__main__":
    unittest.main()
