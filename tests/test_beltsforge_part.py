from __future__ import annotations

import contextlib
import importlib
import io
import unittest

from hub_support import iso

forge = importlib.import_module("beltsforge")
PART = {"incomplete_results": True, "items": [{"url": "https://api.github.com/repos/infinito-nexus/core/pulls/71", "created_at": iso(1_800_000_000.0)}]}


class TestBeltsForgePart(unittest.TestCase):
    def test_a_search_github_answers_with_a_part_of_its_results_counts_none_of_them(self):
        with self.assertRaisesRegex(forge.SourceFailed, "a part of its results only"):
            forge.searched("q", lambda url: PART)
        self.assertEqual(len(forge.searched("q", lambda url: {**PART, "incomplete_results": False})), 1)

    def test_a_login_answered_in_part_waits_and_the_next_one_is_searched(self):
        figures = {"round": 1.0, "logins": {}, "reviews": {}}
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            pending = forge.gather(figures, [("alice", False), ("bob", False)], 2.0, lambda url: PART if "alice" in url else {"incomplete_results": False, "items": []}, lambda: None)
        self.assertEqual((pending, list(figures["logins"])), (1, ["bob"]))
        self.assertIn("alice: GitHub's search ran out of time", said.getvalue())


if __name__ == "__main__":
    unittest.main()
