"""Exercise context.py: one count per message id, days, compactions and the threshold shares."""

from __future__ import annotations

import datetime
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "kvb-skill-silence" / "scripts" / "context.py"


def turn(day: str, mid: str, cached: int) -> str:
    usage = {"input_tokens": 100, "cache_read_input_tokens": cached, "cache_creation_input_tokens": 0}
    return json.dumps({"timestamp": f"{day}T10:00:00Z", "message": {"id": mid, "usage": usage}})


class TestContext(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        today = datetime.datetime.now(datetime.UTC).date()
        self.today, self.yesterday = today.isoformat(), (today - datetime.timedelta(days=1)).isoformat()
        lines = [
            turn(self.today, "m1", 400_000),
            turn(self.today, "m1", 400_000),
            turn(self.today, "m2", 49_900),
            turn(self.yesterday, "m3", 599_900),
            json.dumps({"timestamp": f"{self.today}T11:00:00Z", "type": "system", "subtype": "compact_boundary"}),
            "not json",
        ]
        (self.root / "project").mkdir()
        (self.root / "project" / "session.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        subagents = self.root / "project" / "session" / "subagents"
        subagents.mkdir(parents=True)
        (subagents / "agent-a1.jsonl").write_text(turn(self.today, "s1", 0) + "\n", encoding="utf-8")

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root), *args], capture_output=True, text=True, check=False
        )

    def test_days_turns_compactions_and_shares(self):
        result = self._run("--days", "2", "--threshold", "300000", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        yesterday, today = json.loads(result.stdout)
        self.assertEqual(
            (yesterday["day"], yesterday["turns"], yesterday["compactions"], yesterday["over"]["300000"]),
            (self.yesterday, 1, 0, {"turns": 100, "tokens": 50}),
        )
        self.assertEqual(
            (today["day"], today["turns"], today["tokens"], today["compactions"], today["over"]["300000"]),
            (self.today, 3, 450_200, 1, {"turns": 33, "tokens": 22}),
        )

    def test_a_long_transcript_loads_the_program_of_the_prices_once(self):
        spec = importlib.util.spec_from_file_location("kvb_test_context", SCRIPT)
        context = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(context)
        usage = {"input_tokens": 1_000_000}
        rows = [{"timestamp": f"{self.today}T10:00:00Z", "message": {"id": f"p{number}", "model": "claude-opus-5-6", "usage": usage}} for number in range(50)]
        (self.root / "project" / "long.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8")
        families = context.part("spend").price_table(None)["families"]
        with unittest.mock.patch.object(context.importlib.util, "module_from_spec", wraps=importlib.util.module_from_spec) as loaded:
            mean = context.costs(self.root, self.today, families)
        self.assertEqual((list(mean), loaded.call_count), ([self.today], 0))

    def test_a_folder_named_by_a_transcript_adds_no_line_and_moves_no_terminal(self):
        row = {**json.loads(turn(self.today, "m9", 1)), "cwd": "/gone\x1b[2J\nsession forged\0"}
        (self.root / "project" / "odd.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
        said = self._run("--days", "1", "--threshold", "1", "--wanted", "200000").stdout
        self.assertIn("/gone?[2J?session forged?", said)

    def test_usage_errors_exit_2(self):
        self.assertEqual(self._run("--days", "0", "--threshold", "1").returncode, 2)
        self.assertEqual(self._run("--days", "1").returncode, 2)


if __name__ == "__main__":
    unittest.main()
