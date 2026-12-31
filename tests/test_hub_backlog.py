"""The backlog (497) in the hub and in the page script: its list, order, groups and rounds."""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from _backlog_case import HALF_HOUR, NOW, SECRET, SHOP, BacklogCase, issue, requirement
from hub_case import HubCase
from hub_support import HUB

MODULE = HUB / "templates" / "backlog.js"
PROBE = Path(__file__).resolve().parent / "backlog_probe.js"
VIEW_PROBE = PROBE.with_name("backlog_view_probe.js")
FIRST, SECOND, WISH = f"issue:{SHOP}:1", f"issue:{SHOP}:2", f"document:{SECRET}:300-wish"


def trail(one: str, *behind: str) -> dict:
    return {"id": one, "behind": list(behind), "before": []}


class TestServed(HubCase):
    """The host's own look writes into the directory the hub mounts."""

    def setUp(self) -> None:
        super().setUp()
        self.host_side = BacklogCase()
        self.host_side.setUp()
        self.addCleanup(self.host_side.doCleanups)
        self.host_side.places = self.host_side.places._replace(out=self.kept / "github")
        self.host_side.places.out.mkdir()
        self.host_side.github.add(SHOP, {})
        self.host_side.github.add(SECRET, {"300-wish.md": requirement(300, 1, 4)}, private=True)
        self.host_side.issues = [issue(2, 1, []), issue(1, 9, [])]

    def board(self) -> dict | None:
        status, _, body = self.get("/api/board")
        self.assertEqual(status, 200, body)
        return json.loads(body)["backlog"]

    def keep(self, order: dict, before: dict) -> tuple[int, bytes]:
        body = json.dumps({"set": {"kanban.backlog": order}, "expect": {"kanban.backlog": before}}).encode()
        return self.patch(body, self.guard(self.host))

    def patch(self, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
        status, _, answer = self.call("PATCH", "/api/view", body, {**headers, "Content-Type": "application/json"})
        return status, answer

    def test_the_board_hands_out_the_list_of_the_last_look_in_its_order(self):
        self.assertIsNone(self.board())
        self.host_side.package("lost", "done", "# Lost\n", home="")
        self.host_side.look(NOW)
        found = self.board()
        self.assertEqual(found["homeless"], 1)
        self.assertEqual([(point["id"], point["private"], point["ticked"], point["boxes"]) for point in found["points"]], [(FIRST, False, 0, 0), (SECOND, False, 0, 0), (WISH, True, 1, 4)])
        self.assertEqual((found["t"], found["error"], found["scanners"], found["failed"]), (NOW, "", 0, 0))

    def test_a_look_that_failed_shows_in_the_age_and_leaves_the_points(self):
        self.host_side.look(NOW)
        points = self.board()["points"]
        self.host_side.github.error = "HTTP 502"
        self.host_side.look(NOW + HALF_HOUR)
        found = self.board()
        self.assertEqual((found["points"], found["t"], found["checked"]), (points, NOW, NOW + HALF_HOUR))
        self.assertIn("502", found["error"])

    def test_a_point_nobody_can_check_is_private_and_a_foreign_link_or_a_strange_id_is_dropped(self):
        file = self.host_side.places.out / "backlog.json"
        plain = {"id": FIRST, "kind": "issue", "group": "issue", "title": "One", "url": "https://evil.example/x"}
        file.write_text(json.dumps({"version": 1, "points": [plain, {**plain, "id": "issue:<b>:1"}, {**plain, "group": "own"}, {**plain, "kind": "note"}, "text"]}), encoding="utf-8")
        found = self.board()["points"]
        self.assertEqual([(point["id"], point["url"], point["private"], point["repo"]) for point in found], [(FIRST, "", True, SHOP)])
        file.write_text(json.dumps({"version": 2, "points": [plain]}), encoding="utf-8")
        self.assertIsNone(self.board())

    def test_the_order_of_the_operator_stays_after_the_next_look_and_after_a_restart(self):
        self.host_side.look(NOW)
        free, wanted = {"first": [], "next": []}, {"first": [WISH], "next": [trail(SECOND, FIRST)]}
        self.assertEqual(self.keep(wanted, free)[0], 200)
        self.host_side.issues.append(issue(3, 30, []))
        self.host_side.look(NOW + HALF_HOUR)
        self.reopen()
        self.assertEqual(json.loads(self.get("/api/view")[2])["kanban"]["backlog"], wanted)
        self.assertEqual(self.board()["points"][0]["id"], f"issue:{SHOP}:3")

    def test_an_order_with_a_point_in_both_lanes_or_twice_is_refused(self):
        free = {"first": [], "next": []}
        ids = [f"issue:{SHOP}:{at}" for at in range(10, 91)]
        nexts = ([FIRST], [{"id": FIRST}], [trail("")], [trail(FIRST), trail(FIRST, SECOND)], [trail(FIRST, SECOND, SECOND)], [trail(FIRST, *ids[:6])], [{**trail(FIRST), "before": ids[:6]}], [{**trail(FIRST), "before": FIRST}], [trail(one) for one in ids])
        for order in ({"first": [FIRST], "next": [trail(FIRST)]}, {"first": [FIRST, FIRST], "next": []}, {"first": ["<b>"], "next": []}, {"first": []}, *({"first": [], "next": one} for one in nexts)):
            with self.subTest(order=order):
                status, body = self.keep(order, free)
                self.assertEqual(status, 400, body)
        self.assertNotIn("backlog", json.loads(self.get("/api/view")[2])["kanban"])

    def test_an_order_taken_back_leaves_the_view_as_it_was_before_the_first_move(self):
        free, wanted = {"first": [], "next": []}, {"first": [WISH], "next": []}
        untouched = json.loads(self.get("/api/view")[2])
        self.assertEqual(self.keep(wanted, free)[0], 200)
        status, body = self.keep(wanted, free)
        self.assertEqual((status, json.loads(body)["paths"]), (409, ["kanban.backlog"]))
        status, body = self.keep(free, wanted)
        self.assertEqual((status, json.loads(body)), (200, untouched))
        self.reopen()
        self.assertEqual(json.loads(self.get("/api/view")[2]), untouched)


class TestKept(unittest.TestCase):
    def test_the_page_reads_an_order_the_view_does_not_hold_yet_and_sends_the_first_and_the_last_move(self):
        done = subprocess.run(["node", str(VIEW_PROBE), str(HUB / "templates" / "view-store.js")], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        found = json.loads(done.stdout)
        free, moved = {"first": [], "next": []}, {"first": [FIRST.replace(SHOP, "o/r")], "next": []}
        self.assertEqual((found["clean"], found["after"], found["last"]), (free, moved, free))
        self.assertEqual((found["kept"], found["back"], found["stored"]), (True, True, ["hidden", "board"]))
        self.assertEqual(found["bodies"], [{"set": {"kanban.backlog": after}, "expect": {"kanban.backlog": before}} for before, after in ((free, moved), (moved, free))])
        self.assertEqual((found["heard"][0], found["heard"][-1]), (1, 0))
        self.assertEqual(found["unknown"], "unknown view path kanban.order")


class TestPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", str(PROBE), str(MODULE)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.found = json.loads(done.stdout)

    def test_without_an_order_of_the_operator_the_queue_is_the_one_of_the_host_in_the_regular_lane(self):
        self.assertEqual(self.found["order"], [[name, "regular", place + 1] for place, name in enumerate("abcdef")])

    def test_a_point_moved_forward_keeps_everything_before_it_in_its_place(self):
        self.assertEqual(self.found["forward"], {"first": [], "next": ["ea|bcdf"], "order": list("aebcdf")})

    def test_a_point_moved_before_the_first_one_stands_in_the_priority_lane(self):
        self.assertEqual(self.found["front"], {"first": ["e"], "next": [], "order": list("eabcdf")})
        self.assertEqual(self.found["second"], {"first": ["e", "c"], "next": [], "order": list("ecabdf")})
        self.assertEqual(self.found["beforePriority"]["first"], ["e", "f", "c"])

    def test_after_the_next_look_a_moved_point_stands_before_what_it_stood_before(self):
        self.assertEqual(self.found["lookedAgain"], [["new", "e", "b", "c", "d", "f"], ["e", "new", "b", "c", "d", "f"]])

    def test_a_moved_point_that_is_away_for_a_look_comes_back_to_the_place_the_operator_gave_it(self):
        away = self.found["away"]
        self.assertEqual(away["gone"], list("cabd"))
        self.assertEqual(away["returned"], {"first": ["e", "c"], "next": ["da|b", "fa|bd"], "order": list("ecafdb")})

    def test_every_step_of_four_hundred_moves_one_point_by_one_place_and_no_other(self):
        self.assertEqual(self.found["wrong"], 0)

    def test_a_point_far_down_moves_one_place_and_finds_it_again_when_the_one_before_it_is_gone(self):
        self.assertEqual(self.found["deep"], {"held": [[["n900"], ["n898", "n897", "n896", "n895", "n894"], ["n899", "n901", "n902", "n903", "n904"]]], "places": [900, 899]})

    def test_a_moved_point_stays_before_the_same_one_when_a_round_took_all_it_stood_behind(self):
        self.assertEqual(self.found["taken"], ["m1", "m2", "m3", "m20", "m9"])
        self.assertEqual(self.found["pair"], list("febcd"))

    def test_a_point_moved_to_the_front_of_its_lane_stands_before_a_new_one_too(self):
        self.assertEqual(self.found["leading"], ["e", "c", "f", "new", "b", "d"])

    def test_nothing_moves_when_another_page_took_the_point_to_stand_beside_out_of_the_lane(self):
        self.assertEqual(self.found["lost"], [True, True, True])

    def test_past_the_limit_of_the_hub_the_places_of_points_that_are_gone_go_first(self):
        self.assertEqual(self.found["crowded"], {"first": [80, "old0"], "next": [80, "ea|fbcd", "fea|bcd", "gone1|"]})

    def test_a_point_moved_back_or_down_leaves_the_others_where_they_were(self):
        self.assertEqual(self.found["behind"]["order"], list("ebcadf"))
        self.assertEqual(self.found["back"], {"first": [], "next": [], "order": list("abcdef")})
        self.assertEqual(self.found["backBefore"], {"first": [], "next": ["fa|bcd"], "order": list("afbcde")})

    def test_one_step_up_or_down_crosses_the_lanes_and_ends_with_the_queue(self):
        steps = self.found["steps"]
        self.assertEqual([steps[name] and "".join(steps[name]["order"]) for name in ("up", "upOver", "firstUp", "down", "downOut", "last")], ["acbdef", None, "eabcdf", "bacdef", "aebcdf", None])
        self.assertEqual((steps["firstUp"]["first"], steps["downOut"]["first"]), (["e", "a"], []))

    def test_eight_points_stand_open_and_no_empty_group_is_shown(self):
        self.assertEqual(self.found["eight"], [["note"], ["1 p0", "2 p1", "3 i0", "4 i1", "5 i2", "6 i3", "7 i4", "8 d0"]])

    def test_every_other_point_is_in_its_group_whose_head_says_how_many_it_holds(self):
        self.assertEqual(self.found["folded"][1][8:], ["Nearly done: 1", "Begun: 1", "Not begun: 1"])
        self.assertEqual(self.found["opened"][1][8:], ["Nearly done: 1", "9 d1", "Begun: 1", "Not begun: 1"])

    def test_the_eight_count_over_both_lanes_and_the_note_goes_to_the_first_open_lane(self):
        priority, regular = self.found["lanes"]
        self.assertEqual(priority, ["1 d2", "2 d3"])
        self.assertEqual((regular[0], len(regular), regular[7:]), ("note", 9, ["Open issues: 1", "Nearly done: 2"]))
        self.assertEqual(self.found["absent"], "untouched")

    def test_two_small_issues_of_one_repository_are_one_task_and_everything_else_one_of_its_own(self):
        self.assertEqual(self.found["tasks"], [["o/shop", ["1", "3"]], ["o/shop", ["2"]], ["o/other", ["4"]], ["o/shop", ["cart"]], ["o/shop", ["497"]]])

    def test_the_order_names_each_task_with_its_links_and_starts_nothing(self):
        lines = self.found["text"].split("\n")
        self.assertEqual(lines[1], "1. o/shop: issue #1 https://github.com/o/r/1; issue #3 https://github.com/o/r/3 (small issues, one task)")
        self.assertIn("package cart, read it with fresh eyes", lines[4])
        self.assertIn("requirement 497", lines[5])
        self.assertIn("starts no agent", lines[-1])

    def test_the_cost_is_the_median_of_the_agents_that_ended_and_unknown_with_too_few(self):
        self.assertEqual(self.found["estimate"], {"hours": 6, "of": 3, "end": 104 * 3600})
        self.assertEqual(self.found["newest"], 100)
        self.assertEqual(self.found["full"], {"hours": 6, "of": 3, "end": None})
        self.assertEqual((self.found["few"], self.found["nobody"]), ({"hours": None, "of": 2, "end": None}, {"hours": None, "of": 0, "end": None}))


if __name__ == "__main__":
    unittest.main()
