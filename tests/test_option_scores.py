from __future__ import annotations

import argparse
import datetime
import importlib.util
import json
import unittest

from hub_support import HUB
from kvb_orchestrator import optionscores
from kvb_orchestrator.errors import ToolError

SCORE = HUB.parent / "skills" / "kvb-check-score" / "scripts" / "score.py"
spec = importlib.util.spec_from_file_location("score_for_rings", SCORE)
score = importlib.util.module_from_spec(spec)
spec.loader.exec_module(score)
FULL = {"fix": 92, "break": 4, "tokens": 80, "speed": 90, "security": 100, "coverage": 70, "legal": 100}
START = "2025-10-09T08:00:00+00:00"
STARTED = int(datetime.datetime.fromisoformat(START).timestamp())
CLONE = "/repo/.state/clone"
BRANCH = "feature/clone"


def entries(values: dict) -> dict:
    return {metric: {"value": value, "reason": f"{metric} because"} for metric, value in values.items()}


class TestScores(unittest.TestCase):
    def test_valid_scores_pass_and_each_bad_one_is_refused(self):
        self.assertEqual(optionscores.checked_scores({"A": entries({"fix": 90})}, ["A", "B"]), {"A": {"fix": {"value": 90.0, "reason": "fix because"}}})
        for raw in ({"C": entries({"fix": 1})}, {"A": entries({"beauty": 50})}, {"A": entries({"fix": 101})}, {"A": entries({"break": -1})},
                    {"A": entries({"tokens": 0})}, {"A": {"fix": {"value": 50}}}, {"A": {"fix": {"value": True, "reason": ""}}}, {"A": {}}, []):
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                optionscores.checked_scores(raw, ["A", "B"])

    def test_overall_is_score_py_over_the_formula_metrics_and_none_while_one_is_missing(self):
        given = optionscores.checked_scores({"A": entries(FULL)}, ["A"])["A"]
        expected = score.score(argparse.Namespace(fix=92.0, risk=4.0, efficiency=80.0, speed=90.0, security=(100.0, "")))
        self.assertEqual(optionscores.overall(score, given), expected)
        self.assertEqual(optionscores.overall(score, {**given, "coverage": {"value": 0.0, "reason": ""}}), expected)
        self.assertIsNone(optionscores.overall(score, {metric: entry for metric, entry in given.items() if metric != "security"}))
        self.assertIsNone(optionscores.overall(None, given))

    def test_gaps_name_each_missing_metric_and_none_when_complete(self):
        options = [{"label": "A", "scores": entries(FULL)}, {"label": "B", "scores": entries({"fix": 50})}]
        self.assertEqual(optionscores.gaps(options), {"B": [metric for metric in optionscores.METRICS if metric != "fix"]})
        self.assertEqual(optionscores.gaps(options[:1]), {})

    def test_the_model_reply_fills_only_asked_valid_gaps(self):
        answer = {"B": {"fix": {"value": 70, "reason": "ok"}, "break": {"value": 500, "reason": "bad"}, "legal": {"value": 100, "reason": "asked not"}}, "Z": {"fix": {"value": 1, "reason": "x"}}}
        envelope = json.dumps({"result": f"Here: {json.dumps(answer)}", "usage": {}})
        self.assertEqual(optionscores.fill_reply(envelope, {"B": ["fix", "break"]}), {"B": {"fix": {"value": 70.0, "reason": "ok"}}})
        self.assertEqual(optionscores.fill_reply("no json", {"B": ["fix"]}), {})

    def test_journal_scores_take_velocity_as_speed_and_leave_out_what_no_option_metric_takes(self):
        row = {"time": 1, "path": "/repo", "sha": "abc123", "values": {"fix": 91, "break": 3, "tokens": 120, "velocity": 80, "security": None, "score": 70}}
        found = optionscores.journal_scores(row)
        self.assertEqual({metric: entry["value"] for metric, entry in found.items()}, {"fix": 91.0, "break": 3.0, "speed": 80.0})
        self.assertEqual(optionscores.journal_scores(None), {})


class TestJournalMatch(unittest.TestCase):
    def task(self, workdir: str) -> dict:
        return {"worker": "Skills session", "roles": {"Skills session": "RA"}, "status": "running", "workdir": workdir, "branch": BRANCH, "start": START}

    def row(self, after: int, **changed: object) -> dict:
        return {"time": STARTED + after, "path": CLONE, "branch": BRANCH, "author": "Skills", "values": {"fix": 50}, **changed}

    def test_only_the_askers_own_row_at_the_tasks_workdir_and_branch_after_its_start_fills(self):
        tasks = {"work/clone": self.task(CLONE)}
        own, newest_own = self.row(50), self.row(60)
        backfilled = {key: value for key, value in self.row(650).items() if key != "author"}
        strangers = [
            self.row(500, author="Stage"), self.row(600, author=None), backfilled, self.row(700, path="/repo"), self.row(800, path="/"),
            self.row(900, path=f"{CLONE}-old"), self.row(1000, branch="main"), self.row(0), self.row(-10),
        ]
        self.assertEqual(optionscores.journal_row([*strangers, own, newest_own], tasks, "Skills"), newest_own)
        self.assertIsNone(optionscores.journal_row(strangers, tasks, "Skills"))
        self.assertIsNone(optionscores.journal_row([own], tasks, ""))
        self.assertIsNone(optionscores.journal_row([own], {}, "Skills"))

    def test_a_workdir_not_absolute_and_normalised_or_a_task_without_branch_or_start_fills_nothing(self):
        dotted = f"{CLONE}/../../other"
        for task, row in (
            (self.task(dotted), self.row(50, path=dotted)),
            (self.task(f"{CLONE}/"), self.row(50, path=f"{CLONE}/")),
            (self.task(CLONE.lstrip("/")), self.row(50, path=CLONE.lstrip("/"))),
            ({**self.task(CLONE), "branch": None}, self.row(50, branch=None)),
            ({**self.task(CLONE), "start": "soon"}, self.row(50)),
        ):
            with self.subTest(workdir=task["workdir"], branch=task["branch"], start=task["start"]):
                self.assertIsNone(optionscores.journal_row([row], {"work/clone": task}, "Skills"))
        self.assertEqual(optionscores.journal_row([self.row(50)], {"work/clone": self.task(CLONE)}, "Skills"), self.row(50))

    def test_of_two_open_tasks_the_one_holding_the_askers_fresh_rows_fills(self):
        second = "/second"
        tasks = {
            "work/clone": {**self.task(CLONE), "roles": {"Main": "A", "Skills session": "R"}},
            "work/second": self.task(second),
            "work/foreign": {**self.task("/third"), "worker": "Stage"},
            "work/done": {**self.task("/done"), "status": "done"},
            "work/plan": {**self.task("/plan"), "workdir": None},
        }
        at_clone, later_at_clone, at_second = self.row(40), self.row(50), self.row(70, path=second)
        self.assertEqual(optionscores.journal_row([at_clone, later_at_clone], tasks, "Skills"), later_at_clone)
        self.assertEqual(optionscores.journal_row([at_second], tasks, "Skills"), at_second)
        self.assertIsNone(optionscores.journal_row([], tasks, "Skills"))
        self.assertIsNone(optionscores.journal_row([later_at_clone, at_second], tasks, "Skills"))
        self.assertIsNone(optionscores.journal_row([self.row(80, path="/third"), self.row(90, path="/done")], tasks, "Skills"))


if __name__ == "__main__":
    unittest.main()
