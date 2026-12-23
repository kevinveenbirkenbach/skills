from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cloud_skills import realset

AGENTS = "kvb-agent-optimize/scripts/agents.py"
TRANSCEND = "kvb-transcend/scripts/transcend.py"


class CloudCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.installed = realset.install(Path(tmp.name))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home, self.repo, self.scratch = self.base / "home", self.base / "repo", self.base / "scratch"
        for folder in (self.home, self.repo, self.scratch):
            folder.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True, timeout=60)

    def run_script(self, relative: str, *args: str) -> subprocess.CompletedProcess:
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true"}
        return subprocess.run([sys.executable, str(self.installed / relative), *args], cwd=self.repo, env=env,
                              capture_output=True, text=True, check=False, timeout=60)

    def assert_left_nothing(self):
        self.assertEqual(list(self.home.iterdir()), [])


class TestAgents(CloudCase):
    def test_the_report_judges_the_instructions_without_an_index(self):
        (self.repo / "AGENTS.md").write_text("Run the tests. [a](docs/a.md)\n", encoding="utf-8")
        (self.repo / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
        done = self.run_script(AGENTS, "--repo", str(self.repo))
        self.assertEqual(done.returncode, 0, done.stderr)
        states = dict(line.split("\t")[:2] for line in done.stdout.splitlines())
        self.assertEqual([states.pop(row) for row in ("AGENTS.md", "CLAUDE.md", "links")], ["ok", "drift", "drift"])
        self.assertIn(states.pop("index-binary"), ("ok", "missing"))
        self.assertEqual(set(states.values()), {"missing"})
        self.assert_left_nothing()


class TestTranscend(CloudCase):
    def scan(self) -> list[tuple[str, str, str]]:
        none = self.base / "none"
        (none / "skills").mkdir(parents=True, exist_ok=True)
        (none / "skills-lock.json").write_text("{}", encoding="utf-8")
        done = self.run_script(TRANSCEND, "scan", "--state", str(self.scratch / "transcend.json"), "--session-dir", str(self.scratch),
                               "--peers-root", str(none), "--home", str(none), "--skills-repo", str(none), "--json")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return [(row["source"], row["kind"], row["path"]) for row in json.loads(done.stdout)]

    def test_the_own_scratchpad_is_scanned_and_a_marked_script_is_not_offered_again(self):
        probe = self.scratch / "probe.py"
        probe.write_text("print(1)\n", encoding="utf-8")
        self.assertEqual(self.scan(), [("own", "script", str(probe))])
        marked = self.run_script(TRANSCEND, "mark", "--state", str(self.scratch / "transcend.json"), str(probe), "carried")
        self.assertEqual(marked.returncode, 0, marked.stderr)
        self.assertEqual(self.scan(), [])
        self.assert_left_nothing()


if __name__ == "__main__":
    unittest.main()
