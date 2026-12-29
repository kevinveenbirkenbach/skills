"""Requirement 063: block.py builds the commit table and message block from one run of every scoring script."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from score_fixture import git_env
from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS = REPO_ROOT / "skills"
ORGANIZE = SKILLS / "kvb-org-organize" / "scripts"
FAKES = {
    "tokens": "kvb-check-efficiency",
    "measure": "kvb-check-efficiency",
    "security": "kvb-check-security",
    "gate": "kvb-check-gate",
}
FAKE = """import os, pathlib, sys
stem = pathlib.Path(sys.argv[0]).stem.upper()
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    log.write(stem + " " + " ".join(sys.argv[1:]) + "\\n")
sys.stdout.write(os.environ.get("FAKE_" + stem, ""))
sys.stderr.write(os.environ.get("FAKE_" + stem + "_ERR", ""))
sys.exit(int(os.environ.get("FAKE_" + stem + "_CODE", "0")))
"""
OUTPUTS = {
    "TOKENS": "💸 tokens 98 % (skills 100→98 tokens; listing 10→10 words)\n💰 value ?:? (cost 1/day; pass --value with evidence)\n",
    "MEASURE": "💸 tokens 104 % (cpu 1→1.04 s, ram 10→10 MB) · ⏱️ velocity 97 % (wall 2→1.94 s)\n",
    "MEASURE_CODE": "3",
    "SECURITY": "🛡️ security 100 % critical 0 (medusa: 0 findings in 2 files)\n",
    "GATE": "green\ttest\t/tmp/gate-test.log\t2026-11-25T10:00\t-\ngate: green\n",
}
FIGURES = ["--fix", "95", "--break", "2"]


class BlockCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        skills = self.tmp / "skills"
        shutil.copytree(SKILLS / "kvb-check-score", skills / "kvb-check-score",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (skills / "kvb-org-organize" / "scripts").mkdir(parents=True)
        for name in ("nofollow.py", "councilroot.py"):
            shutil.copy(ORGANIZE / name, skills / "kvb-org-organize" / "scripts" / name)
        for stem, skill in FAKES.items():
            (skills / skill / "scripts").mkdir(parents=True, exist_ok=True)
            (skills / skill / "scripts" / f"{stem}.py").write_text(FAKE, encoding="utf-8")
        self.block = skills / "kvb-check-score" / "scripts" / "block.py"
        self.score = skills / "kvb-check-score" / "scripts" / "score.py"
        self.log = self.tmp / "calls.log"
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        env = git_env(self.tmp)
        for args in (("init", "-q", "-b", "feature/block"), ("commit", "-q", "--allow-empty", "-m", "base")):
            subprocess.run(["git", *args], cwd=self.repo, env=env, capture_output=True, check=True)
        (self.repo / "a.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "a.py"], cwd=self.repo, env=env, capture_output=True, check=True)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp), "AGENTS_COUNCIL_ROOT": str(self.tmp / "council"),
                    "FAKE_LOG": str(self.log), **{f"FAKE_{key}": value for key, value in OUTPUTS.items()}}

    def run_block(self, *args: str, **outputs: str) -> subprocess.CompletedProcess:
        env = {**self.env, **{f"FAKE_{key}": value for key, value in outputs.items()}}
        return subprocess.run([sys.executable, "-B", str(self.block), "--repo", str(self.repo), "--base", "HEAD", *args],
                              cwd=self.repo, env=env, capture_output=True, text=True, check=False)

    def run_score(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-B", str(self.score), *args], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, check=False)

    def calls(self) -> list[str]:
        return self.log.read_text(encoding="utf-8").splitlines() if self.log.exists() else []


class TestGolden(BlockCase):
    def test_block_prints_what_the_single_scripts_print(self):
        done = self.run_block(*FIGURES, "--transcripts", "/t", "--", "true")
        values = [*FIGURES, "--efficiency", "104", "--speed", "97", "--security", "100", "--critical", "0", "--value", "?"]
        table = self.run_score(*values, "--commit-table", str(self.repo))
        block = self.run_score(*values, "--message-block")
        after = shlex.join(["python3", str(self.score.resolve()), *values, "--commit-table", str(self.repo)])
        self.assertEqual(done.stdout, f"{table.stdout}\ngate: green\n\n{block.stdout}\nafter the commit: {after} --commit <hash>\n")
        self.assertEqual((done.returncode, table.returncode, block.returncode), (3, 3, 3))

    def test_every_script_gets_the_tree_and_the_base(self):
        self.run_block(*FIGURES, "--transcripts", "/t", "--saves", "500", "--evidence", "e", "--", "make", "test")
        self.assertEqual(self.calls(), [
            f"TOKENS --repo {self.repo} --base HEAD --transcripts /t --value 500 --evidence e",
            "MEASURE --base HEAD -- make test",
            f"SECURITY --repo {self.repo} --base HEAD",
            f"GATE status --repo {self.repo}",
        ])

    def test_a_new_skill_and_a_priced_value_reach_the_block(self):
        done = self.run_block(*FIGURES, "--transcripts", "/t",
                              TOKENS="💸 tokens new (+40 tokens; listing 10→12 words)\n💰 value 1:20 (cost 1/day, value 20/day; e)\n")
        self.assertIn("💸 Tokens: new\n⏱️ Velocity: –\n", done.stdout)
        self.assertIn("💰 Value: 1:20\n", done.stdout)
        self.assertEqual(done.returncode, 3)


class TestPlace(BlockCase):
    def setUp(self):
        super().setUp()
        self.skills = self.block.parents[2]
        queue = stub("skills/score/queue.py", self.skills / "kvb-org-queue" / "scripts" / "queue.py")
        self.placed = ("--queue", str(queue), "--task", "work/a")
        self.asked = f"SECURITY --repo {self.repo} --base HEAD --kept"
        self.scanned = f"SECURITY --repo {self.repo} --base HEAD"
        self.gate = f"GATE status --repo {self.repo}"

    def lack_a_file(self) -> None:
        stub("skills/score/security.py", self.skills / "kvb-check-security" / "scripts" / "security.py")

    def test_a_change_the_memory_answers_whole_takes_no_place(self):
        done = self.run_block(*FIGURES, *self.placed)
        self.assertEqual((done.returncode, self.calls()), (0, [self.asked, self.gate]), done.stderr)
        self.assertNotIn("without a place", done.stderr)

    def test_a_change_with_a_file_to_scan_goes_on_inside_the_queue_with_the_same_words(self):
        kept = self.run_block(*FIGURES, *self.placed)
        self.log.unlink()
        self.lack_a_file()
        done = self.run_block(*FIGURES, *self.placed)
        self.assertEqual(self.calls(), [self.asked, "QUEUE hold --kind test --task work/a", self.scanned, self.gate])
        self.assertEqual((done.returncode, done.stdout), (0, kept.stdout), done.stderr)

    def test_a_measured_command_always_takes_a_place(self):
        self.run_block(*FIGURES, *self.placed, "--", "make", "test")
        self.assertEqual(self.calls(), ["QUEUE hold --kind test --task work/a", "MEASURE --base HEAD -- make test", self.scanned, self.gate])

    def test_a_call_inside_a_queue_job_takes_no_second_place(self):
        self.lack_a_file()
        self.env["KVB_QUEUE_JOB"] = "t9"
        self.run_block(*FIGURES, *self.placed)
        self.assertEqual(self.calls(), [self.scanned, self.gate])

    def test_a_place_needs_the_queue_and_the_task(self):
        for half in (self.placed[:2], self.placed[2:]):
            with self.subTest(half=half):
                done = self.run_block(*FIGURES, *half)
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn("--queue and --task go together", done.stderr)

    def test_a_scan_without_a_task_runs_and_says_that_it_had_no_place(self):
        self.lack_a_file()
        done = self.run_block(*FIGURES)
        self.assertEqual((done.returncode, self.calls()), (0, [self.asked, self.scanned, self.gate]), done.stderr)
        self.assertIn("block: no --queue and --task, so this ran without a place in the queue; pass both\n", done.stderr)


class TestExitCodes(BlockCase):
    def test_exit_codes_are_score_py_s(self):
        cases = {
            "pass": ((), {}, 0),
            "below 90/5": (("--fix", "80"), {}, 1),
            "ask again": (("--", "true"), {}, 3),
            "critical": ((), {"SECURITY": "🛡️ security 50 % critical 1 (medusa: 1 finding)\n", "SECURITY_CODE": "1"}, 4),
        }
        for name, (extra, outputs, code) in cases.items():
            with self.subTest(name):
                done = self.run_block(*FIGURES, *extra, **outputs)
                self.assertEqual(done.returncode, code, done.stderr)


class TestFailures(BlockCase):
    def test_a_failing_script_is_named_and_nothing_is_printed(self):
        cases = {
            "security.py exited 4: 🛡️ security – (not covered: a.py: review by hand)": {
                "SECURITY": "🛡️ security – (not covered: a.py: review by hand)\n", "SECURITY_CODE": "4"},
            "gate.py exited 2: gate: kvb-gate.json cannot be trusted": {
                "GATE_ERR": "gate: kvb-gate.json cannot be trusted\n", "GATE_CODE": "2"},
            "tokens.py printed no figure: nothing changed": {"TOKENS": "nothing changed\n"},
            "measure.py exited 2: base: make exited 2": {"MEASURE_ERR": "base: make exited 2\n", "MEASURE_CODE": "2"},
        }
        for message, outputs in cases.items():
            with self.subTest(message):
                done = self.run_block(*FIGURES, "--transcripts", "/t", "--", "make", **outputs)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (2, "", f"block: {message}\n"))

    def test_saves_without_evidence_is_a_usage_error_before_any_script(self):
        done = self.run_block(*FIGURES, "--transcripts", "/t", "--saves", "500")
        self.assertEqual(done.returncode, 2)
        self.assertIn("--saves needs --evidence and --transcripts", done.stderr)
        self.assertEqual(self.calls(), [])

    def test_an_out_of_range_fix_is_a_usage_error_before_any_script(self):
        done = self.run_block("--fix", "120", "--break", "2")
        self.assertEqual(done.returncode, 2)
        self.assertEqual(self.calls(), [])


class TestQualityScore(BlockCase):
    def install_quality(self, report: str) -> None:
        scripts = self.tmp / ".claude" / "skills" / "kvb-quality-score" / "scripts"
        scripts.mkdir(parents=True)
        (scripts / "score.py").write_text(FAKE, encoding="utf-8")
        bin_dir = self.tmp / "bin"
        stub("skills/quality/block.sh", bin_dir / "quality")
        (bin_dir / "quality.report").write_text(report, encoding="utf-8")
        stub("skills/quality/python.sh", bin_dir / "kvb-quality-python")
        self.env["PATH"] = f"{bin_dir}{os.pathsep}{self.env['PATH']}"
        self.env["KVB_STUB_PYTHON"] = sys.executable

    def test_installed_quality_scores_with_legal_and_architecture_of_the_staged_change(self):
        self.install_quality('{"legal": 100, "legal_blockers": 0, "legal_unchecked": 2, "architecture": 95}')
        done = self.run_block(*FIGURES, SCORE="block of quality\n")
        values = f"{' '.join(FIGURES)} --efficiency - --speed - --security 100 --critical 0 --legal ~100 --legal-blockers 0 --architecture 95"
        self.assertEqual(self.calls()[-3:], ["QUALITY check --staged --json",f"SCORE {values} --commit-table {self.repo}", f"SCORE {values} --message-block"])
        self.assertNotIn("unscored", done.stderr)

    def test_without_quality_or_with_a_report_lacking_a_value_the_own_score_runs_and_says_so(self):
        for name, report in (("missing", None), ("no architecture", '{"legal": 100, "legal_blockers": 0}')):
            with self.subTest(name):
                if report is not None:
                    self.install_quality(report)
                done = self.run_block(*FIGURES)
                self.assertIn("block: legal and architecture unscored", done.stderr)
                self.assertNotIn("--legal", done.stdout)
                self.assertFalse(any(call.startswith("SCORE") for call in self.calls()))


if __name__ == "__main__":
    unittest.main()
