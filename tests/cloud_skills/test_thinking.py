from __future__ import annotations

import json
import re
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
        exclude = json.loads((REPO_ROOT / "cloud" / "cloud.json").read_text(encoding="utf-8"))["exclude"]
        config = {"network": [], "third_party": [], "exclude": [path for path in exclude if path.split("/")[0] in SKILLS]}
        (base / "cloud.json").write_text(json.dumps(config), encoding="utf-8")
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

    def run_script(self, relative: str, *args: str) -> subprocess.CompletedProcess:
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(self.home), "CLAUDE_CODE_REMOTE": "true"}
        return subprocess.run([sys.executable, str(self.installed / relative), *args], cwd=self.repo, env=env,
                              capture_output=True, text=True, check=False, timeout=60)

    def assert_left_nothing(self):
        self.assertEqual(list(self.home.iterdir()), [])


class TestInstall(CloudCase):
    def test_all_nine_skills_reach_a_cloud_session(self):
        self.assertEqual(self.setup.returncode, 0, self.setup.stderr)
        self.assertEqual(sorted(path.name for path in self.installed.iterdir()), sorted(SKILLS))

    def test_the_code_index_stays_on_the_laptop(self):
        self.assertTrue((self.installed / AGENTS).is_file())
        self.assertFalse((self.installed / GRAPH).exists())

    def test_every_file_a_skill_sends_the_agent_to_is_installed(self):
        for skill in self.installed.iterdir():
            named = re.findall(r"\$\{CLAUDE_SKILL_DIR\}/(\w[\w./-]*\w)[`\s]", (skill / "SKILL.md").read_text(encoding="utf-8"))
            with self.subTest(skill=skill.name):
                self.assertIn("cloud.md", named)
                self.assertEqual([path for path in named if not (skill / path).exists()], [])


class TestAgents(CloudCase):
    def test_the_report_judges_the_instructions_without_an_index(self):
        (self.repo / "AGENTS.md").write_text("Run the tests. [a](docs/a.md)\n", encoding="utf-8")
        (self.repo / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
        done = self.run_script(AGENTS, "--repo", str(self.repo))
        self.assertEqual(done.returncode, 0, done.stderr)
        states = dict(line.split("\t")[:2] for line in done.stdout.splitlines())
        self.assertEqual([states.pop(row) for row in ("AGENTS.md", "CLAUDE.md", "links")], ["ok", "drift", "drift"])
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
