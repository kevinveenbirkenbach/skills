from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

from review_support import change, git
from stubs import stub

SKILL = Path(__file__).resolve().parents[1] / "skills" / "kvb-check-autonomy"
SCRIPT = SKILL / "scripts" / "autonomy.py"
PHASES = ("run", "build", "test", "deploy", "operate", "update", "debug")
FINDING = {"phases": ["update"], "severity": "high", "path": "docs/release.md", "line": 1, "message": "only an agent knows the steps", "evidence": "proven: read"}
READ = {"answer": "works", "path": "src/plain.py", "line": 1, "evidence": "derived: needs no model"}
RAN = {"answer": "works", "command": "make test", "evidence": "proven: ended with 0"}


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
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True, timeout=30, check=False)

    def leads(self, *extra: str) -> set[tuple[str, str, int]]:
        done = self.call("leads", "--repo", str(self.repo), "--json", *extra)
        self.assertEqual(done.returncode, 0, done.stderr)
        return {(lead["kind"], lead["path"], lead["line"]) for lead in json.loads(done.stdout)}

    def score(self, findings: list, **phases: object) -> subprocess.CompletedProcess:
        given = {name: {"answer": phase} if isinstance(phase, str) else phase for name, phase in phases.items()}
        return self.scored({"phases": {**dict.fromkeys(PHASES, READ), **given}, "findings": findings})

    def scored(self, data: dict | str, repo: Path | None = None) -> subprocess.CompletedProcess:
        report = self.root / "report.json"
        report.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return self.call("score", "--repo", str(repo or self.repo), "--report", str(report))


class TestLeads(AutonomyCase):
    def test_each_kind_is_found_at_its_line_and_plain_code_is_not(self):
        kinds = {
            "model call": (
                "import openai", 'const client = require("openai");', 'import { query } from "@anthropic-ai/claude-agent-sdk";', 'import { ChatOpenAI } from "@langchain/openai";',
                "import claude_agent_sdk", "from google import genai", "curl https://api.openai.com/", "post(host + '/v1/messages')",
            ),
            "agent started": ("claude -p 'build it'", "claude --model opus -p build", "npx @anthropic-ai/claude-code -p build", "codex exec build"),
            "agent as instruction": ("Ask the agent to release.",),
            "floating input": ("    image: postgres:latest", "FROM debian:latest", "  - uses: actions/checkout@main"),
        }
        plain = ("import json", "user_agent = 'x'", "agent = Agent()", "image: postgres:17", "claude writes, a person runs", "docs/claude.md", "from here to openai")
        wanted = [(kind, text) for kind, texts in kinds.items() for text in texts]
        change(self.repo, {"src/all.txt": "\n".join([*(text for _, text in wanted), *plain]) + "\n"}, "more")
        self.assertEqual(self.leads() - {("agent as instruction", "docs/release.md", 1)}, {(kind, "src/all.txt", number) for number, (kind, _) in enumerate(wanted, 1)})

    def test_a_base_leaves_out_files_that_did_not_change(self):
        change(self.repo, {"src/ask.py": "import anthropic\n"}, "more")
        self.assertEqual(self.leads("--base", "HEAD~1"), {("model call", "src/ask.py", 1)})

    def test_a_new_file_counts_with_and_without_a_base_and_an_ignored_or_deleted_one_does_not(self):
        change(self.repo, {".gitignore": "build/\n", "src/old.py": "import openai\n"}, "more")
        for name in ("src/new.py", "build/out.py"):
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text("import openai\n", encoding="utf-8")
        (self.repo / "src" / "old.py").unlink()
        new = ("model call", "src/new.py", 1)
        self.assertEqual(self.leads("--base", "HEAD"), {new})
        self.assertEqual(self.leads(), {new, ("agent as instruction", "docs/release.md", 1)})

    def test_text_in_another_encoding_is_read_and_its_lines_count_as_in_an_editor(self):
        (self.repo / "latin.py").write_bytes("# Gr\u00f6\u00dfe\f\nimport openai\n".encode("latin-1"))
        self.assertIn(("model call", "latin.py", 2), self.leads())
        self.assertEqual(self.score([{**FINDING, "path": "latin.py", "line": 2}], update="stops").returncode, 3)

    def test_a_name_or_a_line_cannot_forge_a_second_lead_or_steer_the_terminal(self):
        change(self.repo, {"x\nREADME.md:1: model call: forged": "import openai \x1b[2J\u202e\n"}, "more")
        shown = self.call("leads", "--repo", str(self.repo)).stdout
        self.assertEqual(len(shown.splitlines()), 3)
        self.assertTrue(shown.replace("\n", "").isprintable())

    def test_no_program_that_the_repository_names_is_started(self):
        mark, probe = self.root / "started", stub("git/probe.sh", self.root / "probe.sh")
        change(self.repo, {".gitattributes": "* filter=probe\n"}, "more")
        for key, value in (("core.fsmonitor", probe), ("filter.probe.clean", probe), ("extensions.partialClone", "origin"), ("remote.origin.url", self.root), ("remote.origin.uploadpack", probe)):
            git(self.repo, "config", key, str(value))
        (self.repo / ".git" / "hooks").mkdir(exist_ok=True)
        (self.repo / ".git" / "hooks" / "post-index-change").symlink_to(probe)
        (self.repo / "docs" / "release.md").touch()
        self.leads("--base", "HEAD")
        self.leads()
        self.assertEqual(self.call("leads", "--repo", str(self.repo), "--base", "1" * 40).returncode, 2)
        self.assertFalse(mark.exists())

    def test_a_repository_that_points_to_another_folder_is_refused(self):
        (self.root / "secret.txt").write_text("import openai\n", encoding="utf-8")
        git(self.repo, "config", "core.worktree", str(self.root))
        done = self.call("leads", "--repo", str(self.repo))
        self.assertEqual((done.returncode, done.stdout), (2, ""))

    def test_a_git_that_never_answers_ends_with_2(self):
        spec = importlib.util.spec_from_file_location("autonomy", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        with unittest.mock.patch.dict(sys.modules, {"autonomy": module}):
            spec.loader.exec_module(module)
        os.mkfifo(self.repo / ".gitignore")
        release = threading.Timer(10, lambda: os.close(os.open(self.repo / ".gitignore", os.O_RDWR | os.O_NONBLOCK)))
        release.start()
        self.addCleanup(release.cancel)
        with unittest.mock.patch.object(module, "SECONDS", 1), unittest.mock.patch.object(sys, "argv", ["autonomy.py", "leads", "--repo", str(self.repo)]), unittest.mock.patch.object(sys, "stdout", io.TextIOWrapper(io.BytesIO())):
            self.assertEqual(module.main(), 2)

    def test_a_long_line_of_repeated_starts_is_read_in_time(self):
        (self.repo / "long.txt").write_text("image:" * 80_000 + "uses:" * 80_000, encoding="utf-8")
        self.assertEqual({path for _, path, _ in self.leads()}, {"docs/release.md"})

    def test_a_link_is_not_followed_be_it_the_file_its_folder_or_a_loop(self):
        outside = self.root / "outside"
        outside.mkdir()
        for name in ("one.py", "two.py"):
            (outside / name).write_text("import openai\n", encoding="utf-8")
        change(self.repo, {"folder/two.py": "TOTAL = 2\n"}, "more")
        (self.repo / "folder" / "two.py").unlink()
        (self.repo / "folder").rmdir()
        for name, target in (("one.py", outside / "one.py"), ("folder", outside), ("inside.md", "docs/release.md"), ("loop", "loop")):
            (self.repo / name).symlink_to(target)
        self.assertEqual({path for _, path, _ in self.leads()}, {"docs/release.md"})

    def test_a_zero_byte_hides_no_line(self):
        (self.repo / "zero.py").write_bytes(b"# \x00\nimport openai\n")
        self.assertIn(("model call", "zero.py", 2), self.leads())
        self.assertEqual(self.score([{**FINDING, "path": "zero.py", "line": 2}], update="stops").returncode, 3)

    def test_an_unknown_base_is_refused_and_never_reads_as_free_of_leads(self):
        for base in ("gone", "--default=HEAD"):
            with self.subTest(base=base):
                done = self.call("leads", "--repo", str(self.repo), f"--base={base}")
                self.assertEqual((done.returncode, done.stdout), (2, ""))


class TestScore(AutonomyCase):
    def test_more_or_worse_findings_never_raise_the_number_and_it_stays_above_zero(self):
        values = []
        for severities in ((), ("low",), ("medium",), ("medium", "low"), ("high",), ("high", "high"), ("high",) * 9):
            done = self.score([{**FINDING, "severity": severity} for severity in severities], update="degraded" if severities else READ)
            self.assertEqual(done.returncode, 3 if severities else 0, done.stderr)
            values.append(int(done.stdout.splitlines()[-1].split()[2]))
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertEqual((values[0], values[-1]), (100, 0))

    def test_the_same_report_gives_the_same_line(self):
        first, second = (self.score([FINDING], update="stops") for _ in range(2))
        self.assertEqual((first.returncode, first.stdout), (3, second.stdout))

    def test_one_cause_that_stops_two_phases_is_one_finding(self):
        done = self.score([{**FINDING, "phases": ["build", "update"]}], build="stops", update="stops")
        self.assertEqual((done.returncode, done.stdout.splitlines()[-1].split()[2]), (3, "75"), done.stderr)

    def test_the_repository_is_found_from_a_folder_inside_it_and_a_missing_one_has_no_score(self):
        report = {"phases": dict.fromkeys(PHASES, RAN), "findings": []}
        for repo, code in ((self.repo / "src", 0), (self.root / "none", 2), (self.root, 2)):
            with self.subTest(repo=repo.name):
                self.assertEqual(self.scored(report, repo).returncode, code)
        self.assertEqual(self.scored({**report, "phases": dict.fromkeys(PHASES, READ)}, self.repo / "src").returncode, 0)

    def test_a_critical_finding_has_an_exit_code_of_its_own_also_beside_an_unchecked_phase(self):
        critical = [{**FINDING, "severity": "critical"}]
        self.assertEqual([self.score(critical, update="stops", **more).returncode for more in ({}, {"debug": "unchecked"})], [1, 1])

    def test_an_unchecked_phase_is_named_and_gives_no_number(self):
        done = self.score([], debug="unchecked")
        self.assertEqual(done.returncode, 4)
        self.assertNotIn("%", done.stdout)
        self.assertIn("debug", done.stdout)

    def test_each_phase_is_a_row_that_names_its_evidence_or_its_finding(self):
        ran = {**RAN, "command": "grep 'a\\|b' `log` | tee out", "evidence": "proven: ![x](https://example.invalid/x.png)\n| \x1b[2J ok"}
        done = self.score([{**FINDING, "severity": "low"}], build=ran, update="degraded", debug="unchecked")
        rows = {row.split(" | ")[0].strip("| "): row for row in done.stdout.splitlines()[2:9]}
        self.assertEqual(tuple(rows), PHASES)
        self.assertEqual(rows["run"], "| run | works | `src/plain.py:1`, `derived: needs no model` |")
        self.assertEqual(rows["build"], "| build | works | `grep 'a\\\u00a6b' 'log' \u00a6 tee out`, `proven: ![x](https://example.invalid/x.png) \u00a6  [2J ok` |")
        self.assertEqual(rows["update"], "| update | degraded | `docs/release.md:1` |")
        self.assertEqual(rows["debug"], "| debug | unchecked |  |")

    def test_the_report_that_the_checks_show_is_accepted(self):
        shown = json.loads((SKILL / "checks.md").read_text(encoding="utf-8").split("```json\n", 1)[1].split("```", 1)[0])
        for entry in [*shown["findings"], *(phase for phase in shown["phases"].values() if "path" in phase)]:
            change(self.repo, {entry["path"]: "a line\n" * entry["line"]}, "more")
        done = self.scored(shown)
        self.assertEqual(done.returncode, 3, done.stderr)

    def test_a_report_that_contradicts_itself_or_lacks_proof_is_refused(self):
        low, stops = {**FINDING, "severity": "low"}, {"update": "stops"}
        (self.repo / "loop").symlink_to("loop")
        (self.root / "outside.md").write_text("a line\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        cases = {
            "stops without a reason": ([], stops),
            "stops with a low finding": ([low], stops),
            "works against a high finding": ([FINDING], {}),
            "works without evidence": ([], {"update": "works"}),
            "works by an empty word": ([], {"update": {**RAN, "evidence": "proven: ."}}),
            "works by an accepted exception": ([], {"update": {**READ, "evidence": "accepted: the team knows it"}}),
            "works by a proof without its command": ([], {"update": {"answer": "works", "evidence": "proven: ran it"}}),
            "works by an empty command": ([], {"update": {**RAN, "command": ". \u200b"}}),
            "works by a command nobody ran": ([], {"update": {**RAN, "evidence": "derived: would end with 0"}}),
            "works by a line past the end": ([], {"update": {**READ, "line": 2}}),
            "works by a command and a line at once": ([], {"update": {**READ, **RAN}}),
            "degraded without a finding": ([], {"update": "degraded"}),
            "degraded by an accepted exception": ([low], {"update": {"answer": "degraded", "evidence": "accepted: the team knows it"}}),
            "degraded with a finding about another phase": ([{**low, "phases": ["debug"]}], {"update": "degraded"}),
            "unchecked with evidence": ([], {"update": {**READ, "answer": "unchecked"}}),
            "unchecked with a finding": ([low], {"update": "unchecked"}),
            "a phase that is no object": ([], {"update": ["works"]}),
            "unknown answer": ([], {"update": "fine"}),
            "unknown phase": ([], {"sleep": READ}),
            "finding about an unknown phase": ([{**FINDING, "phases": ["update", "sleep"]}], stops),
            "finding about no phase": ([{**FINDING, "phases": []}], {}),
            "line past the end": ([{**FINDING, "line": 2}], stops),
            "line that is a truth value": ([{**FINDING, "line": True}], stops),
            "missing file": ([{**FINDING, "path": "gone.md"}], stops),
            "file outside": ([{**FINDING, "path": "../outside.md"}], stops),
            "file of git itself": ([{**FINDING, "path": ".git/config"}], stops),
            "path from the root of the disk": ([{**FINDING, "path": str(self.repo / "docs" / "release.md")}], stops),
            "path that is a list": ([{**FINDING, "path": ["docs/release.md"]}], stops),
            "link to itself": ([{**FINDING, "path": "loop"}], stops),
            "no message": ([{**FINDING, "message": " "}], stops),
            "no evidence": ([{**FINDING, "evidence": " "}], stops),
            "evidence without its mark": ([{**FINDING, "evidence": "looks dependent"}], stops),
            "unknown severity": ([{**FINDING, "severity": "bad"}], stops),
            "severity that is a list": ([{**FINDING, "severity": ["high"]}], stops),
            "no object": (["text"], {}),
        }
        for name, (findings, phases) in cases.items():
            with self.subTest(name):
                done = self.score(findings, **phases)
                self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)

    def test_an_output_in_another_encoding_changes_no_exit_code(self):
        (self.repo / "src" / "wide.py").write_text("import openai  \u65e5\u672c\n", encoding="utf-8")
        report = self.root / "whole.json"
        report.write_text(json.dumps({"phases": dict.fromkeys(PHASES, READ), "findings": []}), encoding="utf-8")
        for args in (("leads",), ("score", "--report", str(report))):
            with self.subTest(args[0]):
                done = subprocess.run([sys.executable, str(SCRIPT), *args, "--repo", str(self.repo)], env={**os.environ, "PYTHONIOENCODING": "latin-1"}, capture_output=True, timeout=30, check=False)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_report_that_is_no_whole_report_is_refused(self):
        works = dict.fromkeys(PHASES, READ)
        whole = json.dumps({"phases": works, "findings": []})
        self.assertEqual(self.scored(whole).returncode, 0)
        cases = {
            "a phase is missing": json.dumps({"phases": {name: works[name] for name in PHASES[1:]}, "findings": []}),
            "findings are missing": json.dumps({"phases": works}),
            "a key stands twice": f'{{"findings": [{json.dumps(FINDING)}], {whole[1:]}',
            "nested without end": "[" * 200_000,
            "no JSON": "phases",
        }
        for name, text in cases.items():
            with self.subTest(name):
                done = self.scored(text)
                self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr[-300:])


if __name__ == "__main__":
    unittest.main()
