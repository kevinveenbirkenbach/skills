from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from hub_support import GIT_ENV, REPO_ROOT
from kvb_orchestrator.inbox import decision_item, item_base

SCRIPTS = REPO_ROOT / "skills" / "kvb-code-review" / "scripts"
OPTIONS = [{"label": "Keep blocked", "description": ""}, {"label": "Waive", "description": ""}]


def review_stamp():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("review_stamp_waiver_cards", SCRIPTS / "review_stamp.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def card(question: str, recommended: str) -> dict:
    return decision_item(item_base(), {"id": "d-1", "created_ts": 0, "question": question, "agent": "HA Database", "options": OPTIONS, "recommended": recommended})


class TestWaiverCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = tempfile.TemporaryDirectory()
        repo = Path(cls.scratch.name)
        env = {**os.environ, **GIT_ENV}
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "base"], cwd=repo, check=True, env=env)
        with unittest.mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(repo / "council")}):
            cls.question = review_stamp().question(repo)

    @classmethod
    def tearDownClass(cls):
        cls.scratch.cleanup()

    def test_the_waiver_question_of_the_review_skill_makes_a_waiver_card_that_is_never_green(self):
        item = card(self.question, "Waive")
        self.assertEqual((item["waiver"], item["green"]), (True, False))

    def test_another_decision_with_a_recommendation_stays_green(self):
        item = card("Which branch first?", "Keep blocked")
        self.assertEqual((item["waiver"], item["green"]), (False, True))


if __name__ == "__main__":
    unittest.main()
