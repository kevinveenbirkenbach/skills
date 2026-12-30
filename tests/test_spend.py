"""What a session costs, at which size it is cheapest compacted, and which file sets that limit."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-skill-silence" / "scripts"
CONTEXT = SCRIPTS / "context.py"
MARKER = "zebrafinch"
PRICES = {"date": "2026-01-01", "families": {"opus": {"input": 4, "output": 20, "cache_read": 1, "cache_write": 5}}}
OPUS = "claude-opus-9"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"kvb_test_{name}", SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


SPEND = load("spend")
WINDOW = load("window")


def answer(number: int, usage: dict, content: list[dict] | None = None, **entry: object) -> str:
    stamp = datetime.now(UTC).isoformat()
    return json.dumps({"type": "assistant", "timestamp": stamp, "message": {"id": f"m{number}", "model": OPUS, "usage": usage, "content": content or []}, **entry})


def used(read: int, write: int, output: int) -> dict:
    return {"input_tokens": 0, "cache_read_input_tokens": read, "cache_creation_input_tokens": write, "output_tokens": output}


def grown(sizes: list[int], fresh: tuple[int, ...] = ()) -> list:
    return [SPEND.Step(OPUS, {"input": 0, "cache_read": size, "cache_write": 0, "output": 100}, size, index in fresh) for index, size in enumerate(sizes)]


class TestCheapestSize(unittest.TestCase):
    def test_a_course_costs_its_reads_its_growth_its_answers_and_each_compaction(self):
        steps = grown([100, 200, 300])
        prices = PRICES["families"]["opus"]
        never = 100 * 5 + 100 * 20 + (100 * 1 + 100 * 5 + 100 * 20) + (200 * 1 + 100 * 5 + 100 * 20)
        self.assertAlmostEqual(SPEND.course_cost(steps, 1000, 120, prices) * 1e6, never)
        once = never + 200 * 1 + 20 * (20 + 5) - 200 + 120
        self.assertAlmostEqual(SPEND.course_cost(steps, 250, 120, prices) * 1e6, once)

    def test_a_short_conversation_is_cheapest_left_alone(self):
        found = SPEND.cheapest(grown([50_000 + 2_000 * step for step in range(10)]), PRICES["families"])
        self.assertIsNone(found["limit"])
        self.assertEqual(found["cost"], found["never"])

    def test_a_long_steady_one_is_compacted_and_no_other_size_is_cheaper(self):
        steps = grown([50_000 + 2_000 * step for step in range(400)])
        found = SPEND.cheapest(steps, PRICES["families"])
        self.assertLess(found["cost"], found["never"])
        self.assertFalse(found["measured"])
        others = [SPEND.course_cost(steps, size, found["kept"], PRICES["families"]["opus"]) for size in range(60_000, 860_000, 20_000)]
        self.assertAlmostEqual(found["cost"], min(others))

    def test_the_more_a_compaction_leaves_the_later_it_pays(self):
        early = SPEND.cheapest(grown([50_000 + 2_000 * step for step in range(400)]), PRICES["families"])
        sizes = [50_000 + 2_000 * step for step in range(200)] + [200_000 + 2_000 * step for step in range(200)]
        late = SPEND.cheapest(grown(sizes, fresh=(200,)), PRICES["families"])
        self.assertEqual((late["kept"], late["measured"]), (200_000, True))
        self.assertGreater(late["limit"], early["limit"])

    def test_a_model_without_a_price_has_no_cheapest_size(self):
        self.assertIsNone(SPEND.cheapest([SPEND.Step("other", used(1, 0, 0), 1)], PRICES["families"]))


class TestSession(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.project = self.home / "project"
        (self.project / ".claude").mkdir(parents=True)
        (self.home / ".claude").mkdir()
        self.root = self.home / "transcripts"
        (self.root / "one" / "s1" / "subagents").mkdir(parents=True)
        self.prices = self.home / "prices.json"
        self.prices.write_text(json.dumps(PRICES), encoding="utf-8")
        for path in ("loose.py", "skills/kvb-a/scripts/held.py", "checkout/.git/HEAD", "checkout/own.py"):
            (self.home / path).parent.mkdir(parents=True, exist_ok=True)
            (self.home / path).write_text("", encoding="utf-8")
        shell = f"python3 {self.home}/loose.py {MARKER}; python3 {self.home}/skills/kvb-a/scripts/held.py; python3 {self.home}/checkout/own.py; python3 {MARKER}.py"
        call = {"type": "tool_use", "name": "Bash", "input": {"command": shell}}
        cwd = {"cwd": str(self.project)}
        self.write("one/s1.jsonl", [
            json.dumps({"type": "user", "message": {"role": "user", "content": MARKER}, **cwd}),
            answer(1, used(0, 100_000, 1_000), [{**call, "id": "c1"}], **cwd),
            answer(1, used(0, 100_000, 1_000), [{"type": "text", "text": MARKER}], **cwd),
            json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "c1", "content": MARKER * 400}]}, **cwd}),
            answer(2, used(100_000, 20_000, 2_000), [{**call, "id": "c2"}, {"type": "tool_use", "id": "c3", "name": MARKER + " spoken", "input": {}}], **cwd),
            "not json",
        ])
        hour = {**used(0, 10_000, 0), "cache_creation": {"ephemeral_1h_input_tokens": 10_000, "ephemeral_5m_input_tokens": 0}}
        self.write("one/s1/subagents/agent-a.jsonl", [answer(3, hour)])

    def write(self, name: str, lines: list[str]) -> None:
        (self.root / name).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def run_context(self, *args: str) -> subprocess.CompletedProcess:
        command = [sys.executable, str(CONTEXT), "--root", str(self.root), "--prices", str(self.prices), *args]
        return subprocess.run(command, capture_output=True, text=True, check=False, env={**os.environ, "HOME": str(self.home)})

    def report(self, *args: str) -> dict:
        done = self.run_context("--session", "s1", "--json", *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_cost_counts_each_answer_once_by_kind_with_its_subagents(self):
        found = self.report()
        self.assertEqual((found["steps"], found["subagents"], found["unpriced"]), (3, 1, 0))
        costs = {kind: round(part["cost"], 6) for kind, part in found["kinds"].items()}
        self.assertEqual(costs, {"input": 0, "cache_read": 0.1, "cache_write": 0.68, "output": 0.06})

    def test_a_repeated_call_shows_as_tool_and_digest_and_a_loose_script_by_its_file_name(self):
        found = self.report()
        self.assertEqual([(row["tool"], row["count"], len(row["digest"])) for row in found["repeated"]], [("Bash", 2, 8)])
        self.assertGreaterEqual(found["repeated"][0]["tokens"], len(MARKER) * 100)
        self.assertEqual(found["scripts"], [{"script": "loose.py", "count": 2}])

    def test_a_transcript_last_written_before_the_days_asked_for_is_not_read_for_their_cost(self):
        old = self.root / "one" / "old.jsonl"
        self.write("one/old.jsonl", [answer(9, used(0, 900_000, 90_000))])
        found = [json.loads(self.run_context("--days", "1", "--threshold", "1", "--json").stdout)[0]["step_cost"]]
        os.utime(old, (0, 0))
        found.append(json.loads(self.run_context("--days", "1", "--threshold", "1", "--json").stdout)[0]["step_cost"])
        old.unlink()
        found.append(json.loads(self.run_context("--days", "1", "--threshold", "1", "--json").stdout)[0]["step_cost"])
        self.assertEqual((found[1] == found[2], found[0] > found[2]), (True, True), found)

    def test_a_script_name_no_file_system_takes_is_left_out_without_a_word(self):
        long = {"type": "tool_use", "id": "c9", "name": "Bash", "input": {"command": f"python3 /{'x' * 300}.py"}}
        self.write("one/s2.jsonl", [answer(1, used(0, 100_000, 1_000), [long], cwd=str(self.project))])
        done = self.run_context("--session", "s2", "--json")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(json.loads(done.stdout)["scripts"], [])

    def test_no_word_of_the_conversation_is_printed(self):
        for args in ((), ("--json",), ("--wanted", "280000")):
            with self.subTest(args=args):
                done = self.run_context("--session", "s1", *args)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertNotIn(MARKER, done.stdout + done.stderr)

    def test_the_session_is_named_with_the_file_that_wins(self):
        settings = {"user": self.home / ".claude" / "settings.json", "shared": self.project / ".claude" / "settings.json", "own": self.project / ".claude" / "settings.local.json"}
        self.assertIn("no settings file sets", self.report("--wanted", "280000")["limit"][0])
        for place, value in (("user", "280000"), ("shared", "300000"), ("own", "500000")):
            settings[place].write_text(json.dumps({"env": {WINDOW.VARIABLE: value}}), encoding="utf-8")
            limit = self.report("--wanted", "280000")["limit"]
            with self.subTest(place=place):
                expected = [] if value == "280000" else [f"session s1 compacts at {value}, not at 280000: {settings[place]} sets it"]
                self.assertEqual(limit, expected)
        settings["own"].write_text("{", encoding="utf-8")
        self.assertIn("nobody knows", self.report("--wanted", "280000")["limit"][0])

    def test_the_managed_settings_outrank_the_folder(self):
        managed = self.home / "managed.json"
        managed.write_text(json.dumps({"env": {WINDOW.VARIABLE: "1"}}), encoding="utf-8")
        (self.project / ".claude" / "settings.local.json").write_text(json.dumps({"env": {WINDOW.VARIABLE: "280000"}}), encoding="utf-8")
        self.assertIn(str(managed), WINDOW.differs(self.project, 280_000, self.home, managed))
        self.assertIsNone(WINDOW.differs(self.project, 280_000, self.home, self.home / "none.json"))

    def test_the_days_carry_the_mean_cost_of_a_turn_and_the_sessions_astray(self):
        done = self.run_context("--days", "1", "--threshold", "50000", "--wanted", "280000", "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(done.stdout)
        self.assertAlmostEqual(found["days"][0]["step_cost"], (0.5 + 0.02 + 0.1 + 0.1 + 0.04 + 0.08) / 3)
        self.assertEqual([line.split()[1] for line in found["limits"]], ["s1"])

    def test_an_unknown_session_and_a_missing_price_table_are_refused(self):
        self.assertEqual(self.run_context("--session", "s9").returncode, 2)
        self.prices.write_text("[]", encoding="utf-8")
        refused = self.run_context("--session", "s1")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("no price table", refused.stderr)


if __name__ == "__main__":
    unittest.main()
