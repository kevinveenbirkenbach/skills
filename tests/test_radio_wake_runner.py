from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from hub_support import runner

ENDS = "raise SystemExit(0)"
ENTRY = {"to": "Two", "session": "s2", "since": 1.0}


class TestWaker(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.council = Path(tmp.name)
        self.waker = runner.radiowake.Waker()

    def listed(self, *entries: object) -> None:
        (self.council / "radio-wake.json").write_text(json.dumps({"entries": list(entries)}), encoding="utf-8")

    def step(self, council: Path, code: str) -> bool:
        """Returns:
            Whether the step started a program.
        """
        before = self.waker.running
        self.waker.step(council, [sys.executable, "-c", code], {})
        if self.waker.running is not None:
            self.addCleanup(self.waker.running.wait)
        return self.waker.running is not before

    def test_the_runner_starts_the_waker_only_for_a_call_that_waits_for_a_program(self):
        self.assertFalse(self.step(self.council, ENDS))
        for entries, starts in (([], False), ([ENTRY, "x"], False), ([{**ENTRY, "program": 5.0}, {**ENTRY, "program": "failed"}], False), ([{**ENTRY, "program": "waits"}], True)):
            with self.subTest(entries=entries):
                self.listed(*entries)
                self.assertEqual(self.step(self.council, ENDS), starts)
        (self.council / "radio-wake.json").write_text("[]", encoding="utf-8")
        self.waker.running.wait()
        self.assertFalse(self.step(self.council, ENDS))

    def test_no_second_waker_starts_while_one_runs(self):
        self.listed({**ENTRY, "program": "waits"})
        self.assertTrue(self.step(self.council, "import time; time.sleep(2)"))
        self.assertFalse(self.step(self.council, ENDS))
        self.waker.running.wait()
        self.assertTrue(self.step(self.council, ENDS))

    def test_a_council_behind_a_link_starts_nothing(self):
        self.listed({**ENTRY, "program": "waits"})
        linked = self.council / "linked"
        linked.symlink_to(self.council)
        self.assertFalse(self.step(linked, ENDS))


if __name__ == "__main__":
    unittest.main()
