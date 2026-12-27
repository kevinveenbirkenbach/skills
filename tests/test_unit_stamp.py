from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "unit_stamp.py"


class TestUnitStamp(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tree = Path(folder.name)
        subprocess.run(["git", "init", "-q", str(self.tree)], check=True)
        (self.tree / ".gitignore").write_text("build/\nignored.txt\n", encoding="utf-8")
        (self.tree / "code.py").write_text("x = 1\n", encoding="utf-8")
        self.env = {key: value for key, value in os.environ.items() if key != "CI"}

    def stamp(self, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.tree, env=env or self.env, capture_output=True, text=True, check=False)

    def recorded(self) -> str:
        seen = self.stamp("fingerprint").stdout.strip()
        self.assertEqual(self.stamp("record", seen).returncode, 0)
        return seen

    def test_an_unchanged_tree_matches_the_green_run_and_an_ignored_file_changes_nothing(self):
        seen = self.recorded()
        (self.tree / "ignored.txt").write_text("noise\n", encoding="utf-8")
        self.assertEqual(self.stamp("fingerprint").stdout.strip(), seen)
        self.assertEqual(self.stamp("matches", seen).returncode, 0)

    def test_negative_control_a_changed_or_a_new_untracked_file_does_not_skip(self):
        for name, content in (("code.py", "x = 2\n"), ("new.py", "y = 1\n")):
            with self.subTest(name=name):
                self.recorded()
                (self.tree / name).write_text(content, encoding="utf-8")
                fresh = self.stamp("fingerprint").stdout.strip()
                self.assertEqual(self.stamp("matches", fresh).returncode, 1)

    def test_ci_never_skips_even_on_a_matching_stamp(self):
        seen = self.recorded()
        self.assertEqual(self.stamp("matches", seen, env={**self.env, "CI": "true"}).returncode, 1)


if __name__ == "__main__":
    unittest.main()
