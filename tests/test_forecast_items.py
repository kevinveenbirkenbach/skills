from __future__ import annotations

import unittest

import _forecast_support as given


class TestItems(unittest.TestCase):
    def setUp(self):
        self.out = [{"id": f"v{number}", "ready": given.at(100 * number), "released": given.at(100 * number + 30)} for number in range(5)]

    def test_each_task_has_its_own_start_end_and_cost(self):
        found = given.whole(given.steady(40, 3))["tasks"]
        self.assertEqual([one_task["id"] for one_task in found], ["plan-0", "plan-1", "plan-2"])
        self.assertEqual([one_task["end"]["middle"] for one_task in found], ["2026-12-01T11:00:00Z", "2026-12-01T11:00:00Z", "2026-12-01T12:00:00Z"])
        self.assertEqual((found[2]["start"]["middle"], given.sides(found[2]["percent"])), ("2026-12-01T11:00:00Z", (2, 2, 2)))

    def test_a_cost_is_as_old_as_the_reading_behind_it_and_an_end_as_old_as_the_tasks(self):
        found = given.steady(40, 1)
        found = given.whole(given.changed(found, now=given.at(660), tasks=[*found["tasks"], given.task("late", 660)]))["tasks"][0]
        self.assertEqual((found["percent"]["age_minutes"], found["end"]["age_minutes"]), (60, 0))

    def test_the_start_of_a_running_task_is_measured(self):
        found = given.steady(40, 1)
        found["planned"][0]["started"] = given.at(570)
        self.assertEqual(given.whole(found)["tasks"][0]["start"], {"value": "measured", "unit": "time", "amount": "2026-12-01T09:30:00Z", "as_of": "2026-12-01T09:30:00Z", "age_minutes": 30})

    def test_a_release_comes_out_as_long_after_its_last_task_as_the_others(self):
        found = given.steady(40, 6, releases=self.out)
        found["planned"][0]["release"] = found["planned"][3]["release"] = "v9"
        self.assertEqual([(one_release["id"], one_release["tasks"], given.sides(one_release)) for one_release in given.whole(found)["releases"]], [("v9", 2, ("2026-12-01T12:30:00Z",) * 3)])

    def test_a_release_without_a_task_left_counts_from_when_it_was_ready(self):
        found = given.whole(given.steady(40, 0, releases=[*self.out, {"id": "v9", "ready": given.at(590)}]))["releases"]
        self.assertEqual([(one_release["id"], one_release["middle"]) for one_release in found], [("v9", "2026-12-01T10:20:00Z")])

    def test_a_release_with_a_task_left_is_not_ready_yet(self):
        found = given.steady(40, 1, releases=[*self.out, {"id": "v9", "ready": given.at(590)}])
        found["planned"][0]["release"] = "v9"
        self.assertEqual([one_release["middle"] for one_release in given.whole(found)["releases"]], ["2026-12-01T11:30:00Z"])

    def test_a_release_that_waits_already_does_not_come_out_in_the_past(self):
        out = [{"id": f"v{took}", "ready": given.at(100), "released": given.at(100 + took)} for took in given.DOUBLING]
        found = given.whole(given.steady(40, 0, releases=[*out, {"id": "v9", "ready": given.at(500)}]))["releases"][0]
        self.assertGreater(given.since_start(found["low"]), 600)

    def test_a_ready_release_that_takes_longer_than_all_others_comes_out_from_now_on(self):
        found = given.whole(given.steady(40, 0, releases=[*self.out, {"id": "v9", "ready": given.at(560)}]))["releases"][0]
        self.assertEqual(given.sides(found), ("2026-12-01T10:00:00Z",) * 3)

    def test_a_release_that_is_out_shows_its_measured_time(self):
        found = given.steady(40, 1, releases=self.out)
        found["planned"][0]["release"] = "v4"
        found = given.whole(found)["releases"]
        self.assertEqual([(one_release["id"], one_release["value"], one_release["amount"]) for one_release in found], [("v4", "measured", "2026-12-01T07:10:00Z")])

    def test_four_measured_releases_are_not_enough(self):
        found = given.steady(40, 1, releases=self.out[:4])
        found["planned"][0]["release"] = "v9"
        self.assertEqual(given.whole(found)["releases"], [{"id": "v9", "tasks": 1, "value": "not enough data", "of": "measured releases", "cases": 4, "needed": 5}])

    def test_the_next_clicks_are_the_open_ones_and_then_the_ends_in_their_order(self):
        found = given.steady(40, 3, clicks=[{"id": "card", "since": given.at(540)}], places=1)
        found["planned"][2]["click"] = found["planned"][0]["click"] = True
        found = given.whole(found)["clicks"]
        self.assertEqual([one_click["id"] for one_click in found], ["card", "plan-0", "plan-2"])
        self.assertEqual((found[0]["value"], found[0]["amount"], found[1]["middle"]), ("measured", 60, "2026-12-01T11:00:00Z"))


class TestNotes(unittest.TestCase):
    def about(self, found: dict) -> list[str]:
        return [note["about"] for note in given.whole(found)["notes"]]

    def test_a_calm_plan_has_no_note(self):
        found = given.refilled(given.steady(40, 2), 1200)
        found["planned"][0]["started"] = given.at(570)
        self.assertEqual(self.about(found), [])

    def test_a_budget_that_ends_before_its_refill_is_one_note_with_the_same_cause_later(self):
        found = given.steady(94, 8)
        notes, later = given.whole(found)["notes"], given.whole(given.refilled(given.changed(found, now=given.at(610)), given.WEEK + 0.02))["notes"]
        self.assertEqual([note["about"] for note in notes], ["budget"])
        self.assertEqual([note["cause"] for note in notes], [note["cause"] for note in later])
        self.assertEqual(notes[0]["number"]["middle"], "2026-12-01T11:12:00Z")

    def test_a_release_is_a_note_only_outside_its_range_on_record(self):
        out = [{"id": f"v{number}", "ready": given.at(100 * number), "released": given.at(100 * number + 30)} for number in range(5)]
        found = given.refilled(given.steady(40, 1, releases=out), 1200)
        found["planned"][0]["release"] = "v9"
        for low, high, expected in ((680, 700, []), (600, 689, ["release"]), (691, 800, ["release"])):
            with self.subTest(low=low):
                self.assertEqual(self.about({**found, "promised": [{"id": "v9", "low": given.at(low), "high": given.at(high), "given": given.at(500)}]}), expected)

    def test_a_task_is_a_note_once_it_runs_longer_than_nine_of_ten(self):
        tasks = [given.task(f"t{minutes}", 500 + minutes, minutes=minutes) for minutes in range(1, 20)]
        for began, expected in ((983, []), (981, ["task"])):
            with self.subTest(began=began):
                self.assertEqual(self.about(given.record(1000, tasks, planned=[{**given.plan(1)[0], "started": given.at(began)}])), expected)

    def test_a_task_beyond_all_of_a_few_cases_is_a_note(self):
        for began, expected in ((900, []), (830, ["task"])):
            with self.subTest(began=began):
                self.assertEqual(self.about(given.doubling(planned=[{**given.plan(1)[0], "started": given.at(began)}])), expected)

    def test_a_cause_keeps_its_words_when_more_is_known(self):
        found = given.steady(94, 8, clicks=[])
        found["planned"][0]["started"] = given.at(400)
        found["planned"][0]["repository"] = "o/other"
        found["tasks"] += [given.task(f"other-{number}", 300, repository="o/other") for number in range(4)]
        later = given.refilled(given.changed(found, tasks=[*found["tasks"], given.task("other-4", 300, repository="o/other")]), given.WEEK + 0.02)
        before, after = given.whole(found)["notes"], given.whole(later)["notes"]
        self.assertEqual([one_note["basis"]["step"] for one_note in (*before, *after) if one_note["about"] == "task"], ["build", "build in o/other"])
        self.assertEqual([one_note["cause"] for one_note in before], [one_note["cause"] for one_note in after])

    def test_work_that_waits_for_a_click_is_one_note_each(self):
        found = given.refilled(given.steady(40, 0, clicks=[{"id": "one", "since": given.at(540)}, {"id": "two", "since": given.at(580)}]), 1200)
        self.assertEqual([(note["about"], note["number"]["amount"]) for note in given.whole(found)["notes"]], [("click", 60), ("click", 20)])


if __name__ == "__main__":
    unittest.main()
