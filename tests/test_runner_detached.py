from __future__ import annotations

import time
import unittest

from hub_support import runner
from stubs import STUBS


class TestDetached(unittest.TestCase):
    def test_a_child_left_running_on_the_pipe_does_not_hold_the_result(self):
        reports: list[dict] = []
        started = time.monotonic()
        code = runner.spawn(["sh", str(STUBS / "hub" / "runner" / "leave-child.sh")], "/", None, reports.append, None)
        took = time.monotonic() - started
        self.assertEqual(code, 0)
        self.assertLess(took, runner.DRAIN + 5)
        self.assertEqual(reports[-1]["code"], 0)
        self.assertEqual(reports[-1]["output"], "before\nafter\n" + runner.DETACHED)

    def test_a_command_without_children_reports_its_whole_output_and_no_note(self):
        reports: list[dict] = []
        self.assertEqual(runner.spawn(["sh", str(STUBS / "hub" / "runner" / "exit-3.sh")], "/", None, reports.append, None), 3)
        self.assertEqual(reports[-1], {"output": "one\n", "code": 3, "refused": False})


if __name__ == "__main__":
    unittest.main()
