from __future__ import annotations

import unittest
import unittest.mock

from test_cloud_answers import HOLE, AnswerCase, cloudpart_answers


class TestPrivateFindings(AnswerCase):
    """An answer can become a public comment, and its question goes with it."""

    def test_a_question_whose_title_quotes_a_private_finding_gets_no_answer_whoever_writes_it(self):
        self.package(1)
        self.answered("line", "Blue.", question=f"Why is it so: {HOLE}?")
        self.answered("own", "Blue.", question=f"Why is it so: {HOLE}?", decision="d-1", by="Operator")
        self.turn()
        for name in ("line", "own"):
            self.assertIn("quotes a private finding", self.states()[name][1])
        self.assertEqual(self.said_to(), [])

    def test_an_answer_nobody_clicked_never_goes_below_a_pull_request(self):
        self.package(1)
        self.agents["walle-tv"] |= {"status": {"state": "working"}, "pull": {"number": 7}}
        self.answered("line", "Blue.")
        self.answered("clicked", "Blue.", decision="d-1")
        reach = cloudpart_answers.cloudreach
        with unittest.mock.patch.object(reach, "into_session", return_value=("failed", "it ended")), unittest.mock.patch.object(reach, "below_pull", return_value=("sent", "")) as below:
            self.turn()
        self.assertEqual(self.states(), {"line": ("failed", reach.NO_CLICK), "clicked": ("sent", "")})
        self.assertEqual([call.args[2] for call in below.call_args_list], ["clicked"])

    def test_a_private_part_larger_than_anybody_compares_keeps_an_answer_here(self):
        self.package(1)
        self.answered("line", "Blue, as the page beside it has it too.")
        with unittest.mock.patch.object(cloudpart_answers.cloudshelf, "READ", 9):
            self.turn()
        self.assertEqual((self.states()["line"][0], self.said_to()), ("failed", []))


if __name__ == "__main__":
    unittest.main()
