"""Exercise small views of the page that read again, name who coordinates and keep what was saved."""

from __future__ import annotations

import unittest

from test_hub_page_faults import NODE, probe


@unittest.skipUnless(NODE, "node runs the page scripts")
class PackagesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.seen = probe("packages")

    def test_the_first_look_takes_the_words_away_and_a_later_one_draws_nothing_anew(self) -> None:
        self.assertEqual([[True, True], [False, True], [False, False]], self.seen["looks"])

    def test_a_failed_read_of_the_texts_rests_shortly_and_is_tried_again_at_the_next_redraw(self) -> None:
        reads = [(self.seen[name]["reads"], self.seen[name]["failed"]) for name in ("opened", "soon", "later")]
        self.assertEqual([(1, True), (1, True), (2, True)], reads)

    def test_a_click_tries_a_failed_read_again_at_once_and_what_was_read_stays(self) -> None:
        shown = {"reads": 3, "failed": False, "shown": True}
        self.assertEqual([shown, True, shown], [self.seen[name] for name in ("clicked", "focus", "rest")])


@unittest.skipUnless(NODE, "node runs the page scripts")
class CircleBoardsTest(unittest.TestCase):
    def test_a_saved_project_openproject_does_not_name_shows_by_its_id_and_can_be_taken_away(self) -> None:
        seen = probe("circleboards")
        self.assertEqual({"circle:lost": "Project 41", "circle:known": "Shop", "circle:none": "No project", "circle:far": "flat: Project 3"}, {name: found["shown"] for name, found in seen["before"].items()})
        self.assertEqual(["Project 41", "Project 7", "No project", "flat: Project 3"], [found["shown"] for found in seen["unread"].values()])
        self.assertEqual([["No project", "Shop", "Project 41"], ["No project", "Shop"]], [seen["before"][name]["choices"] for name in ("circle:lost", "circle:known")])
        self.assertEqual(("No project", {"known": 7, "far": "flat:3"}), (seen["after"]["circle:lost"]["shown"], seen["boards"]))


@unittest.skipUnless(NODE, "node runs the page scripts")
class RoundTest(unittest.TestCase):
    def test_a_round_goes_to_who_holds_the_chair_and_none_opens_while_nobody_does(self) -> None:
        seen = probe("round", "Cosmos")
        self.assertIn("signs a call to Cosmos, who writes the briefs", seen["held"]["words"][0])
        self.assertEqual(([], 1), (seen["vacant"]["words"], seen["vacant"]["ticked"]))
        self.assertIn("Appoint one on the page Agents", seen["vacant"]["toasts"][0][1])


if __name__ == "__main__":
    unittest.main()
