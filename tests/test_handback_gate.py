from __future__ import annotations

import argparse
import importlib
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from fixture_rules import rules_dir
from hub_case import HubCase
from hub_support import GIT_ENV, PAGE
from test_hub_operator_tasks import git, scratch_repo

approval = importlib.import_module("approval")
handbackgate = importlib.import_module("handbackgate")
staged_diff = importlib.import_module("staged_diff")

BLOCK = """Hand-back:
Verdict: ready, the lane is done
Score: fix 95 break 3
Evidence: proven: tests green
Residuals: none
CI runs: none
Commands: pytest"""


class TestHandbackGate(unittest.TestCase):
    def test_a_branch_outside_cloud_passes_with_any_message(self):
        self.assertEqual(handbackgate.required("feature/x", "feat: no block"), "feat: no block")

    def test_a_cloud_branch_passes_with_a_complete_hand_back_block(self):
        message = f"feat: lane\n\n{BLOCK}"
        self.assertEqual(handbackgate.required("cloud/t1", message), message)

    def test_a_cloud_branch_without_a_block_or_with_a_field_missing_is_refused(self):
        without = BLOCK.replace("Residuals: none\n", "")
        for label, message in {"no block": "feat: lane", "a field missing": f"feat: lane\n\n{without}"}.items():
            with self.subTest(label), self.assertRaisesRegex(handbackgate.Refused, "cloud/t1 needs the lane's hand-back block"):
                handbackgate.required("cloud/t1", message)

    def test_a_missing_parser_refuses_a_cloud_branch_and_never_passes_it(self):
        gone = mock.patch.object(handbackgate, "HANDBACK", Path("/nonexistent/handback.py"))
        with gone, self.assertRaisesRegex(handbackgate.Refused, "does not load"):
            handbackgate.required("cloud/t1", f"feat\n\n{BLOCK}")

    def test_an_installed_client_finds_the_installed_skill(self):
        home = Path("/home/somebody")
        installed = home / ".local" / "share" / "kvb-orchestrator" / "client" / "handbackgate.py"
        self.assertEqual(handbackgate.place(installed, home), home / ".agents" / "skills" / "kvb-org-parallel" / "scripts" / "handback.py")
        self.assertTrue(handbackgate.HANDBACK.is_file())


class TestRequestRefusesBeforeTheCardExists(HubCase):
    def asked(self, branch: str, message: str) -> subprocess.CompletedProcess:
        root = self.outside / branch.replace("/", "-")
        root.mkdir()
        home = root / "home"
        home.mkdir()
        env = {**os.environ, **GIT_ENV, "HOME": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude"), "CLAUDE_PROJECT_DIR": str(root)}
        repo, rules = scratch_repo(root), rules_dir(root)
        git(repo, "checkout", "-q", "-b", branch)
        notes, text = self.outside / "table.txt", self.outside / "message.txt"
        notes.write_text("95 3", encoding="utf-8")
        text.write_text(message, encoding="utf-8")
        args = argparse.Namespace(port=self.port, title="feat: lane", page=Path(self.page("w1.html", PAGE)), notes=notes, message=text, commit=None, upstream=None, upstream_branch=None, gate="pass", score="95 3", agent="Skills", row=None)
        here = os.getcwd()
        try:
            with mock.patch.dict(os.environ, env), mock.patch.object(staged_diff, "CACHE", self.outside / "cache.json"):
                os.chdir(repo)
                return subprocess.CompletedProcess([], 0, approval.request_review(args, rules, self.outside / "commits.json"), "")
        except approval.Refused as error:
            return subprocess.CompletedProcess([], 1, "", f"refused: {error}")
        finally:
            os.chdir(here)

    def test_a_cloud_branch_card_without_the_block_is_refused_and_one_with_it_is_prepared(self):
        refused = self.asked("cloud/t1", "feat: lane\n")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("cloud/t1 needs the lane's hand-back block", refused.stderr)
        prepared = self.asked("cloud/t2", f"feat: lane\n\n{BLOCK}\n")
        self.assertEqual((prepared.returncode, prepared.stderr), (0, ""))

    def test_a_card_for_another_branch_needs_no_block(self):
        done = self.asked("feature/t3", "feat: lane\n")
        self.assertEqual((done.returncode, done.stderr), (0, ""))


if __name__ == "__main__":
    unittest.main()
