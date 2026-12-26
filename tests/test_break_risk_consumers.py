"""Exercise consumers.py of kvb-check-break-risk: who names what a change alters or removes."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from review_support import change, git

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "kvb-check-break-risk" / "scripts" / "consumers.py"
TOOL = "LIMIT = 3\n\n\ndef load(path):\n    return path\n\n\ndef untouched():\n    return 0\n"


class TestConsumers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        change(self.repo, {
            "tool.py": TOOL, "one.py": "import tool\n\ntool.load(1)\ntool.load(2)\ntool.untouched()\n",
            "two.py": "from tool import load\n", "near.py": "preload = 1\n", "alone.py": "def nobody():\n    return 1\n",
        }, "base")

    def call(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(self.repo), *args], capture_output=True, text=True, check=False)

    def rows(self, code: int, *args: str) -> dict[str, dict]:
        done = self.call("--json", *args)
        self.assertEqual(done.returncode, code, done.stderr)
        return {row["name"]: row for row in json.loads(done.stdout)["names"]}

    def stage(self, files: dict[str, str]) -> None:
        for name, text in files.items():
            (self.repo / name).write_text(text, encoding="utf-8")
        git(self.repo, "add", "-A")

    def test_an_altered_body_counts_the_lines_that_name_its_function_and_no_other_name(self):
        self.stage({"tool.py": TOOL.replace("return path", "return str(path)")})
        rows = self.rows(3)
        self.assertEqual(set(rows), {"load", "tool.py"})
        self.assertEqual((rows["load"]["outside"], rows["load"]["files"], rows["load"]["still_named"]), (3, ["one.py", "two.py"], []))

    def test_a_removed_function_that_is_still_named_has_an_exit_code_of_its_own(self):
        self.stage({"tool.py": TOOL.replace("def load(path):\n    return path\n", "")})
        self.assertEqual(self.rows(1)["load"]["still_named"], ["one.py", "two.py"])

    def test_a_removed_function_whose_callers_go_with_it_is_not_still_named(self):
        self.stage({"tool.py": TOOL.replace("def load(path):\n    return path\n", ""), "one.py": "import tool\n", "two.py": "import tool\n"})
        rows = self.rows(0)
        self.assertEqual((rows["load"]["outside"], rows["load"]["still_named"]), (0, []))

    def test_a_change_nobody_names_ends_with_zero(self):
        self.stage({"alone.py": "def nobody():\n    return 2\n"})
        self.assertEqual({name: row["outside"] for name, row in self.rows(0).items()}, {"nobody": 0, "alone.py": 0})

    def test_a_name_another_file_defines_too_is_told_apart(self):
        change(self.repo, {"twin.py": "def load(path):\n    return None\n"}, "twin")
        self.stage({"tool.py": TOOL.replace("return path", "return str(path)")})
        row = self.rows(3)["load"]
        self.assertEqual((row["outside"], row["also_defined_in"]), (3, ["twin.py"]))

    def test_a_base_counts_for_the_commits_since_then(self):
        change(self.repo, {"tool.py": TOOL.replace("LIMIT = 3", "LIMIT = 4")}, "limit")
        self.assertEqual(set(self.rows(0, "--base", "HEAD~1")), {"LIMIT", "tool.py"})

    def test_no_change_and_an_unknown_base_are_refused(self):
        for args in ((), ("--base", "gone")):
            with self.subTest(args=args):
                done = self.call(*args)
                self.assertEqual((done.returncode, done.stdout), (2, ""))


if __name__ == "__main__":
    unittest.main()
