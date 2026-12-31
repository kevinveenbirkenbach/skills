from __future__ import annotations

import json
import math
import os
import random
import re
import stat
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import _forecast_support as given
from forecasting import learn


class TestLearn(unittest.TestCase):
    def setUp(self):
        tasks, readings = given.shaped(7)
        self.found = given.record(9000, given.plain(tasks), readings=readings)

    def test_every_error_knows_only_what_came_before_it(self):
        whole_list = learn.learned(given.facts(self.found), given.FIXED)
        cut = 1000
        early = given.changed(self.found, now=given.at(cut), tasks=[one_task for one_task in self.found["tasks"] if one_task["ended"] <= given.at(cut)], readings=[one_reading for one_reading in self.found["readings"] if one_reading["time"] <= given.at(cut)])
        known = learn.learned(given.facts(early), given.FIXED)
        self.assertGreater(len(known), 50)
        self.assertEqual([entry for entry in known if entry["about"] != "level"], [entry for entry in whole_list if entry["about"] != "level" and entry["time"] <= known[-1]["time"]])

    def test_a_level_waits_until_the_tasks_behind_it_are_known(self):
        now = 1000
        early = given.midway(7, now)
        self.assertTrue(early["planned"])
        known, later = learn.learned(given.facts(early), given.FIXED), learn.learned(given.facts(self.found), given.FIXED)
        self.assertGreater(len([entry for entry in known if entry["about"] == "level"]), 5)
        self.assertEqual(known, [entry for entry in later if given.since_start(entry["time"]) <= now])

    def test_a_miss_far_beyond_a_narrow_range_stays_an_error_the_input_takes(self):
        tasks = [given.task(f"t{number}", 100 + number, minutes=60 + number / 1e7) for number in range(5)] + [given.task("far", 900, minutes=600)]
        found = given.record(1000, tasks)
        found["errors"] = learn.learned(given.facts(found), given.FIXED)
        self.assertEqual([error.score for error in given.facts(found).errors if error.about == "minutes"], [given.FIXED["limits"]["score"]])

    def test_a_forecast_knows_only_the_errors_stored_before_its_task_started(self):
        errors = [{**entry, "time": given.at(700 + place)} for place, entry in enumerate(given.missed("minutes", [3.0] * 9))]
        tasks = [*given.doubling()["tasks"], given.task("before", 900, minutes=210), given.task("behind", 900, minutes=150)]
        found = {entry["case"]: entry["high"] for entry in learn.learned(given.facts(given.record(1000, tasks, errors=errors)), given.FIXED) if entry["about"] == "minutes"}
        for case, factor in (("before", 1), ("behind", 3)):
            self.assertAlmostEqual(found[case], 40 * math.exp(factor * given.STUDENT), places=1)

    def test_a_result_the_range_without_width_names_exactly_held(self):
        tasks = [given.task(f"t{number}", 100 + number) for number in range(5)] + [given.task("same", 300), given.task("other", 400, minutes=61)]
        found = {entry["case"]: (entry["held"], entry["score"]) for entry in learn.learned(given.facts(given.record(500, tasks)), given.FIXED) if entry["about"] == "minutes"}
        self.assertEqual(found, {"same": (True, 0), "other": (False, None)})

    def test_a_result_on_the_edge_of_the_range_held(self):
        tasks = [given.task(f"t{minutes}", 500 + minutes, minutes=minutes) for minutes in range(1, 20)]
        for minutes in (1, 19):
            with self.subTest(minutes=minutes):
                last = learn.learned(given.facts(given.record(1000, [*tasks, given.task("edge", 900, minutes=minutes)])), given.FIXED)[-2]
                self.assertEqual((last["case"], last["score"], last["held"]), ("edge", 1, True))

    def test_a_reading_counts_as_held_within_its_rounding(self):
        for percent, expected in ((51, (True, 0)), (52, (True, 0)), (53, (False, None))):
            with self.subTest(percent=percent):
                found = given.changed(given.steady(50, 0), now=given.at(660))
                found["readings"].append(given.reading(660, percent))
                last = learn.learned(given.facts(found), given.FIXED)[-1]
                self.assertEqual((last["actual"], last["held"], last["score"]), (percent, *expected))

    def test_tokens_that_come_later_get_their_error_then(self):
        found = given.record(1000, [given.task(f"t{number}", 100 + number) for number in range(5)] + [given.task("late", 500, tokens=None)])
        first = learn.learned(given.facts(found), given.FIXED)
        self.assertEqual([(entry["about"], entry["case"]) for entry in first], [("minutes", "late")])
        found["tasks"][5]["tokens"], found["errors"] = given.MILLION, first
        self.assertEqual([(entry["about"], entry["case"]) for entry in learn.learned(given.facts(found), given.FIXED)], [("tokens", "late")])

    def test_the_forecasts_of_the_past_held_about_ninety_of_a_hundred(self):
        found = learn.learned(given.facts(self.found), given.FIXED)
        for about in ("minutes", "tokens", "level"):
            held = [entry["held"] for entry in found if entry["about"] == about]
            self.assertGreater(len(held), 20)
            self.assertGreaterEqual(sum(held), 0.85 * len(held), about)

    def test_the_score_is_the_miss_by_the_width(self):
        tasks = [given.task(f"t{minutes}", 500 + minutes, minutes=minutes) for minutes in given.DOUBLING] + [given.task("next", 1160, minutes=160)]
        found = [entry for entry in learn.learned(given.facts(given.record(2000, tasks)), given.FIXED) if entry["case"] == "next" and entry["about"] == "minutes"]
        self.assertEqual([(entry["actual"], entry["held"], entry["score"]) for entry in found], [(160, True, round(math.log(4) / given.STUDENT, 4))])

    def test_a_reading_waits_for_the_tasks_that_still_run(self):
        steady = given.steady(50, 1)
        steady["readings"].append(given.reading(660, 51))
        steady["now"] = given.at(660)
        self.assertIn(given.at(660)[:16], [entry["case"][:16] for entry in learn.learned(given.facts(steady), given.FIXED)])
        steady["planned"][0]["started"] = given.at(630)
        self.assertNotIn(given.at(660)[:16], [entry["case"][:16] for entry in learn.learned(given.facts(steady), given.FIXED)])


class TestCommand(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_the_same_input_gives_the_same_bytes_in_any_order(self):
        tasks, readings = given.shaped(3)
        found = given.record(9000, given.plain(tasks), readings=readings, planned=given.plan(12), goal=given.GOAL)
        mixed = given.changed(found)
        random.Random(1).shuffle(mixed["tasks"])
        random.Random(2).shuffle(mixed["readings"])
        for question in ("list", "goal"):
            one_run = given.run(self.folder, found, question, "--json", env={**os.environ, "PYTHONHASHSEED": "1"})
            other_run = given.run(self.folder, mixed, question, "--json", env={**os.environ, "PYTHONHASHSEED": "2"})
            self.assertEqual((one_run.returncode, one_run.stderr), (0, ""))
            self.assertEqual(one_run.stdout, other_run.stdout)

    def test_every_number_says_what_it_is_and_how_old(self):
        found = given.steady(80, 7, goal=given.GOAL)
        for args in (("task", "--kind", "join", "--repository", "o/r"), ("list",), ("goal",)):
            shown = given.run(self.folder, found, *args)
            self.assertEqual(shown.returncode, 0, shown.stderr)
            numbers = [part for line in shown.stdout.splitlines()[1:] for part in line.split("; ") if " to " in part and not part.startswith("goal")]
            self.assertTrue(numbers)
            for part in numbers:
                self.assertRegex(part, r"estimated, data \d+ (min|h) old")
            for part in re.split(r"\n|; ", shown.stdout):
                if "estimated" in part and not part.startswith("start of a task"):
                    self.assertRegex(part, r" to |not before the refill")
            self.assertRegex(shown.stdout, r"last reading: 80 %|last reading: 80.0 %")
            self.assertIn("measured, 0 min old", shown.stdout)
        self.assertIn("only 0 of join, so 5 cases of all (own cases), newest done-9 of 2026-12-01T10:00:00Z", given.run(self.folder, found, "task", "--kind", "join", "--repository", "o/r").stdout)

    def test_a_budget_that_lasts_reads_as_one_phrase(self):
        found = given.steady(40, 2)
        found["budget"]["other_use"] = False
        shown = given.run(self.folder, found, "list")
        self.assertIn("budget used up: not before the refill, estimated, data 0 min old; before the refill in 0 of 100 cases", shown.stdout)

    def test_learn_stores_each_error_once_and_keeps_the_mode_of_the_file(self):
        tasks, readings = given.shaped(7)
        path = self.folder / "input.json"
        path.touch()
        path.chmod(0o600)
        first = given.run(self.folder, given.record(9000, given.plain(tasks), readings=readings), "learn", "--json")
        self.assertEqual(first.returncode, 0, first.stderr)
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(json.loads(first.stdout)["stored"], len(stored["errors"]))
        self.assertGreater(len(stored["errors"]), 200)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        again = given.run(self.folder, stored, "learn", "--json")
        self.assertEqual(json.loads(again.stdout)["stored"], 0)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), stored)
        self.assertEqual([entry.name for entry in self.folder.iterdir()], ["input.json"])

    def test_learn_keeps_what_somebody_else_wrote_meanwhile(self):
        path = self.folder / "input.json"
        path.write_text(json.dumps(given.record(1000, [given.task(f"t{number}", 100 * number) for number in range(1, 8)])), encoding="utf-8")

        def slow(*args: object) -> list[dict]:
            path.write_text("{}", encoding="utf-8")
            return learn.learned(*args)

        with unittest.mock.patch("forecast.learned", slow), self.assertRaises(given.checked.Refused):
            given.learn(path)
        self.assertEqual(path.read_text(encoding="utf-8"), "{}")
        self.assertEqual([entry.name for entry in self.folder.iterdir()], ["input.json"])

    def test_learn_puts_a_range_on_record_that_the_next_list_keeps(self):
        out = [{"id": f"v{number}", "ready": given.at(100 * number), "released": given.at(100 * number + 30)} for number in range(5)]
        tasks = [given.task(f"t{number}", 60 * number + 60, minutes=90 if number in (12, 15) else 28 + number % 5) for number in range(17)]
        found = given.record(1100, tasks, releases=out, planned=[{**waiting, "release": "v9"} for waiting in given.plan(8)])
        path = self.folder / "input.json"
        path.write_text(json.dumps(found), encoding="utf-8")
        self.assertGreater(given.learn(path)["minutes"]["factor"], 1.5)
        stored = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual([one_note for one_note in given.whole(stored)["notes"] if one_note["about"] == "release"], [])
        self.assertEqual(given.learn(path)["ranges"], [])

    def test_learn_takes_a_clock_with_fractions_of_a_second(self):
        out = [{"id": f"v{number}", "ready": given.at(100 * number), "released": given.at(100 * number + 30)} for number in range(5)]
        path = self.folder / "input.json"
        found = given.steady(40, 1, releases=out, errors=None, promised=None)
        found["planned"][0].update(release="v9", started=None)
        path.write_text(json.dumps(given.changed(found, now=given.at(600 + 0.7 / 60))), encoding="utf-8")
        self.assertEqual(given.learn(path)["ranges"], ["v9"])

    def test_a_call_that_breaks_the_usage_names_no_value(self):
        secret = "someone@example.org"
        for args in (("list", secret), (secret,), ("task", "--kind", "build", "--repository", "o/r", secret)):
            with self.subTest(args=args[0]):
                refused = given.run(self.folder, given.steady(80, 1), *args)
                self.assertEqual((refused.returncode, refused.stdout), (2, ""))
                self.assertIn("does not fit this usage", refused.stderr)
                self.assertNotIn(secret, refused.stderr)

    def test_who_reads_while_learn_writes_sees_the_whole_old_file(self):
        path = self.folder / "input.json"
        before = json.dumps(given.record(1000, [given.task(f"t{number}", 100 * number) for number in range(1, 8)]))
        path.write_text(before, encoding="utf-8")
        with path.open(encoding="utf-8") as reader:
            self.assertGreater(given.learn(path)["stored"], 0)
            self.assertEqual(reader.read(), before)

    def test_a_folder_nobody_may_write_to_is_refused_in_words(self):
        path = self.folder / "input.json"
        path.write_text(json.dumps(given.record(1000, [given.task(f"t{number}", 100 * number) for number in range(1, 8)])), encoding="utf-8")
        with unittest.mock.patch("forecast.tempfile.mkstemp", side_effect=PermissionError(13, "Permission denied")), self.assertRaisesRegex(given.checked.Refused, "Permission denied"):
            given.learn(path)

    def test_learn_puts_the_range_of_a_release_on_record_until_it_leaves_it(self):
        out = [{"id": f"v{number}", "ready": given.at(100 * number), "released": given.at(100 * number + 30)} for number in range(5)]
        found = given.steady(40, 1, releases=out)
        found["planned"][0].update(release="v9", started=given.at(600))
        first = json.loads(given.run(self.folder, found, "learn", "--json").stdout)
        self.assertEqual(first["ranges"], ["v9"])
        stored = json.loads((self.folder / "input.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["promised"], [{"id": "v9", "low": "2026-12-01T11:30:00Z", "high": "2026-12-01T11:30:00Z", "given": "2026-12-01T10:00:00Z"}])
        self.assertEqual(json.loads(given.run(self.folder, {**stored, "now": given.at(610)}, "learn", "--json").stdout)["ranges"], [])
        moved = {**stored, "planned": [*stored["planned"], {**given.plan(2)[1], "release": "v9"}], "places": 1}
        self.assertEqual([note["cause"] for note in given.whole(moved)["notes"] if note["about"] == "release"], ["release v9 leaves its range 2026-12-01T11:30:00Z to 2026-12-01T11:30:00Z"])
        self.assertEqual(json.loads(given.run(self.folder, moved, "learn", "--json").stdout)["ranges"], ["v9"])
        self.assertNotIn("release", [note["about"] for note in given.whole(json.loads((self.folder / "input.json").read_text(encoding="utf-8")))["notes"]])

    def test_an_input_that_breaks_a_rule_is_refused_by_its_place(self):
        good = given.steady(80, 1)
        secret, quarters = "someone@example.org", given.START_NUMBERS["kinds"]["build"]

        def started(kinds: dict) -> dict:
            return given.changed(good, budget={**good["budget"], "start": {**given.START_NUMBERS, "kinds": kinds}})

        broken = {
            "tasks[0].repository": given.changed(good, tasks=[given.task("t", 60, repository=secret)]),
            "budget.label": given.changed(good, budget={**good["budget"], "label": secret}),
            "budget holds a field": given.changed(good, budget={**good["budget"], "account": secret}),
            "tasks[0].minutes": given.changed(good, tasks=[given.task("t", 60, minutes=0)]),
            "tasks[0].tokens is no number from 0 to 1e+12": given.changed(good, tasks=[given.task("t", 60, tokens=1e200)]),
            "planned holds more than 500 tasks": given.changed(good, planned=given.plan(501)),
            "tasks[0].ended lies after now": given.changed(good, tasks=[given.task("t", 9000)]),
            "now names no offset": given.changed(good, now="2026-12-01T10:00:00"),
            "tasks and planned holds one entry twice": given.changed(good, tasks=[given.task("t", 60), given.task("t", 90)]),
            "readings[0].percent": given.changed(good, readings=[given.reading(0, 101)]),
            "readings[0].refill does not lie within": given.changed(good, readings=[{**given.reading(0, 1), "refill": given.at(given.WEEK + 2)}]),
            "a number JSON does not know": given.changed(good, places=math.nan),
            "budget.start is no object": given.changed(good, budget={**good["budget"], "start": secret}),
            "a kind of budget.start.kinds does not fit": started({secret: quarters}),
            "budget.start.kinds names no kind": started({}),
            "budget.start.kinds.build.cases is no whole number": started({"build": {**quarters, "cases": 2.5}}),
            "budget.start.kinds.build.middle does not lie between its quarters": started({"build": {**quarters, "middle": 9}}),
            "tasks[0].model does not fit": given.changed(good, tasks=[given.task("t", 60, model=secret)]),
            "readings holds one entry twice": given.changed(good, readings=[given.reading(0, 1), given.reading(0.004, 1)]),
            "tasks[0].kind does not fit": given.changed(good, tasks=[given.task("t", 60, kind="a" * 101)]),
            "tasks[0].kind starts with all": given.changed(good, tasks=[given.task("t", 60, kind="all.build")]),
            "places is no number from 1 to 1000": given.changed(good, places=10**400),
            "errors[0].actual": given.changed(good, errors=[{**given.missed("level", [1.0])[0], "actual": secret}]),
            "errors[0].middle": given.changed(good, errors=[{**given.missed("level", [1.0])[0], "middle": {"of": secret}}]),
            "errors[0].score": given.changed(good, errors=given.missed("level", [1e7])),
            "releases[0].released does not lie after its ready": given.changed(good, releases=[{"id": "v1", "ready": given.at(60), "released": given.at(60)}]),
            "promised[0].low lies after its high": given.changed(good, promised=[{"id": "v1", "low": given.at(60), "high": given.at(50), "given": given.at(0)}]),
            "clicks[0].id": given.changed(good, clicks=[{"id": secret, "since": given.at(0)}]),
            "clicks holds one entry twice": given.changed(good, clicks=[{"id": "c", "since": given.at(0)}] * 2),
            "planned[0].click": given.changed(good, planned=[{**given.plan(1)[0], "click": secret}]),
            "the input lacks places": {key: value for key, value in good.items() if key != "places"},
        }
        for words, found in broken.items():
            with self.subTest(words):
                refused = given.run(self.folder, found, "list")
                self.assertEqual((refused.returncode, refused.stdout), (2, ""))
                self.assertIn(words, refused.stderr)
                self.assertNotIn(secret, refused.stderr)

    def test_goal_without_a_goal_is_refused(self):
        refused = given.run(self.folder, given.steady(80, 1), "goal")
        self.assertEqual((refused.returncode, refused.stderr.strip()), (2, "forecast: the input lacks goal; forecast.md says what the input needs"))


if __name__ == "__main__":
    unittest.main()
