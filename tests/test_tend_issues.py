from __future__ import annotations

import argparse
import importlib.util
import subprocess
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tend_issues", REPO_ROOT / "skills" / "kvb-ci-tend-issues" / "scripts" / "tend_issues.py")
tend_issues = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tend_issues)
WHERE = ["5", "--repo", "o/r"]


class TestPlan(unittest.TestCase):
    def test_each_outcome_comments_labels_and_closes_except_valid(self):
        self.assertEqual(tend_issues.plan("o/r", 5, "duplicate", "#3", None), [
            ["issue", "comment", *WHERE, "--body", "Duplicate of #3; closing in favour of it."],
            ["issue", "edit", *WHERE, "--add-label", "duplicate"],
            ["issue", "close", *WHERE, "--reason", "not planned"],
        ])
        self.assertEqual(tend_issues.plan("o/r", 5, "not-reproducible", "make test green on main", None)[1][-1], "invalid")
        self.assertEqual(tend_issues.plan("o/r", 5, "out-of-scope", "README: no Windows", None)[1][-1], "wontfix")
        valid = tend_issues.plan("o/r", 5, "valid", "reproduced with make test", "bug")
        self.assertEqual([argv[1] for argv in valid], ["comment", "edit"])
        self.assertEqual(valid[1][-1], "bug")

    def test_an_outcome_without_its_evidence_is_refused(self):
        for outcome, evidence, label in (("duplicate", "the other one", None), ("valid", "reproduced", None), ("out-of-scope", " ", None)):
            with self.subTest(outcome=outcome), self.assertRaises(ValueError):
                tend_issues.plan("o/r", 5, outcome, evidence, label)
        self.assertEqual(len(tend_issues.plan("o/r", 5, "duplicate", "https://github.com/o/r/issues/3", None)), 3)


class TestSettle(unittest.TestCase):
    def args(self) -> argparse.Namespace:
        return argparse.Namespace(repo="o/r", number=5, fp="a1b2c3d4e5f6", outcome="duplicate", evidence="#3", label=None)

    def test_settle_runs_each_step_then_acks_the_fingerprint(self):
        calls = []
        ok = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(tend_issues.subprocess, "run", side_effect=lambda argv, **_: calls.append(argv) or ok):
            self.assertEqual(tend_issues.settle(self.args()), "o/r#5: duplicate, comment, edit, close")
        self.assertEqual([argv[:3] for argv in calls[:3]], [["gh", "issue", "comment"], ["gh", "issue", "edit"], ["gh", "issue", "close"]])
        self.assertEqual(calls[3][2:], ["ack", "a1b2c3d4e5f6", "--verdict", "duplicate: #3"])

    def test_a_failed_step_stops_before_the_close_and_the_ack(self):
        calls = []
        answers = iter([subprocess.CompletedProcess([], 0, "", ""), subprocess.CompletedProcess([], 1, "", "label not found\n")])
        with mock.patch.object(tend_issues.subprocess, "run", side_effect=lambda argv, **_: calls.append(argv) or next(answers)), self.assertRaises(tend_issues.Failed) as raised:
            tend_issues.settle(self.args())
        self.assertIn("gh issue edit failed after ['comment']: label not found", str(raised.exception))
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main()
