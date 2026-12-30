from __future__ import annotations

import sys
import time
import unittest

from kvb_org_queue.support import Commands


class TestHoldReview(Commands, unittest.TestCase):
    def test_a_review_that_would_refuse_behind_the_wait_is_refused_before_it(self):
        ran = self.base / "ran"
        for skill in ("kvb-code-review", "other"):
            program = self.base / skill / "scripts" / "review.py"
            program.parent.mkdir(parents=True)
            program.write_text(f"import pathlib\npathlib.Path({str(ran)!r}).touch()\n", encoding="utf-8")
        review = str(self.base / "kvb-code-review" / "scripts" / "review.py")
        hold = ("hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--")
        for command, hint in (
            ((sys.executable, review, "run", "--repo", "."), " and pass it --task <register task>\n"),
            ((sys.executable, "-I", review, "run", "--repo", ".", "--task", "work/a"), "without queue.py hold\n"),
            (("bash", "-c", f"cd / && python3 {review} run --task=work/a"), "without queue.py hold\n"),
        ):
            with self.subTest(command=command):
                before = time.monotonic()
                result = self.run_queue(*hold, *command)
                self.assertLess(time.monotonic() - before, 2)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertTrue(result.stderr.endswith(hint), result.stderr)
                self.assertFalse(ran.exists() or (self.root / "queue.json").exists())
        for command in ((review, "plan"), (str(self.base / "other" / "scripts" / "review.py"), "run")):
            with self.subTest(command=command):
                self.assertEqual(self.run_queue(*hold, sys.executable, *command).returncode, 0)
                self.assertTrue(ran.exists())
                ran.unlink()


if __name__ == "__main__":
    unittest.main()
