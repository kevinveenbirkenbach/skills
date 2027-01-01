from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

PROBES = Path(__file__).resolve().parent / "fixtures" / "pagefaults"
NODE = shutil.which("node")
PAGED = "300"


def probe(name: str, *args: str) -> dict:
    """Args:
        name: a script of tests/fixtures/pagefaults, which runs the real
            templates in a small page of its own.
        args: what the script takes, such as the height of the window.

    Returns:
        What it saw.
    """
    done = subprocess.run([str(NODE), str(PROBES / f"{name}.js"), *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


@unittest.skipUnless(NODE, "node runs the page scripts")
class RingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.seen = probe("ring")

    def test_the_ring_rests_while_the_pointer_is_over_it(self) -> None:
        self.assertEqual([False, True, False], [self.seen[key] for key in ("idle", "hovered", "left")])

    def test_the_ring_rests_while_a_point_has_the_focus(self) -> None:
        self.assertEqual([True, False], [self.seen[key] for key in ("focused", "blurred")])

    def test_the_ring_rests_while_a_detail_is_open_and_shows_it_as_text(self) -> None:
        self.assertEqual({"shown": True, "still": True, "words": True, "markup": 0}, self.seen["opened"])

    def test_the_close_button_shuts_the_detail_and_gives_the_focus_back(self) -> None:
        self.assertEqual("Close", self.seen["closer"])
        self.assertEqual({"shown": False, "focus": True}, self.seen["byButton"])

    def test_escape_shuts_the_detail_and_nothing_behind_it(self) -> None:
        self.assertEqual({"shown": False, "spent": True, "heard": []}, self.seen["byEscape"])
        self.assertEqual(["Escape"], self.seen["nextEscape"])

    def test_a_press_outside_shuts_the_detail_and_one_inside_does_not(self) -> None:
        self.assertEqual([True, False], [self.seen["pressInside"], self.seen["byPress"]])

    def test_a_second_click_on_the_point_shuts_the_detail(self) -> None:
        self.assertEqual([True, False], [self.seen["swapped"]["shown"], self.seen["again"]])

    def test_an_escape_in_another_place_leaves_the_detail_alone(self) -> None:
        self.assertEqual({"shown": True, "heard": ["Escape"]}, self.seen["elsewhere"])

    def test_the_detail_moves_into_the_visible_part_of_its_card(self) -> None:
        self.assertEqual(["-83px", "18px"], [self.seen["shift"], self.seen["shiftLeft"]])

    def test_a_ring_that_left_the_page_takes_no_key(self) -> None:
        self.assertEqual(["Escape"], self.seen["gone"]["heard"])


@unittest.skipUnless(NODE, "node runs the page scripts")
class MatchTest(unittest.TestCase):
    def test_a_card_closed_during_a_read_goes_at_once(self) -> None:
        self.assertEqual({"late": ["old"], "reads": 2, "cards": []}, probe("closed"))

    def test_the_accept_after_a_rejected_bind_signs_what_still_waits(self) -> None:
        for moment in ("quiet", "refreshing"):
            with self.subTest(moment):
                seen = probe("binds", moment)
                self.assertEqual([["Stage 2.0", "Tools 2.0"]], seen["signed"])
                self.assertNotIn("Waiting sessions changed", seen["toasts"])

    def test_a_diff_that_did_not_load_is_asked_for_again(self) -> None:
        self.assertEqual(3, probe("diff")["diffs"])

    def test_a_diff_that_keeps_failing_is_told_once_and_shows_once_it_loads(self) -> None:
        seen = probe("diff")
        self.assertEqual(["loading", "failed"], seen["failing"])
        self.assertEqual([[False], False], [seen["loaded"], seen["told"]])


@unittest.skipUnless(NODE, "node runs the page scripts")
class ReadTest(unittest.TestCase):
    def test_an_older_answer_never_paints_over_newer_grants(self) -> None:
        self.assertEqual({"first": ["newer"], "late": ["newer"], "next": ["newest"]}, probe("grants"))

    def test_a_tile_moved_just_before_a_reload_stays_moved(self) -> None:
        seen = probe("view")
        self.assertEqual((seen["stored"], 1), (seen["shown"], seen["drawn"]))
        self.assertEqual([0, 0], [seen["fresh"], seen["idle"]])

    def test_a_reload_takes_no_tile_back_that_is_moved_while_it_reads(self) -> None:
        wanted, shown, stored = probe("view")["busy"]
        self.assertEqual([wanted, wanted], [shown, stored])

    def test_a_console_taken_from_the_page_stays_where_it_was_read(self) -> None:
        seen = probe("console")
        self.assertEqual([200, 300, 200, 200, 100, 0], [seen[key] for key in ("followed", "read", "taken", "later", "quick", "back")])
        self.assertTrue(seen["kept"])


@unittest.skipUnless(NODE, "node runs the page scripts")
class FocusTest(unittest.TestCase):
    def test_the_board_keeps_the_focus_through_the_redraw_of_every_minute(self) -> None:
        minute = probe("board", PAGED)["minute"]
        self.assertEqual({"card", "move", "lane", "edge"}, set(minute))
        for name, (before, after, redrawn) in minute.items():
            with self.subTest(name):
                self.assertEqual((before, True), (after, redrawn))

    def test_a_menu_of_a_card_stays_open_while_it_is_read_and_closed_after_a_pick(self) -> None:
        seen = probe("board", PAGED)
        self.assertEqual([["BUTTON", True], ["LI", False]], [seen["reading"], seen["picked"]])

    def test_a_limit_typed_while_the_board_redraws_keeps_its_words_and_the_focus(self) -> None:
        self.assertEqual({"opened": True, "redrawn": True, "value": "12", "focus": True}, probe("board", PAGED)["limit"])

    def test_a_resize_never_puts_the_focus_back_on_a_card_that_was_left(self) -> None:
        self.assertEqual(["LI||two", "none"], probe("board", PAGED)["resized"])

    def test_an_edge_marker_puts_the_focus_on_the_far_card_also_after_a_fade(self) -> None:
        seen = probe("board", PAGED)
        self.assertEqual(["LI||far", "LI||one"], [seen["jumped"]["seat"], seen["faded"]["seat"]])

    def test_a_linked_data_row_keeps_the_focus_without_a_scroll(self) -> None:
        seen = probe("data")
        self.assertEqual(["TR j2", True, "TR j2", 0], [seen[key] for key in ("linked", "redrawn", "row", "still")])

    def test_a_link_in_a_data_row_keeps_the_focus_and_no_row_takes_it(self) -> None:
        seen = probe("data")
        self.assertEqual(["BUTTON j2", "BODY"], [seen["control"], seen["nobody"]])

    def test_a_linked_data_row_keeps_its_outline_until_another_row_opens(self) -> None:
        seen = probe("data")
        self.assertEqual([["j2"], ["j2"], ["j2"], []], [seen[key] for key in ("marked", "after", "redraw", "cleared")])

    def test_the_outline_of_a_passing_mark_goes(self) -> None:
        seen = probe("data")
        self.assertEqual([["j2", "j1"], ["j2"]], [seen["other"], seen["passed"]])

    def test_a_row_that_arrives_comes_up_while_the_store_is_empty_or_the_search_hides_every_row(self) -> None:
        seen = probe("data-empty")
        self.assertEqual({"rows": [], "says": True, "cells": 0, "count": "0 of 0 rows"}, seen["empty"])
        self.assertEqual({"rows": ["j1"], "says": False, "cells": 2, "count": "1 of 1 rows"}, seen["arrived"])
        self.assertEqual({"rows": [], "says": True, "cells": 0, "count": "0 of 1 rows (0 match)"}, seen["hidden"])
        self.assertEqual({"rows": [], "says": True, "cells": 0, "count": "0 of 2 rows (0 match)"}, seen["still"])
        self.assertEqual({"rows": ["x3"], "says": False, "cells": 2, "count": "1 of 3 rows (1 match)"}, seen["matched"])


@unittest.skipUnless(NODE, "node runs the page scripts")
class RadioLogTest(unittest.TestCase):
    def test_a_rename_shows_in_the_log_with_the_next_answer_and_no_new_message(self) -> None:
        found = probe("radiolog")
        self.assertEqual((found["before"], found["renamed"]), (["Skills → Main"], ["Tests → Main"]))

    def test_a_chip_on_an_old_name_moves_to_the_name_of_now_and_is_kept_so(self) -> None:
        chips = {"class": "post", "from": "Tests", "to": "", "agent": "Tests"}
        self.assertEqual(probe("radiolog")["moved"], {"chips": chips, "says": ["Tests"], "rows": ["Tests → Main"], "kept": chips})

    def test_a_chip_whose_name_nobody_or_more_than_one_agent_left_says_so_and_stays(self) -> None:
        found = probe("radiolog")
        self.assertEqual({name: (found[name]["chips"]["from"], found[name]["says"], found[name]["kept"]) for name in ("gone", "two", "quiet")}, {
            "gone": ("Gone", ["Gone: nobody in this time range goes by it"], None),
            "two": ("Skills", ["Skills: nobody in this time range goes by it"], None),
            "quiet": ("Gone", ["Gone"], None),
        })


class DialogTest(unittest.TestCase):
    def test_words_typed_while_a_dialog_sends_stay(self) -> None:
        seen = probe("dialogs")
        for name in ("agent", "person", "source"):
            with self.subTest(name):
                self.assertEqual({"quiet": "", "more": " and more", "other": "changed", "refused": "first and more"}, seen[name])

    def test_the_line_finds_its_node_within_a_second(self) -> None:
        seen = probe("popup")
        self.assertEqual([False, True, True], [seen[key] for key in ("covered", "uncovered", "late")])

    def test_the_search_for_a_node_ends_with_it_or_with_the_popup(self) -> None:
        seen = probe("popup")
        self.assertEqual([0, True, 0, 0, 0], [seen[key] for key in ("quiet", "one", "closed", "waiting", "free")])


if __name__ == "__main__":
    unittest.main()
