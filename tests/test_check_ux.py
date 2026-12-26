"""Exercise ux.py of kvb-check-ux against a stand-in for Quality."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stubs import stub

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "kvb-check-ux" / "scripts" / "ux.py"
REVIEW = "import os, pathlib\nprint(pathlib.Path(os.environ['HOME'], 'review.json').read_text(encoding='utf-8'))\n"
RULE = {"rule": "ux.cli-message", "path": "tool.py", "line": 3, "severity": "low", "summary": "names no next step"}
OTHER = {**RULE, "rule": "clean.file-lines", "line": None}
JUDGED = {"lens": "ux", "rule": "nielsen.help", "path": "tool.py", "line": 4, "severity": "medium", "message": "no example"}


class TestUx(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.home), "FAKE_LOG": str(self.home / "calls.log"), "KVB_STUB_PYTHON": sys.executable}

    def quality(self, report: object) -> None:
        stub("skills/quality/block.sh", self.bin / "quality")
        (self.bin / "quality.report").write_text(json.dumps(report), encoding="utf-8")

    def review(self, report: object) -> None:
        stub("skills/quality/python.sh", self.bin / "kvb-quality-python")
        script = self.home / ".claude" / "skills" / "kvb-quality-review" / "scripts" / "review.py"
        script.parent.mkdir(parents=True)
        script.write_text(REVIEW, encoding="utf-8")
        (self.home / "review.json").write_text(json.dumps(report), encoding="utf-8")

    def call(self, *args: str) -> tuple[int, list[str]]:
        done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(self.home), *args], env=self.env, capture_output=True, text=True, check=False)
        return done.returncode, done.stdout.splitlines()

    def test_the_rules_alone_give_the_value_and_only_ux_findings(self):
        self.quality({"ux": 95, "findings": [RULE, OTHER]})
        self.assertEqual(self.call("--staged"), (3, ["tool.py:3: ux.cli-message [low] names no next step", "✨ ux 95 %"]))

    def test_full_marks_pass_and_a_change_nobody_sees_has_no_value(self):
        for value, last in ((100, "✨ ux 100 %"), (None, "✨ ux – (no page and no line that speaks to a person changed)")):
            with self.subTest(value=value):
                self.quality({"ux": value, "findings": []})
                self.assertEqual(self.call("--base", "main"), (0, [last]))

    def test_a_judged_finding_keeps_the_mark_of_an_estimate(self):
        self.review({"scores": {"ux": "~90"}, "findings": [JUDGED, {**JUDGED, "lens": "quality"}]})
        self.assertEqual(self.call("--staged", "--judgement", str(self.home / "answer.json")), (3, ["tool.py:4: nielsen.help [medium] no example", "✨ ux ~90 %"]))

    def test_a_missing_or_older_quality_gives_no_value(self):
        self.assertEqual(self.call("--staged"), (2, []))
        self.quality({"findings": []})
        self.assertEqual(self.call("--staged"), (2, []))
        self.assertEqual(self.call("--staged", "--judgement", "answer.json"), (2, []))


if __name__ == "__main__":
    unittest.main()
