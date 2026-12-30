"""The review models an install finds edited by hand (requirement 479)."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_install import home_tree

HUB_SETTINGS = ".local/state/kvb-orchestrator/settings.json"


class TestInstallReviewModels(unittest.TestCase):
    def home_install(self, root: Path, settings: str) -> subprocess.CompletedProcess:
        command, env = home_tree(root, True, planted={HUB_SETTINGS: settings})
        return subprocess.run(command, env=env, capture_output=True, text=True, check=False)

    def test_the_home_install_names_each_review_model_edited_by_hand_with_its_row_and_changes_nothing(self):
        lenses = {"small": {"reviewer": "haiku"}, "medium": {"standards": "sonnet", "legal": "haiku"}, "full": {"standards": "opus", "blocker": "fable"}}
        text = json.dumps({"review": {"lines": 250, "harnesses": {"claude-code": {"models": ["opus"], "lenses": lenses}, "gemini-cli": {"models": ["pro"], "lenses": {"full": {"legal": "pro"}}}}}})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            done = self.home_install(root, text)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual((root / "home" / HUB_SETTINGS).read_text(encoding="utf-8"), text)
        named = re.findall(r"^  (\S+ \S+ \S+: \S+, row \S+) of the routing matrix names (.+)$", done.stdout, re.MULTILINE)
        self.assertEqual(named, [("claude-code medium standards: sonnet, row review-standards", "opus"), ("claude-code full blocker: fable, row review-blocker", "opus"),
                                 ("gemini-cli full legal: pro, row review-legal", "no model")])

    def test_unreadable_review_models_are_said_and_the_install_goes_on_with_a_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            done = self.home_install(root, "{")
            self.assertEqual(done.returncode, 1)
            self.assertIn("could not be compared with the routing matrix", done.stderr)
            self.assertTrue((root / "home" / ".agents").exists())


if __name__ == "__main__":
    unittest.main()
