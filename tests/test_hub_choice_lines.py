from __future__ import annotations

import importlib
import unittest

importlib.import_module("hub_support")
from kvb_orchestrator.choosing import picks

SINGLE = {"options": [{"label": "main"}, {"label": "dev"}]}
MULTI = {**SINGLE, "multi": True}


class TestChoiceLines(unittest.TestCase):
    def test_other_text_with_line_breaks_is_a_valid_answer(self):
        self.assertTrue(picks(SINGLE, "first line\nsecond line"))
        self.assertTrue(picks(MULTI, "main\nplus a note"))

    def test_lines_that_are_all_labels_stay_a_pick(self):
        self.assertFalse(picks(SINGLE, "main\ndev"))
        self.assertTrue(picks(MULTI, "main\ndev"))
        self.assertFalse(picks(MULTI, "dev\nmain"))

    def test_one_line_answers_keep_their_rules(self):
        self.assertTrue(picks(SINGLE, "main"))
        self.assertTrue(picks(SINGLE, "Keep the old one"))
        self.assertFalse(picks(SINGLE, " padded "))


if __name__ == "__main__":
    unittest.main()
