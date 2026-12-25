from __future__ import annotations

import argparse
import importlib.util
import subprocess
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tend_prs", REPO_ROOT / "skills" / "kvb-ci-tend-prs" / "scripts" / "tend_prs.py")
tend_prs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tend_prs)
COMMIT = "https://github.com/o/r/commit/0123abc"
ISSUE = "https://github.com/o/r/issues/12"


def pull(conclusion: str = "SUCCESS", resolved: bool = True) -> dict:
    check = {"__typename": "CheckRun", "name": "lint", "status": "COMPLETED", "conclusion": conclusion, "detailsUrl": "https://ci/lint", "isRequired": True}
    thread = {"id": "T1", "isResolved": resolved, "comments": {"nodes": [{"author": {"login": "coderabbitai"}, "url": "https://gh/t1", "body": "rename"}]}}
    return {"author": {"login": "kevin"}, "mergeStateStatus": "CLEAN", "headRefOid": "0123abc", "baseRef": None, "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"nodes": [check]}}}}]},
            "reviewThreads": {"nodes": [thread]}, "comments": {"nodes": []}, "reviews": {"nodes": []},
            "threadTotal": {"totalCount": 1}, "commentTotal": {"totalCount": 0}, "reviewTotal": {"totalCount": 0}}


class TestVerdicts(unittest.TestCase):
    def test_each_verdict_has_its_reply_and_its_required_link(self):
        self.assertEqual(tend_prs.reply_of("valid", COMMIT), f"Fixed in {COMMIT}.")
        self.assertEqual(tend_prs.reply_of("invalid", "tests/test_x.py:12 pins it"), "Not changed: tests/test_x.py:12 pins it")
        self.assertEqual(tend_prs.reply_of("out-of-scope", ISSUE), f"Out of scope for this pull request; tracked in {ISSUE}.")
        for verdict, link in (("valid", ISSUE), ("valid", "fixed it"), ("out-of-scope", COMMIT), ("invalid", "  ")):
            with self.subTest(verdict=verdict, link=link), self.assertRaises(ValueError):
                tend_prs.reply_of(verdict, link)
        with self.assertRaises(tend_prs.NotReady):
            tend_prs.reply_of("disputed", COMMIT)

    def test_answer_replies_resolves_and_acks_the_fingerprint_in_that_order(self):
        calls = []
        ok = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(tend_prs.subprocess, "run", side_effect=lambda argv, **_: calls.append(argv) or ok):
            args = argparse.Namespace(thread="T1", fp="a1b2c3d4e5f6", verdict="valid", link=COMMIT)
            self.assertEqual(tend_prs.cmd_answer(args), 0)
        self.assertIn("addPullRequestReviewThreadReply", calls[0][4])
        self.assertIn(f"body=Fixed in {COMMIT}.", calls[0])
        self.assertIn("resolveReviewThread", calls[1][4])
        self.assertEqual(calls[2][2:], ["ack", "a1b2c3d4e5f6", "--verdict", f"valid: {COMMIT}"])

    def test_a_failed_reply_neither_resolves_nor_acks(self):
        calls = []
        failed = subprocess.CompletedProcess([], 1, "", "HTTP 403\n")
        with mock.patch.object(tend_prs.subprocess, "run", side_effect=lambda argv, **_: calls.append(argv) or failed), self.assertRaises(tend_prs.GATE.Unanswered):
            tend_prs.cmd_answer(argparse.Namespace(thread="T1", fp="a1b2c3d4e5f6", verdict="valid", link=COMMIT))
        self.assertEqual(len(calls), 1)


class TestMergeCard(unittest.TestCase):
    def reasons(self, found: dict, evidence: dict[str, str], stamp: str | None) -> list[str]:
        return tend_prs.card_reasons(tend_prs.GATE.open_items(found, []), found, evidence, stamp)

    def test_the_card_waits_for_each_missing_condition(self):
        evidence = {"lint": "ruff: All checks passed!"}
        self.assertEqual(self.reasons(pull(), evidence, None), [])
        cases = {
            "thread": (pull(resolved=False), evidence, None, "thread coderabbitai https://gh/t1 rename"),
            "check": (pull("FAILURE"), evidence, None, "check lint failure https://ci/lint"),
            "evidence": (pull(), {}, None, "no evidence line for the required check lint"),
            "stamp": (pull(), evidence, "no clean review for tree abc", "review stamp: no clean review for tree abc"),
        }
        for name, (found, given, stamp, reason) in cases.items():
            with self.subTest(missing=name):
                self.assertEqual(self.reasons(found, given, stamp), [reason])

    def test_the_row_is_bound_to_the_gated_commit_and_passes_the_lock_only_where_it_blocks(self):
        self.assertEqual(tend_prs.merge_command("o/r", 5, pull()), "gh pr merge 5 --repo o/r --merge --match-head-commit 0123abc")
        self.assertEqual(tend_prs.merge_command("o/r", 5, {**pull(), "mergeStateStatus": "BLOCKED"}), "gh pr merge 5 --repo o/r --merge --admin --match-head-commit 0123abc")

    def test_a_sidetree_that_is_not_there_is_a_bad_argument(self):
        with self.assertRaisesRegex(ValueError, "is no folder"):
            tend_prs.stamp_refusal("/nowhere/at/all", "a" * 40)

    def test_evidence_pairs_need_a_check_and_a_line(self):
        self.assertEqual(tend_prs.evidence_of(["lint=ok line", " e2e = ✓ spec "]), {"lint": "ok line", "e2e": "✓ spec"})
        for bad in ("lint", "=line", "lint="):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                tend_prs.evidence_of([bad])


if __name__ == "__main__":
    unittest.main()
