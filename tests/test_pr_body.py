from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
BODY = REPO_ROOT / "skills" / "kvb-git-pr-create" / "scripts" / "body.py"
TABLE = "| Metric | Value |\n| --- | --- |\n| 🎯 Fix | 95 % |"
SCORE = f"""import os, sys
with open(os.environ["SCORE_LOG"], "w", encoding="utf-8") as log:
    log.write(" ".join(sys.argv[1:]))
print({TABLE!r})
sys.exit(3)
"""
TEMPLATE = "# Pull Request\n\nIntro.\n\n---\n\n## Summary\n\nDescribe.\n\n---\n\n## What\n\nDuplicate.\n\n## Change Type\n\n- [ ] **Major**\n- [ ] **Patch**\n"
VALUES = "--fix 95 --break 2 --efficiency - --speed - --security 100 --critical 0 --legal 100 --legal-blockers 0 --architecture 100"


class BodyCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        (self.repo / ".github").mkdir(parents=True)
        (self.repo / ".github" / "pull_request_template.md").write_text(TEMPLATE, encoding="utf-8")
        self.out = self.tmp / "body.md"
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "SCORE_LOG": str(self.tmp / "score.log")}

    def install_quality(self) -> None:
        scripts = self.tmp / ".claude" / "skills" / "kvb-quality-score" / "scripts"
        scripts.mkdir(parents=True)
        (scripts / "score.py").write_text(SCORE, encoding="utf-8")
        tools = stub("skills/quality/python.sh", self.tmp / "bin" / "kvb-quality-python").parent
        self.env["PATH"] = f"{tools}{os.pathsep}{self.env['PATH']}"
        self.env["KVB_STUB_PYTHON"] = sys.executable

    def body(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-B", str(BODY), *args], cwd=self.repo, env=self.env, input=stdin, capture_output=True, text=True, timeout=60, check=False)

    def render(self, *extra: str) -> subprocess.CompletedProcess:
        return self.body("render", "--repo", str(self.repo), "--what", "Adds X.", "--why", "Y broke.", "--score", VALUES, "--out", str(self.out), *extra)

    def hook(self, command: str) -> subprocess.CompletedProcess:
        return self.body("hook", stdin=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.repo)}))


class TestRender(BodyCase):
    def test_the_body_holds_every_section_the_kept_template_parts_closes_and_a_valid_seal(self):
        self.install_quality()
        done = self.render("--commits", "main..HEAD", "--proven", "unit 8 passed", "--derived", "no consumer", "--open", "e2e not run", "--closes", "12", "--closes", "13", "--footer", "🤖 Generated with Claude Code")
        self.assertEqual(done.returncode, 0, done.stderr)
        text = self.out.read_text(encoding="utf-8")
        headings = [line for line in text.splitlines() if line.startswith("## ")]
        self.assertEqual(headings, ["## What", "## Why", "## Confidence", "## Evidence", "## Open points", "## Summary", "## Change Type"])
        for part in (TABLE, "- ✅ proven: unit 8 passed", "- 🧠 derived: no consumer", "- e2e not run", "- [ ] **Major**", "Closes #12\nCloses #13", "Created with https://s.veen.world/skills", "🤖 Generated with Claude Code"):
            with self.subTest(part=part):
                self.assertIn(part, text)
        self.assertNotIn("Duplicate.", text)
        self.assertNotIn("Intro.", text)
        self.assertEqual((self.tmp / "score.log").read_text(encoding="utf-8"), f"{VALUES} --pr-table --commits main..HEAD")
        self.assertEqual(self.hook(f"gh pr create --title t --body-file {self.out}").returncode, 0)

    def test_without_quality_nothing_is_written(self):
        done = self.render()
        self.assertEqual(done.returncode, 2)
        self.assertIn("install kvb-quality-score", done.stderr)
        self.assertFalse(self.out.exists())


class TestHook(BodyCase):
    def setUp(self):
        super().setUp()
        self.install_quality()
        self.assertEqual(self.render().returncode, 0)

    def test_agent_pr_calls_without_an_unchanged_render_are_refused(self):
        edited = self.tmp / "edited.md"
        edited.write_text(self.out.read_text(encoding="utf-8").replace("Adds X.", "Adds Z."), encoding="utf-8")
        for command in (
            "gh pr create --title t",
            "gh pr create --fill",
            "gh pr create --title t --body text",
            f"gh pr create --body-file {self.out} -b more",
            f"gh pr create --body-file {edited}",
            "gh pr create --body-file -",
            "gh pr create --body-file missing.md",
            "gh pr edit 5 --body new",
            f"gh pr edit 5 --body-file={edited}",
            "gh pr create --title 'open",
        ):
            with self.subTest(command=command):
                done = self.hook(command)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("kvb-git-pr-create: gh pr", done.stderr)

    def test_a_render_label_edits_and_other_commands_pass(self):
        for command in (f"gh pr create --title t --body-file {self.out}", f"gh pr create -F {os.path.join(os.pardir, self.out.name)}", f"gh pr edit 5 --body-file={self.out}", "gh pr edit 5 --add-label bug", "gh pr view 5", "make test"):
            with self.subTest(command=command):
                self.assertEqual(self.hook(command).returncode, 0)


if __name__ == "__main__":
    unittest.main()
