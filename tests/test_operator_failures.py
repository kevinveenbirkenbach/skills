"""Failed rows are counted per week and agent, with the reason as a word (requirement 455)."""

from __future__ import annotations

import datetime
import json
import shutil
import subprocess
import unittest
from pathlib import Path

import test_operator as base
from hub_support import HUB, REPO_ROOT
from kvb_orchestrator import rowends
from test_operator_trial import Tried

failures = base.operator_script.FAILURES
WEEK = 7 * 86400
SKILLS = REPO_ROOT / "skills"
PROBE = Path(__file__).resolve().parent / "fixtures" / "rowfailures_probe.js"


def day(text: str) -> int:
    return int(datetime.datetime.fromisoformat(f"{text}T12:00:00+00:00").timestamp())


class TestWords(unittest.TestCase):
    def test_the_reason_becomes_one_word(self):
        for why, output, word in (
            ("exit 1", " ! [rejected]  main -> main (fetch first)\n", failures.REMOTE), ("exit 1", "cp: /etc/x: Permission denied\n", failures.RIGHT),
            ("exit 1", "gh: Not allowed (HTTP 403)\n", failures.RIGHT), ("exit 127", "nowhere: command not found\n", failures.MISSED), ("no start (ENOENT)", "", failures.MISSED),
            ("exit 1", "2 tests failed\n", failures.PROGRAM), ("exit 1", "Permission denied\n" + "x" * failures.READ, failures.PROGRAM),
        ):
            with self.subTest(why=why, output=output[:40]):
                self.assertEqual(failures.word_of(why, output), word)

    def test_each_week_counts_each_agent_by_word_the_newest_first(self):
        monday, sunday = day("2026-12-21"), day("2026-12-27")
        rows = {
            "operator/a": {"failures": [{"ts": monday, "word": failures.REMOTE, "agents": ["One"]}, {"ts": sunday, "word": failures.REMOTE, "agents": ["One", "Two"]}]},
            "operator/b": {"failures": [{"ts": monday + WEEK, "word": failures.PROGRAM, "agents": []}, {"ts": monday - 86400, "word": failures.RIGHT, "agents": ["One"]}]}, "operator/c": {},
        }
        none = dict.fromkeys(failures.WORDS, 0)
        self.assertEqual(failures.weekly(rows), [
            {"week": "2026-W53", "agent": failures.NOBODY, "words": {**none, failures.PROGRAM: 1}}, {"week": "2026-W52", "agent": "One", "words": {**none, failures.REMOTE: 2}},
            {"week": "2026-W52", "agent": "Two", "words": {**none, failures.REMOTE: 1}}, {"week": "2026-W51", "agent": "One", "words": {**none, failures.RIGHT: 1}},
        ])

    def test_an_entry_nobody_noted_counts_nothing_and_stops_nothing(self):
        whole = {"ts": day("2026-12-21"), "word": failures.PROGRAM, "agents": ["One"]}
        broken = [{"ts": 1, "word": failures.PROGRAM}, {**whole, "agents": 3}, {**whole, "agents": [3]}, {**whole, "ts": "1"}, {**whole, "ts": 10**20}, {**whole, "word": None}, "x", None]
        self.assertEqual([found["agent"] for found in failures.weekly({"operator/a": {"failures": [*broken, whole]}, "operator/b": {"failures": 3}})], ["One"])

    def test_a_row_keeps_only_its_last_failures(self):
        held = {"failures": [{"ts": at, "word": failures.PROGRAM, "agents": []} for at in range(failures.KEPT)], "roles": {"One": "A", "Operator": "R"}}
        found = failures.noted(held, failures.RIGHT, 99.5)
        self.assertEqual((len(found), found[0]["ts"], found[-1]), (failures.KEPT, 1, {"ts": 99, "word": failures.RIGHT, "agents": ["One"]}))


class TestCounted(Tried):
    def test_a_failure_stays_counted_after_its_row_is_added_again_and_runs(self):
        denied = "true && echo 'x: Permission denied' && false"
        self.taken(denied)
        self.assertIn("failed operator/tried: exit 1", self._feed("y\n").stdout)
        self.taken("true")
        self.assertIn("done operator/tried", self._feed("y\n").stdout)
        hub = rowends.word_args(SKILLS, "exit 1", "! [rejected] main")
        self.taken("true && false")
        self._out("failed", "tried", "--why", "exit 1", "--command", "true && false", "--dir", str(self.base), *hub)
        week = failures.week_of(datetime.datetime.now(datetime.UTC).timestamp())
        self.assertEqual(self._out("failures"), ["| Week | Agent | Failed | check missed it | remote changed | right missing | program failed |", "|---|---|---:|---:|---:|---:|---:|", f"| {week} | One | 2 | 0 | 1 | 1 | 0 |"])

    def test_a_row_the_hub_refuses_counts_as_no_failure_and_one_it_failed_keeps_its_word(self):
        self.taken("true && false")
        row = ("--command", "true && false", "--dir", str(self.base))
        self._out("failed", "tried", "--why", "exit 1", *row, "--word", failures.REMOTE)
        self.assertIn("refused operator/tried", self._out("refused", "tried", "--why", "no place", *row, "--once-since", "1.5")[0])
        self.assertEqual(self._out("failures")[2].split(" | ")[1:], ["One", "1", "0", "1", "0", "0 |"])

    def test_the_hub_names_a_word_only_when_the_output_says_more_than_the_reason(self):
        for output, args in (("2 tests failed", []), ("! [rejected] main", [f"--word={failures.REMOTE}"])):
            with self.subTest(output=output):
                self.assertEqual(rowends.word_args(SKILLS, "exit 1", output), args)

    def test_a_skill_without_the_words_gets_none_from_the_hub(self):
        self.assertEqual(rowends.word_args(self.base, "exit 1", ""), [])


class TestShown(unittest.TestCase):
    def rows(self, weeks: int) -> dict[str, dict]:
        found = [{"ts": day("2026-12-21") - at * WEEK, "word": failures.PROGRAM, "agents": ["One"]} for at in range(weeks)]
        return {"operator/a": {"failures": found}, "operator/b": {"failures": [{"ts": day("2026-12-22"), "word": word, "agents": ["Two"]} for word in (failures.RIGHT, failures.REMOTE, failures.REMOTE, "an older word")]}}

    def drawn(self, rows: list[dict], opened: bool) -> dict | None:
        """Returns:
            what the page draws of rows, None for nothing.
        """
        done = subprocess.run([shutil.which("node"), str(PROBE), str(HUB / "templates"), json.dumps({"rows": rows, "open": opened})], capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def test_the_hub_lists_the_newest_weeks_that_had_a_failure(self):
        found = rowends.weekly(SKILLS, self.rows(rowends.WEEKS_SHOWN + 2))
        self.assertEqual(len({row["week"] for row in found}), rowends.WEEKS_SHOWN)
        self.assertEqual([(row["week"], row["agent"]) for row in found[:3]], [("2026-W52", "One"), ("2026-W52", "Two"), ("2026-W51", "One")])
        self.assertEqual((rowends.weekly(SKILLS, {"operator/c": {}}), rowends.weekly(Path("/nowhere"), self.rows(1))), ([], []))

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_page_names_week_agent_count_and_every_reason(self):
        found = self.drawn(rowends.weekly(SKILLS, self.rows(2)), True)
        self.assertEqual(found["lines"], [
            ["Week", "Agent", "Failed", "Why"], ["2026-W52", "<One>", "1", "1 program failed"], ["2026-W52", "<Two>", "4", "2 remote changed, 1 right missing, 1 an older word"], ["2026-W51", "<One>", "1", "1 program failed"],
        ])
        self.assertEqual((found["summary"], found["shut"], found["kept"]), ("Failed rows per week (newest 2026-W52, 2 agents)", False, True))

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_page_draws_nothing_while_no_row_failed(self):
        self.assertIsNone(self.drawn([], True))


if __name__ == "__main__":
    unittest.main()
