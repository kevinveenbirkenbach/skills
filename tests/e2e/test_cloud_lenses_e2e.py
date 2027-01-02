from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _review_runs_fake as fake
from _answer_support import DESK, PHONE, AnswerKit, Press
from _match_support import MatchCase, git, staged_repo
from hub_e2e_browser import needs_chromium


@needs_chromium
class TestCloudLenses(AnswerKit, MatchCase):
    def test_the_card_of_a_commit_names_the_lenses_read_in_the_cloud(self):
        repo = staged_repo(self.work)
        review = self.add(repo)
        fake.stored(self.council, "clouds", {git(repo, "write-tree").strip(): {"head": "a" * 40, "lenses": ["standards", "legal"]}}, time.time())
        for size in (PHONE, DESK):
            with self.subTest(size=size):
                found = self.answered("match", Press(size, "keyboard", 0), [{"stage": "match", "id": f"review:{review}"}], "530-lenses")[0]
                self.assertEqual((found.get("cloud"), found.get("wide")), ("Read in the cloud: legal, standards", False), found)


if __name__ == "__main__":
    unittest.main()
