from __future__ import annotations

import math
import statistics
import unittest

import _forecast_support as given
from forecasting import budget, draws


class TestOneTask(unittest.TestCase):
    def test_nineteen_cases_reach_from_the_first_to_the_last(self):
        found = given.build(given.record(1000, [given.task(f"t{minutes}", 500 + minutes, minutes=minutes) for minutes in range(1, 20)]))
        self.assertEqual(given.sides(found["minutes"]), (10, 1, 19))
        names = [f"t{minutes}" for minutes in range(1, 20)]
        self.assertEqual(found["minutes"]["basis"], {"asked": "build", "step": "build in o/r", "source": "own cases", "cases": 19, "newest": "2026-12-01T08:39:00Z", "tasks": names, "too_few": []})

    def test_five_cases_reach_as_far_as_students_t(self):
        found = given.build(given.doubling())["minutes"]
        self.assertEqual(given.sides(found), (40, round(40 / math.exp(given.STUDENT), 1), round(40 * math.exp(given.STUDENT), 1)))

    def test_a_task_costs_what_the_readings_leave_after_the_other_use(self):
        found = given.build(given.steady(50, 0))
        self.assertEqual(given.sides(found["percent"]), (2, 2, 2))
        self.assertEqual(given.sides(found["tokens"]), (given.MILLION,) * 3)

    def test_without_other_use_the_tasks_carry_every_rise(self):
        found = given.steady(50, 0)
        found["budget"]["other_use"] = False
        self.assertEqual(given.sides(given.build(found)["percent"]), (3, 3, 3))

    def test_a_kind_with_four_cases_takes_all_kinds_and_says_so(self):
        tasks = [given.task(f"b{n}", 100 + n, minutes=30) for n in range(9)] + [given.task(f"j{n}", 200 + n, minutes=90, kind="join") for n in range(4)]
        found = given.one(given.record(1000, tasks), "join", "o/r")["minutes"]
        self.assertEqual((found["middle"], found["basis"]["step"], found["basis"]["cases"], found["basis"]["too_few"]), (30, "all", 13, [{"step": "join", "cases": 4}]))

    def test_a_narrow_kind_takes_the_wider_one_before_all(self):
        tasks = [given.task(f"b{n}", 100 + n, minutes=30, kind="build.role") for n in range(3)] + [given.task(f"c{n}", 200 + n, minutes=30, kind="build.hub") for n in range(3)] + [given.task(f"j{n}", 300 + n, minutes=90, kind="join") for n in range(9)]
        found = given.one(given.record(1000, tasks), "build.role", "o/r")["minutes"]
        self.assertEqual((found["middle"], found["basis"]["step"], found["basis"]["cases"]), (30, "build", 6))

    def test_a_new_task_that_moves_the_number_shows_in_its_basis(self):
        tasks = [given.task(f"b{n}", 100 + n, minutes=30) for n in range(5)]
        before, after = given.build(given.record(1000, tasks))["minutes"], given.build(given.record(1000, [*tasks, given.task("late", 900, minutes=300)]))["minutes"]
        self.assertGreater(after["high"], before["high"])
        self.assertEqual((before["basis"]["tasks"][-1], after["basis"]["tasks"][-1], after["basis"]["newest"]), ("b4", "late", "2026-12-01T15:00:00Z"))

    def test_five_cases_of_the_repository_go_before_the_kind(self):
        tasks = [given.task(f"b{n}", 100 + n, minutes=30) for n in range(9)] + [given.task(f"s{n}", 200 + n, minutes=10, repository="o/s") for n in range(5)]
        self.assertEqual(given.one(given.record(1000, tasks), "build", "o/s")["minutes"]["middle"], 10)
        self.assertEqual(given.one(given.record(1000, tasks[:-1]), "build", "o/s")["minutes"]["basis"]["step"], "build")

    def test_four_cases_in_all_are_not_enough(self):
        found = given.build(given.record(1000, [given.task(f"t{n}", 100 + n) for n in range(4)]))
        self.assertEqual(found["minutes"], {"value": "not enough data", "of": "finished tasks", "cases": 4, "needed": 5})
        self.assertEqual(found["percent"]["value"], "not enough data")

    def test_tokens_without_enough_readings_name_the_readings(self):
        found = given.build(given.doubling(readings=[given.reading(0, 1), given.reading(60, 2)]))["percent"]
        self.assertEqual(found, {"value": "not enough data", "of": "stretches between readings", "cases": 1, "needed": 5})

    def test_start_numbers_keep_their_middle_and_quarters_and_carry_their_name_and_age(self):
        found = given.record(40000, [])
        found["budget"]["start"] = given.START_NUMBERS
        answer = given.build(found)["percent"]
        self.assertAlmostEqual(answer["middle"], 2, places=2)
        self.assertEqual((answer["basis"]["source"], answer["basis"]["cases"], answer["as_of"]), ("made-up", 30, "2026-12-20T00:00:00Z"))
        wide = given.one(found, "read", "o/r")["percent"]
        self.assertEqual((wide["basis"]["step"], wide["basis"]["cases"], wide["basis"]["too_few"]), ("all", 33, [{"step": "read", "cases": 3}]))

    def test_five_own_cases_replace_the_start_numbers(self):
        found = given.steady(50, 0)
        found["budget"]["start"] = given.START_NUMBERS
        self.assertEqual(given.build(found)["percent"]["basis"]["source"], "own cases")

    def test_five_tasks_of_the_new_model_replace_the_old_ones_of_their_kind(self):
        old = [given.task(f"old-{n}", 100 + n, minutes=60, model="one") for n in range(6)]
        new = [given.task(f"new-{n}", 200 + n, minutes=20, tokens=given.MILLION / 2, model="two") for n in range(5)]
        for count, cases, minutes in ((4, 10, 60), (5, 5, 20)):
            with self.subTest(new=count):
                found = given.build(given.record(1000, old + new[:count], model="two"))
                self.assertEqual((found["minutes"]["middle"], found["minutes"]["basis"]["cases"], found["tokens"]["basis"]["cases"]), (minutes, cases, cases))
        uncounted = [{**one, "tokens": None} for one in new]
        self.assertEqual(given.build(given.record(1000, old + uncounted, model="two"))["tokens"]["basis"]["cases"], 6)
        self.assertEqual(given.build(given.record(1000, old + new))["minutes"]["basis"]["cases"], 11)
        other = given.record(1000, old + [{**one, "kind": "join"} for one in new], model="two")
        self.assertEqual(given.build(other)["minutes"]["middle"], 60)

    def test_nine_errors_widen_the_range_by_the_largest(self):
        wide = given.build(given.doubling(errors=given.missed("minutes", [0.5] * 8 + [2.0])))["minutes"]
        self.assertEqual(given.sides(wide), (40, round(40 / math.exp(2 * given.STUDENT), 1), round(40 * math.exp(2 * given.STUDENT), 1)))
        for few in (given.missed("minutes", [2.0] * 8), given.missed("tokens", [2.0] * 9), given.missed("minutes", [0.1] * 9)):
            self.assertEqual(given.build(given.doubling(errors=few))["minutes"], given.build(given.doubling())["minutes"])

    def test_the_worst_error_still_gives_an_answer(self):
        found = given.doubling(errors=given.missed("minutes", [given.FIXED["limits"]["score"]] * 9), planned=given.plan(3))
        self.assertEqual(given.build(found)["minutes"]["middle"], 40)
        self.assertEqual((given.whole(found)["end"]["high"], given.fitting({**found, "goal": given.GOAL})["fit"]["value"]), ("9999-12-31T23:59:00Z", "not enough data"))

    def test_errors_older_than_the_last_hundred_no_longer_count(self):
        found = given.doubling(errors=given.missed("minutes", [50.0] * 60 + [0.5] * 100))
        self.assertEqual(given.build(found)["minutes"], given.build(given.doubling())["minutes"])
        found["errors"] = given.missed("minutes", [50.0] * 60 + [0.5] * 99)
        self.assertEqual(given.build(found)["minutes"], given.build(given.doubling())["minutes"])

    def test_start_numbers_count_from_their_date_on(self):
        found = given.record(10000, [])
        found["budget"]["start"] = given.START_NUMBERS
        self.assertEqual(given.build(found)["percent"], {"value": "not enough data", "of": "finished tasks", "cases": 0, "needed": 5})

    def test_few_stretches_with_a_task_name_those_stretches(self):
        found = given.steady(50, 0)
        found["tasks"] = found["tasks"][:3] + [given.task(f"early-{n}", 0) for n in range(4)]
        self.assertEqual(given.build(found)["percent"], {"value": "not enough data", "of": "stretches that hold a task", "cases": 3, "needed": 5})

    def test_a_budget_that_rises_only_between_the_tasks_names_no_cost(self):
        found = given.steady(50, 0)
        found["readings"] = [given.reading(60 * hour, (hour + 1) // 2) for hour in range(11)]
        self.assertEqual(given.build(found)["percent"], {"value": "not enough data", "of": "stretches that rise with their tasks", "cases": 0, "needed": 5})

    def test_nineteen_errors_leave_only_the_largest_out(self):
        wide = given.build(given.doubling(errors=given.missed("minutes", [1.5, 9.0, *[0.5] * 17])))["minutes"]
        self.assertEqual(wide["high"], round(40 * math.exp(1.5 * given.STUDENT), 1))


class TestList(unittest.TestCase):
    def test_six_tasks_on_two_places_end_after_three_hours(self):
        found = given.whole(given.steady(40, 6))
        self.assertEqual(set(given.sides(found["end"])), {"2026-12-01T13:00:00Z"})
        self.assertEqual(given.sides(found["use"]), (12, 12, 12))
        self.assertEqual(given.sides(found["budget_at_end"]), (55, 55, 55))
        self.assertEqual((given.sides(found["next_hours"]["done"]), given.sides(found["next_hours"]["budget"])), ((6, 6, 6), (76, 76, 76)))

    def test_a_measured_level_and_its_estimate_stand_apart(self):
        found = given.whole(given.steady(40, 0))
        self.assertEqual((found["reading"]["value"], found["reading"]["amount"], found["reading"]["age_minutes"]), ("measured", 40, 0))
        later = given.changed(given.steady(40, 0), now=given.at(660))
        found = given.whole(later)
        self.assertEqual((found["reading"]["amount"], found["reading"]["age_minutes"]), (40, 60))
        self.assertEqual((found["budget_now"]["value"], given.sides(found["budget_now"]), found["budget_now"]["age_minutes"]), ("estimated", (41, 41, 41), 60))

    def test_a_task_that_ended_after_the_last_reading_counts(self):
        later = given.steady(40, 0)
        later = given.changed(later, now=given.at(660), tasks=[*later["tasks"], given.task("late", 660)])
        self.assertEqual(given.whole(later)["budget_now"]["middle"], 43)

    def test_the_budget_is_used_up_after_six_percent_at_five_an_hour(self):
        found = given.whole(given.steady(94, 8))["used_up"]
        self.assertEqual((found["cases_of_100"], found["middle"]), (100, "2026-12-01T11:12:00Z"))

    def test_a_budget_that_lasts_names_no_time(self):
        found = given.steady(40, 2)
        found["budget"]["other_use"] = False
        found = given.whole(found)["used_up"]
        self.assertEqual((found["cases_of_100"], given.sides(found)), (0, (None, None, None)))

    def test_behind_the_refill_the_count_starts_at_zero(self):
        found = given.whole(given.refilled(given.steady(40, 2), 630))
        self.assertEqual(given.sides(found["budget_at_end"]), (2.5, 2.5, 2.5))
        self.assertEqual(found["used_up"]["refill"], "2026-12-01T10:30:00Z")

    def test_a_running_task_keeps_its_place_and_its_minutes(self):
        found = given.steady(40, 2, places=1)
        found["planned"][0]["started"] = given.at(560)
        self.assertEqual(given.whole(found)["end"]["middle"], "2026-12-01T11:20:00Z")

    def test_a_task_that_runs_longer_than_forty_minutes_ends_above_the_middle_of_all(self):
        found = given.doubling(planned=given.plan(1))
        fresh = given.whole(found)["end"]["middle"]
        found["planned"][0]["started"] = given.at(900)
        self.assertEqual(fresh, "2026-12-01T17:20:00Z")
        width = given.STUDENT / given.NORMAL.inv_cdf(0.95)
        below = given.NORMAL.cdf(math.log(100 / 40) / width)
        for side, share in (("low", 0.05), ("middle", 0.5), ("high", 0.95)):
            length = 40 * math.exp(width * given.NORMAL.inv_cdf(below + share * (1 - below)))
            self.assertAlmostEqual(given.since_start(given.whole(found)["end"][side]), 900 + length, delta=max(1, 0.02 * length))

    def test_one_planned_task_has_the_range_of_one_task(self):
        end, single = given.whole(given.doubling(planned=given.plan(1)))["end"], given.build(given.doubling())["minutes"]
        for side in ("middle", "low", "high"):
            self.assertAlmostEqual(given.since_start(end[side]) - 1000, single[side], delta=max(0.5, 0.01 * single[side]))

    def test_without_readings_the_end_stays_and_the_budget_has_no_number(self):
        found = given.whole(given.doubling(planned=given.plan(2)))
        self.assertEqual(found["end"]["value"], "estimated")
        for name in ("budget_now", "budget_at_end", "used_up"):
            self.assertEqual(found[name], {"value": "not enough data", "of": "readings", "cases": 0, "needed": 1})

    def test_errors_of_the_readings_widen_the_level(self):
        found = given.uneven(40, 6)
        narrow, wide = given.whole(found)["budget_at_end"], given.whole(given.changed(found, errors=given.missed("level", [2.0] * 9)))["budget_at_end"]
        self.assertAlmostEqual(wide["high"] - wide["middle"], 2 * (narrow["high"] - narrow["middle"]), delta=0.02)


    def test_the_errors_never_push_the_level_below_the_reading(self):
        found = given.whole(given.changed(given.uneven(40, 1), errors=given.missed("level", [1000.0] * 9)))
        self.assertEqual((found["budget_at_end"]["low"], found["budget_at_end"]["high"]), (40, 100))

    def test_errors_of_the_readings_widen_the_time_the_budget_is_used_up(self):
        found = given.uneven(80, 8)
        narrow, wide = given.whole(found)["used_up"], given.whole(given.changed(found, errors=given.missed("level", [2.0] * 9)))["used_up"]
        self.assertLess(wide["low"], narrow["low"])
        self.assertLess(narrow["low"], narrow["middle"])
        self.assertLess(narrow["middle"], narrow["high"])
        self.assertLess(narrow["high"], wide["high"])

    def test_a_running_task_counts_in_the_level_now_and_a_waiting_one_does_not(self):
        found = given.changed(given.steady(80, 2), now=given.at(655))
        found["planned"][1]["started"] = given.at(600)
        self.assertEqual(given.sides(given.whole(found)["budget_now"]), (82.75, 82.75, 82.75))

    def test_a_waiting_task_without_cases_leaves_the_level_now(self):
        found = given.whole(given.record(660, [], readings=[given.reading(60 * hour, hour) for hour in range(11)], planned=given.plan(1)))
        self.assertEqual((given.sides(found["budget_now"]), found["end"]["of"], found["budget_at_end"]["of"]), ((11, 11, 11), "finished tasks", "finished tasks"))

    def test_other_use_in_bursts_gives_a_range_from_none_to_a_burst(self):
        found = given.whole(given.record(660, [], readings=[given.reading(60 * hour, 10 if hour else 0) for hour in range(11)]))["budget_now"]
        self.assertEqual((found["middle"], found["low"]), (10, 10))
        self.assertGreater(found["high"], 14)

    def test_a_draw_that_charges_the_tasks_more_charges_the_other_use_less(self):
        drawn = draws.Draws(given.facts(given.uneven(40, 1)), given.FIXED)
        self.assertLess(statistics.correlation(drawn.token_scale, [course.scale for course in drawn.others]), -0.3)

    def test_a_refill_between_two_readings_tells_nothing_about_the_use(self):
        plain = given.steady(40, 0)
        self.assertEqual(given.whole(plain)["course"]["stretches"], 10)
        for place, refill in ((4, 60 * 5 - 30), (4, 60 * 5)):
            found = given.changed(plain)
            for one_reading in found["readings"][: place + 1]:
                one_reading["refill"] = given.at(refill)
            self.assertEqual(given.whole(found)["course"]["stretches"], 9)

    def test_at_the_minute_of_the_refill_the_new_week_has_begun(self):
        found = given.whole(given.refilled(given.record(600, [], readings=[given.reading(60 * hour, hour) for hour in range(10)]), 600))
        self.assertEqual((given.sides(found["budget_now"]), found["used_up"]["refill"]), ((0, 0, 0), "2026-12-08T10:00:00Z"))

    def test_a_waiting_task_starts_once_fewer_work_than_there_are_places(self):
        found = given.steady(40, 3, places=1)
        found["planned"][0]["started"], found["planned"][1]["started"] = given.at(560), given.at(580)
        self.assertEqual(given.whole(found)["end"]["middle"], "2026-12-01T11:40:00Z")

    def test_an_empty_plan_has_no_end_and_no_cost(self):
        found = given.whole(given.steady(40, 0))
        for name in ("end", "use", "budget_at_end"):
            self.assertEqual(found[name], {"value": "not enough data", "of": "planned tasks", "cases": 0, "needed": 1})
        self.assertEqual(found["used_up"]["value"], "estimated")

    def test_until_the_refill_all_other_use_counts(self):
        found = given.whole(given.refilled(given.steady(40, 2), 1200))["until_refill"]
        self.assertEqual((found["until"], given.sides(found["done"]), given.sides(found["budget"])), ("2026-12-01T20:00:00Z", (2, 2, 2), (54, 54, 54)))


class TestStart(unittest.TestCase):
    def setUp(self):
        tasks = [given.task(f"done-{hour}", 60 * hour + 60, tokens=700_000) for hour in range(10)]
        readings = [given.reading(60 * hour + minutes, round(0.7 * hour + used, 1)) for hour in range(10) for minutes, used in ((0, 0), (25, 0.4))]
        self.found = given.record(625, tasks, readings=[*readings, given.reading(600, 7)], planned=[{**waiting, "started": given.at(600)} for waiting in given.plan(10)], places=10)
        self.found["budget"]["other_use"] = False

    def test_ten_new_tasks_use_four_of_their_seven_percent_in_25_minutes(self):
        found = given.whole(self.found)
        self.assertEqual((given.sides(found["budget_now"]), given.sides(found["budget_at_end"])), ((11, 11, 11), (14, 14, 14)))
        self.assertEqual(budget.rates(given.facts(self.found), given.FIXED).fit.free, 20 - 2)
        self.assertEqual(found["course"]["start_share"]["value"], "estimated")
        self.assertAlmostEqual(found["course"]["start_share"]["amount"], (4 / 7 - 25 / 60) / (1 - 25 / 60), places=2)

    def test_the_same_tasks_with_an_even_use_have_no_start(self):
        for one_reading in self.found["readings"]:
            one_reading["percent"] = 0.7 * given.since_start(one_reading["time"]) / 60
        found = given.whole(self.found)
        self.assertEqual(found["course"]["start_share"]["amount"], 0)
        self.assertEqual(found["budget_now"]["middle"], round(7 + 7 * 25 / 60, 2))


    def test_readings_that_only_scatter_show_no_start(self):
        for seed in range(5):
            with self.subTest(seed=seed):
                self.assertEqual(budget.rates(given.facts(given.halves(seed)[0]), given.FIXED).shape.share, 0)


class TestGoal(unittest.TestCase):
    def test_six_of_seven_tasks_fit_beside_the_other_use(self):
        found = given.fitting(given.steady(80, 7, goal=given.GOAL))
        self.assertEqual((given.sides(found["fit"]), found["fit"]["at_low"], found["fit"]["at_high"]), ((6, 6, 6), 5, 7))
        self.assertEqual((given.sides(found["budget_then"]), found["budget_then"]["inside_of_100"], found["budget_then"]["above_of_100"]), ((95, 95, 95), 100, 0))
        self.assertEqual(given.sides(found["fit_without_other"]), (7, 7, 7))

    def test_as_many_start_as_leave_five_of_100_cases_above_the_goal(self):
        self.assertEqual(given.fitting(given.steady(80, 7, goal=given.GOAL))["fit"]["starts"], 6)
        found = given.fitting(given.uneven(60, 20, goal=given.GOAL))
        self.assertLess(found["fit"]["starts"], found["fit"]["middle"])
        self.assertLessEqual(found["budget_then"]["above_of_100"], 5)
        one_more = given.answers.Course(given.answers.Plan(given.facts(given.uneven(60, 20, goal=given.GOAL)), given.FIXED), True).levels[found["fit"]["starts"] + 1]
        self.assertGreater(sum(level > given.GOAL["high"] for level in one_more) / len(one_more), 0.05)

    def test_the_other_use_stops_after_two_hours_so_that_seven_fit(self):
        self.assertEqual(set(given.sides(given.fitting(given.steady(80, 7, goal=given.GOAL))["other_stops"])), {"2026-12-01T12:00:00Z"})

    def test_tasks_that_need_all_of_the_room_stop_the_other_use_now(self):
        found = given.fitting(given.steady(80, 8, goal=given.GOAL))
        self.assertEqual((set(given.sides(found["other_stops"])), found["fit_without_other"]["middle"]), ({"2026-12-01T10:00:00Z"}, 8))

    def test_tasks_that_do_not_fit_even_alone_give_no_time_to_stop(self):
        behind = given.refilled(given.steady(80, 5, goal=given.GOAL), 630)
        for found in (given.steady(80, 9, goal=given.GOAL), behind):
            self.assertEqual(given.fitting(found)["other_stops"], {"value": "not all fit"})

    def test_courses_whose_last_task_starts_behind_the_refill_count_as_not_fitting(self):
        found = given.refilled(given.steady(40, 3, goal=given.GOAL), 665)
        found["tasks"][0]["minutes"], found["tasks"][1]["minutes"] = 50, 70
        found = given.fitting(found)["other_stops"]
        self.assertEqual((found["middle"], found["low"]), (None, "2026-12-01T10:00:00Z"))

    def test_other_use_that_fits_until_the_refill_need_not_stop(self):
        found = given.refilled(given.steady(40, 2, goal=given.GOAL), 1200)
        self.assertEqual(given.sides(given.fitting(found)["other_stops"]), (None, None, None))

    def test_a_budget_above_the_goal_takes_no_task(self):
        for percent, inside, above in ((97, 100, 0), (99, 0, 100)):
            with self.subTest(percent=percent):
                found = given.fitting(given.steady(percent, 3, goal=given.GOAL))
                self.assertEqual((given.sides(found["fit"]), found["budget_then"]["inside_of_100"], found["budget_then"]["above_of_100"]), ((0, 0, 0), inside, above))

    def test_without_other_use_nothing_has_to_stop(self):
        found = given.steady(80, 3, goal=given.GOAL)
        found["budget"]["other_use"] = False
        self.assertEqual(given.fitting(found)["other_stops"], {"value": "no other use measured"})


    def test_a_task_that_starts_behind_the_refill_does_not_fit(self):
        found = given.fitting(given.refilled(given.steady(80, 5, goal=given.GOAL), 630))
        self.assertEqual((given.sides(found["fit"]), given.sides(found["fit_without_other"])), ((2, 2, 2), (2, 2, 2)))

    def test_the_low_count_holds_in_nearly_all_cases_and_errors_widen_it(self):
        found = given.uneven(60, 20, goal=given.GOAL)
        narrow, wide = given.fitting(found)["fit"], given.fitting(given.changed(found, errors=given.missed("level", [3.0] * 9)))["fit"]
        self.assertLess(narrow["low"], narrow["middle"])
        self.assertLess(narrow["middle"], narrow["high"])
        self.assertLess(wide["low"], narrow["low"])
        self.assertGreater(wide["high"], narrow["high"])

    def test_a_running_task_counts_in_any_case_wherever_it_is_listed(self):
        for place in (0, 1):
            with self.subTest(place=place):
                found = given.refilled(given.steady(80, 2, goal=given.GOAL, places=1), 610)
                found["planned"][place]["started"] = given.at(600)
                found = given.fitting(found)
                self.assertEqual((given.sides(found["fit"]), found["budget_then"]["middle"]), ((0, 0, 0), 80.5))

    def test_running_tasks_that_pass_the_goal_show_in_the_level_behind_them(self):
        found = given.steady(95, 1, goal=given.GOAL)
        found["planned"][0]["started"] = given.at(600)
        found = given.fitting(found)
        self.assertEqual((found["fit"]["middle"], found["budget_then"]["middle"], found["budget_then"]["above_of_100"]), (0, 98, 0))
        self.assertEqual(found["other_stops"], {"value": "not all fit"})

    def test_an_empty_plan_says_that_no_task_is_planned(self):
        self.assertEqual(given.fitting(given.steady(40, 0, goal=given.GOAL))["fit"], {"value": "not enough data", "of": "planned tasks", "cases": 0, "needed": 1})


class TestPast(unittest.TestCase):
    def setUp(self):
        self.found, self.second, self.ended, self.then = given.halves(494)

    def test_the_first_half_foretells_the_second(self):
        held = []
        for one_task in self.second:
            answer = given.one(self.found, one_task["kind"], one_task["repository"])
            held.append(answer["minutes"]["low"] <= one_task["minutes"] <= answer["minutes"]["high"])
            held.append(answer["percent"]["low"] <= one_task["tokens"] / 2 / given.MILLION <= answer["percent"]["high"])
        self.assertGreater(len(held), 90)
        self.assertGreaterEqual(sum(held), 0.8 * len(held))
        self.assertLess(sum(held), len(held))

    def test_the_first_half_foretells_the_end_and_the_budget(self):
        answer = given.whole(self.found)
        ended = given.checked.stamp(given.checked.minutes_of(self.ended, "ended"))
        self.assertTrue(answer["end"]["low"] <= ended <= answer["end"]["high"], (ended, answer["end"]))
        self.assertTrue(answer["budget_at_end"]["low"] - 1 <= self.then <= answer["budget_at_end"]["high"] + 1, (self.then, answer["budget_at_end"]))


if __name__ == "__main__":
    unittest.main()
