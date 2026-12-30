"""Exercise autonomy.py of kvb-check-autonomy: leads of a small repository and the score of a report."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from review_support import change, git

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "kvb-check-autonomy" / "scripts" / "autonomy.py"
PHASES = ("run", "build", "test", "deploy", "operate", "update", "debug")
FINDING = {"phase": "update", "severity": "high", "path": "docs/release.md", "line": 1, "message": "only an agent knows the steps", "evidence": "proven: read"}


class AutonomyCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        change(self.repo, {"docs/release.md": "Ask the agent to release.\n", "src/plain.py": "TOTAL = 1 + 1\n"}, "base")

    def call(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True, check=False)

    def leads(self, *extra: str) -> set[tuple[str, str, int]]:
        done = self.call("leads", "--repo", str(self.repo), "--json", *extra)
        self.assertEqual(done.returncode, 0, done.stderr)
        return {(lead["kind"], lead["path"], lead["line"]) for lead in json.loads(done.stdout)}

    def score(self, findings: list, **phases: str) -> subprocess.CompletedProcess:
        report = self.root / "report.json"
        report.write_text(json.dumps({"phases": {**dict.fromkeys(PHASES, "works"), **phases}, "findings": findings}), encoding="utf-8")
        return self.call("score", "--repo", str(self.repo), "--report", str(report))


class TestLeads(AutonomyCase):
    def test_each_kind_is_found_at_its_line_and_plain_code_is_not(self):
        change(self.repo, {
            "src/ask.py": "import json\nimport openai\n",
            "src/ask.js": 'const client = require("openai");\n',
            "ci/build.sh": "set -e\nclaude -p 'build it'\n",
            "compose.yml": "services:\n  db:\n    image: postgres:latest\n",
            "src/web.py": "user_agent = 'x'\nagent = Agent()\n",
        }, "more")
        self.assertEqual(self.leads(), {
            ("agent as instruction", "docs/release.md", 1), ("model call", "src/ask.py", 2), ("model call", "src/ask.js", 1),
            ("agent started", "ci/build.sh", 2), ("floating input", "compose.yml", 3),
        })

    def test_a_base_leaves_out_files_that_did_not_change(self):
        change(self.repo, {"src/ask.py": "import anthropic\n"}, "more")
        self.assertEqual(self.leads("--base", "HEAD~1"), {("model call", "src/ask.py", 1)})

    def test_a_binary_file_and_a_link_out_of_the_repository_are_not_read(self):
        outside = self.root / "outside.py"
        outside.write_text("import openai\n", encoding="utf-8")
        (self.repo / "link.py").symlink_to(outside)
        (self.repo / "blob.bin").write_bytes(b"\xff\xfe\nimport openai\n")
        git(self.repo, "add", "-A")
        self.assertEqual({path for _, path, _ in self.leads()}, {"docs/release.md"})

    def test_an_unknown_base_is_refused_and_never_reads_as_free_of_leads(self):
        for base in ("gone", "--output=x"):
            with self.subTest(base=base):
                done = self.call("leads", "--repo", str(self.repo), f"--base={base}")
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertTrue(done.stderr.startswith("autonomy: "), done.stderr)
                self.assertNotIn("Traceback", done.stderr)


class TestScore(AutonomyCase):
    def test_more_or_worse_findings_never_raise_the_number_and_it_stays_above_zero(self):
        values = []
        for severities in ((), ("low",), ("medium",), ("medium", "low"), ("high",), ("high", "high"), ("high",) * 9):
            done = self.score([{**FINDING, "severity": severity} for severity in severities], update="degraded")
            self.assertEqual(done.returncode, 3 if severities else 0, done.stderr)
            values.append(int(done.stdout.split()[2]))
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertEqual((values[0], values[-1]), (100, 0))

    def test_the_same_report_gives_the_same_line(self):
        self.assertEqual(self.score([FINDING], update="stops").stdout, self.score([FINDING], update="stops").stdout)

    def test_a_critical_finding_has_an_exit_code_of_its_own_also_beside_an_unchecked_phase(self):
        critical = [{**FINDING, "severity": "critical"}]
        self.assertEqual([self.score(critical, update="stops", **more).returncode for more in ({}, {"debug": "unchecked"})], [1, 1])

    def test_an_unchecked_phase_is_named_and_gives_no_number(self):
        done = self.score([], debug="unchecked")
        self.assertEqual(done.returncode, 4)
        self.assertNotIn("%", done.stdout)
        self.assertIn("debug", done.stdout)

    def test_a_report_that_contradicts_itself_or_lacks_proof_is_refused(self):
        cases = {
            "stops without a reason": ([], {"update": "stops"}),
            "works against a high finding": ([FINDING], {}),
            "unknown answer": ([], {"update": "fine"}),
            "unknown phase": ([], {"sleep": "works"}),
            "line past the end": ([{**FINDING, "line": 2}], {"update": "stops"}),
            "line that is a truth value": ([{**FINDING, "line": True}], {"update": "stops"}),
            "missing file": ([{**FINDING, "path": "gone.md"}], {"update": "stops"}),
            "file outside": ([{**FINDING, "path": "../report.json"}], {"update": "stops"}),
            "no evidence": ([{**FINDING, "evidence": " "}], {"update": "stops"}),
            "unknown severity": ([{**FINDING, "severity": "bad"}], {"update": "stops"}),
            "no object": (["text"], {}),
        }
        for name, (findings, phases) in cases.items():
            with self.subTest(name):
                done = self.score(findings, **phases)
                self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)


if __name__ == "__main__":
    unittest.main()
