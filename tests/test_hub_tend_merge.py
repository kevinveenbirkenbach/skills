from __future__ import annotations

import argparse
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tend_prs_merge", REPO_ROOT / "skills" / "kvb-ci-tend-prs" / "scripts" / "tend_prs.py")
tend_prs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tend_prs)
SLUG = "operator/merge-o-r-5"
HEAD = "0123456789abcdef0123456789abcdef01234567"


def pull(resolved: bool) -> dict:
    check = {"__typename": "CheckRun", "name": "lint", "status": "COMPLETED", "conclusion": "SUCCESS", "detailsUrl": "https://ci/lint", "isRequired": True}
    thread = {"id": "T1", "isResolved": resolved, "comments": {"nodes": [{"author": {"login": "coderabbitai"}, "url": "https://gh/t1", "body": "rename"}]}}
    return {"author": {"login": "kevin"}, "mergeStateStatus": "CLEAN", "headRefOid": HEAD, "baseRef": None, "commits": {"nodes": [{"commit": {"statusCheckRollup": {"contexts": {"nodes": [check]}}}}]},
            "reviewThreads": {"nodes": [thread]}, "comments": {"nodes": []}, "reviews": {"nodes": []},
            "threadTotal": {"totalCount": 1}, "commentTotal": {"totalCount": 0}, "reviewTotal": {"totalCount": 0}}


class TestMergeCardRow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.council = self.base / "council"
        env = mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.council), "CLAUDE_CODE_SESSION_ID": "s-tend"})
        env.start()
        self.addCleanup(env.stop)

    def card(self, resolved: bool) -> int:
        args = argparse.Namespace(repo="o/r", number=5, dir=str(self.base), evidence=["lint=ruff: All checks passed!"], side=[], session=None)
        with mock.patch.object(tend_prs.GATE, "fetch", return_value=pull(resolved)), mock.patch.object(tend_prs.GATE, "unended", return_value=[]), mock.patch.object(tend_prs, "stamp_refusal", return_value=None):
            return tend_prs.cmd_card(args)

    def rows(self) -> dict:
        path = self.council / "rasci.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def test_a_stamp_of_another_commit_than_the_pull_requests_is_none(self):
        self.assertIn(f"the pull request at {HEAD[:12]}", tend_prs.stamp_refusal(str(REPO_ROOT / "tests"), HEAD))

    def test_the_card_appears_only_at_a_full_gate_and_waits_for_the_operator(self):
        self.assertEqual(self.card(False), 1)
        self.assertNotIn(SLUG, self.rows())
        self.assertEqual(self.card(True), 0)
        row = self.rows()[SLUG]
        self.assertEqual(row["title"], f"gh pr merge 5 --repo o/r --merge --match-head-commit {HEAD}")
        self.assertIn("lint: ruff: All checks passed!", row["description"])
        self.assertNotIn(row["status"], ("done", "running"))


if __name__ == "__main__":
    unittest.main()
