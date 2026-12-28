from __future__ import annotations

import unittest

from _focus_support import MATCH, probed


class TestMatchOverview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MATCH.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_c_on_file_page_three_shows_the_summary_and_c_again_shows_page_three(self):
        self.assertEqual([step["page"] for step in self.data["overview"]], [7, 2, 7, 2, 7, 2])
        self.assertTrue(all(step["taken"] for step in self.data["overview"]))

    def test_comma_does_the_same_as_c(self):
        self.assertEqual([step["page"] for step in self.data["overview"][2:4]], [7, 2])

    def test_c_on_a_summary_nobody_left_a_file_for_goes_to_the_last_file(self):
        self.assertEqual(self.data["overviewFresh"]["page"], 6)

    def test_c_x_and_shift_x_do_nothing_outside_file_mode(self):
        self.assertEqual(self.data["overviewClosed"], {"taken": False, "calls": []})
        self.assertEqual([found["taken"] for found in self.data["selectClosed"]], [False, False])

    def test_x_marks_every_file_fine_and_stays_on_the_page(self):
        found = self.data["selectAll"]
        self.assertEqual((found["key"]["taken"], found["page"]), (True, 2))
        self.assertEqual(found["verdicts"], {f"src/f{number}.py": "fine" for number in range(1, 8)})

    def test_x_keeps_the_seen_gate_a_file_never_opened_stays_unseen(self):
        self.assertEqual(self.data["selectAll"]["unseen"], ["src/f6.py"])

    def test_backspace_takes_one_file_of_the_sweep_back(self):
        self.assertEqual(self.data["selectAllUndo"]["verdicts"], 6)

    def test_shift_x_removes_every_verdict(self):
        self.assertEqual((self.data["selectNone"]["key"]["taken"], self.data["selectNone"]["verdicts"]), (True, {}))

    def test_the_summary_page_shows_both_as_buttons_that_do_the_same(self):
        self.assertEqual(self.data["sweepButtons"], ["All fine", "None"])
        self.assertEqual(self.data["sweepAll"], ["fine"] * 7)
        self.assertEqual(self.data["sweepNone"], [])

    def test_negative_control_a_c_that_always_goes_to_the_summary_never_comes_back(self):
        back = "    focusGo(card, Math.min(Math.max(focus.left === undefined ? last : focus.left, 0), last));"
        self.assertIn(back, self.source)
        found = probed(self.source.replace(back, "    focusGo(card, last + 1);", 1))
        self.assertEqual([step["page"] for step in found["overview"]][:2], [7, 7])

    def test_negative_control_an_x_that_stops_at_the_verdicts_leaves_files_unjudged(self):
        sweep = "    judgeFiles(card, changed, verdict);\n    focus.released = null;"
        self.assertIn(sweep, self.source)
        found = probed(self.source.replace(sweep, "    focus.released = null;", 1))
        self.assertNotEqual(found["selectAll"]["verdicts"], {f"src/f{number}.py": "fine" for number in range(1, 8)})


if __name__ == "__main__":
    unittest.main()
