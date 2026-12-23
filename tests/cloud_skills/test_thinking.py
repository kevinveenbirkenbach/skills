"""Run every script of the nine thinking skills as a cloud session does: installed by cloud/install.py, an empty HOME, stand-ins for the laptop's scripts."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILLS = (
    "kvb-agent-optimize",
    "kvb-optimize",
    "kvb-skill-auto",
    "kvb-skill-compile",
    "kvb-skill-essence",
    "kvb-skill-transcend",
    "kvb-skill-tune",
    "kvb-think-choice",
    "kvb-transcend",
)
STAND_INS = ("kvb-org-queue/scripts/queue.py", "kvb-org-operator/scripts/operator.py", "kvb-org-organize/scripts/watch.py")
STAND_IN = """import os, sys
with open(os.environ["STAND_IN_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(sys.argv) + "\\n")
print("memory=ok")
"""
GRAPH = "kvb-agent-optimize/scripts/graph.py"
AGENTS = "kvb-agent-optimize/scripts/agents.py"
TRANSCEND = "kvb-transcend/scripts/transcend.py"


class CloudCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for name in SKILLS:
            shutil.copytree(REPO_ROOT / "skills" / name, base / "skills" / name, ignore=shutil.ignore_patterns("__pycache__"))
        (base / "cloud.json").write_text('{"third_party": [], "exclude": []}', encoding="utf-8")
        argv = [sys.executable, "-I", str(REPO_ROOT / "cloud" / "install.py"), "--skills", str(base / "skills"), "--third", str(base),
                "--config", str(base / "cloud.json"), "--contract", str(REPO_ROOT / "cloud" / "CLAUDE.md"), "--home", str(base / "installed")]
        cls.setup = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=60)
        cls.installed = base / "installed" / ".claude" / "skills"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home, self.repo, self.scratch = self.base / "home", self.base / "repo", self.base / "scratch"
        for folder in (self.home, self.repo, self.scratch):
            folder.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True, timeout=60)
        self.called = self.base / "called.log"
        for relative in STAND_INS:
            script = self.base / "laptop" / relative
            script.parent.mkdir(parents=True)
            script.write_text(STAND_IN, encoding="utf-8")

    def run_script(self, relative: str, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true",
               "KVB_CODE_GRAPH_SKILLS": str(self.base / "laptop"), "STAND_IN_LOG": str(self.called)}
        return subprocess.run([sys.executable, str(self.installed / relative), *args], cwd=self.repo, env=env, input=stdin,
                              capture_output=True, text=True, check=False, timeout=60)

    def assert_left_nothing(self):
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertFalse(self.called.exists(), "a stand-in of the laptop was called")


class TestInstall(CloudCase):
    def test_all_nine_skills_reach_a_cloud_session(self):
        self.assertEqual(self.setup.returncode, 0, self.setup.stderr)
        self.assertEqual(sorted(path.name for path in self.installed.iterdir()), sorted(SKILLS))

    def test_these_tests_run_every_script_of_the_nine_skills(self):
        found = {path.relative_to(REPO_ROOT / "skills").as_posix() for name in SKILLS for path in (REPO_ROOT / "skills" / name / "scripts").glob("*.*")}
        self.assertEqual(found, {GRAPH, AGENTS, TRANSCEND})


class TestGraph(CloudCase):
    def test_the_hook_stays_silent_and_asks_nobody(self):
        event = {"session_id": "s1", "cwd": str(self.repo), "tool_input": {"file_path": str(self.repo / "a.py")}}
        done = self.run_script(GRAPH, "hook", stdin=json.dumps(event))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assert_left_nothing()

    def test_every_other_command_says_there_is_no_index_and_ends_at_once(self):
        for args in (("index", "--root", str(self.repo)), ("enqueue", "--root", str(self.repo), "--task", "t", "--session", "s1"),
                     ("supervise", "--rounds", "1", "--pause", "0")):
            with self.subTest(command=args[0]):
                done = self.run_script(GRAPH, *args)
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertEqual(done.stderr, "graph: no index in a cloud session: search and read instead\n")
                self.assert_left_nothing()


class TestAgents(CloudCase):
    def test_the_report_judges_the_instructions_and_asks_for_no_index(self):
        (self.repo / "AGENTS.md").write_text("Run the tests. [a](docs/a.md)\n", encoding="utf-8")
        (self.repo / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
        done = self.run_script(AGENTS, "--repo", str(self.repo))
        self.assertEqual(done.returncode, 0, done.stderr)
        states = [tuple(line.split("\t")[:2]) for line in done.stdout.splitlines()]
        self.assertEqual(states, [("AGENTS.md", "ok"), ("CLAUDE.md", "drift"), ("links", "drift"), ("index", "cloud")])


class TestTranscend(CloudCase):
    def scan(self) -> list[dict]:
        done = self.run_script(TRANSCEND, "scan", "--state", str(self.scratch / "transcend.json"), "--session-dir", str(self.scratch), "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_own_scratchpad_alone_is_scanned_and_a_marked_script_is_not_offered_again(self):
        probe = self.scratch / "probe.py"
        probe.write_text("print(1)\n", encoding="utf-8")
        self.assertEqual([(row["source"], row["kind"], row["path"]) for row in self.scan()], [("own", "script", str(probe))])
        marked = self.run_script(TRANSCEND, "mark", "--state", str(self.scratch / "transcend.json"), str(probe), "carried")
        self.assertEqual(marked.returncode, 0, marked.stderr)
        self.assertEqual(self.scan(), [])
        self.assertEqual(list(self.home.iterdir()), [])

    def test_a_scan_that_would_find_nothing_by_mistake_is_refused(self):
        state = ("--state", str(self.scratch / "transcend.json"))
        for args, message in (((*state, "--session-dir", str(self.base / "gone")), "is not a directory"),
                              ((*state, "--session-dir", str(self.scratch), "--home", str(self.home)), "--home needs --skills-repo")):
            with self.subTest(message=message):
                done = self.run_script(TRANSCEND, "scan", *args)
                self.assertEqual(done.returncode, 2)
                self.assertIn(message, done.stderr)


if __name__ == "__main__":
    unittest.main()
