from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from stubs import STUBS, stub

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL = REPO_ROOT / "cloud" / "install.py"
CONTRACT = REPO_ROOT / "cloud" / "CLAUDE.md"
SETUP = REPO_ROOT / "cloud" / "setup.sh"
BLOCK = "---\nname: {name}\ndescription: >\n  fixture\nmetadata:\n  cloud: true\n---\n"
FLOW = "---\nname: {name}\ndescription: fixture\nmetadata: {{cloud: true}}\n---\n"
PLAIN = "---\nname: {name}\ndescription: fixture\n---\n"
FALSE = "---\nname: {name}\ndescription: >\n  cloud: true\nmetadata:\n  cloud: false\n---\n"
HINTED = "---\nname: {name}\ndescription: fixture\nargument-hint: x\n---\n"
HOST = re.compile(r"/home/|\.local/state|agents-shared")
REFUSALS = (
    ("scripts/a.py", "QUEUE = 'queue.py'\n", "queue.py"),
    ("scripts/a.py", "RADIO = 'radio.py'\n", "radio.py"),
    ("notes.md", "Run operator.py add.\n", "operator.py"),
    ("notes.md", "Run approval.py request.\n", "approval.py"),
    ("notes.md", "Call mcp__kvb-orchestrator__decision_request.\n", "hub MCP server"),
    (".mcp.json", "{}\n", "MCP server"),
    ("hooks.json", "{}\n", "hook"),
    ("hooks/pre.py", "print(1)\n", "hook"),
    ("notes.md", "Context: !`date`\n", "! line"),
    ("scripts/a.py", "import urllib.request\n", "network"),
    ("notes.md", "See /home/someone/x.\n", "host path"),
    ("notes.md", "Write ~/.local/state/x.\n", "host path"),
    ("notes.md", "Read agents-shared/x.\n", "host path"),
)


def skill(root: Path, name: str, head: str, files: dict[str, str]) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(head.format(name=name), encoding="utf-8")
    for relative, text in files.items():
        (folder / relative).parent.mkdir(parents=True, exist_ok=True)
        (folder / relative).write_text(text, encoding="utf-8")
    return folder


class InstallCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.skills, self.third, self.home = self.base / "skills", self.base / "third", self.base / "home"
        self.config = self.base / "cloud.json"
        self.carry: list[str] = []

    def install(self, names: list[str], exclude: list[str], allow: dict[str, list[str]]) -> subprocess.CompletedProcess:
        self.config.write_text(json.dumps({"third_party": names, "exclude": exclude, "carry": self.carry, "allow": allow}), encoding="utf-8")
        argv = [sys.executable, "-I", str(INSTALL), "--skills", str(self.skills), "--third", str(self.third), "--config", str(self.config),
                "--contract", str(CONTRACT), "--home", str(self.home)]
        return subprocess.run(argv, capture_output=True, text=True, check=False, timeout=60)

    def installed(self) -> set[str]:
        target = self.home / ".claude" / "skills"
        return {path.name for path in target.iterdir()} if target.is_dir() else set()


class TestSelection(InstallCase):
    def test_only_tagged_skills_and_the_listed_third_party_ones_install_without_the_excluded_files(self):
        skill(self.skills, "a", BLOCK, {"scripts/tool.py": "print(1)\n", "scripts/host.py": "print(2)\n"})
        skill(self.skills, "b", FLOW, {})
        skill(self.skills, "c", PLAIN, {})
        skill(self.skills, "d", FALSE, {})
        skill(self.third, "caveman", HINTED, {})
        skill(self.third, "megacave", PLAIN, {})
        done = self.install(["caveman"], ["a/scripts/host.py"], {})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.installed(), {"a", "b", "caveman"})
        target = self.home / ".claude" / "skills" / "a" / "scripts"
        self.assertEqual(sorted(path.name for path in target.iterdir()), ["tool.py"])
        self.assertEqual((self.home / ".claude" / "CLAUDE.md").read_bytes(), CONTRACT.read_bytes())

    def test_a_missing_listed_skill_or_an_exclusion_matching_no_file_exits_2_and_installs_nothing(self):
        skill(self.skills, "a", BLOCK, {})
        skill(self.third, "caveman", PLAIN, {})
        for names, exclude, message in ((["ponytail"], [], "ponytail, missing"), (["caveman"], ["a/scripts/gone.py"], "a/scripts/gone.py, which")):
            with self.subTest(message=message):
                done = self.install(names, exclude, {})
                self.assertEqual(done.returncode, 2)
                self.assertIn(message, done.stderr)
                self.assertFalse((self.home / ".claude").exists())


    def test_a_carried_file_comes_without_its_skill(self):
        skill(self.skills, "a", BLOCK, {})
        skill(self.skills, "c", PLAIN, {"scripts/tool.py": "print(1)\n", "scripts/host.py": "print(2)\n"})
        self.carry = ["c/scripts/tool.py"]
        done = self.install([], [], {})
        self.assertEqual((done.returncode, self.installed()), (0, {"a", "c"}), done.stderr)
        self.assertEqual([path.name for path in (self.home / ".claude" / "skills" / "c").rglob("*") if path.is_file()], ["tool.py"])

    def test_a_carried_file_that_is_missing_or_makes_a_skill_stops_the_installer(self):
        skill(self.skills, "a", BLOCK, {"scripts/tool.py": "print(1)\n"})
        skill(self.skills, "c", PLAIN, {})
        for name in ("c/scripts/gone.py", "c/SKILL.md", "a/scripts/tool.py"):
            with self.subTest(carries=name):
                self.carry = [name]
                done = self.install([], [], {})
                self.assertEqual((done.returncode, self.installed()), (2, set()))
                self.assertIn(name, done.stderr)


class TestRefusals(InstallCase):
    def test_each_rule_refuses_its_skill_by_name_and_installs_nothing(self):
        for relative, text, rule in REFUSALS:
            with self.subTest(rule=rule, file=relative):
                shutil.rmtree(self.skills, ignore_errors=True)
                skill(self.skills, "a", BLOCK, {relative: text})
                done = self.install([], [], {})
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn(f"refused a: {rule} in {relative}", done.stderr)
                self.assertFalse((self.home / ".claude").exists())

    def test_a_first_party_key_outside_the_upload_safe_set_and_a_listed_third_party_finding_are_refused(self):
        skill(self.skills, "a", "---\nname: a\ndescription: x\nhooks: x\nmetadata:\n  cloud: true\n---\n", {})
        skill(self.third, "caveman", PLAIN, {"scripts/q.py": "QUEUE = 'queue.py'\n"})
        done = self.install(["caveman"], [], {})
        self.assertEqual(done.returncode, 1)
        self.assertIn("refused a: frontmatter key hooks in SKILL.md", done.stderr)
        self.assertIn("refused caveman: queue.py in scripts/q.py", done.stderr)

    def test_a_carried_file_keeps_the_rules(self):
        skill(self.skills, "a", BLOCK, {})
        skill(self.skills, "c", PLAIN, {"scripts/tool.py": "QUEUE = 'queue.py'\n"})
        self.carry = ["c/scripts/tool.py"]
        done = self.install([], [], {})
        self.assertEqual((done.returncode, self.installed()), (1, set()))
        self.assertIn("refused c: queue.py in scripts/tool.py", done.stderr)

    def test_an_allowance_frees_one_rule_in_one_file_and_nothing_else(self):
        text = "Run queue.py or radio.py.\n"
        skill(self.skills, "a", BLOCK, {"notes.md": text, "more.md": text})
        done = self.install([], [], {"a/notes.md": ["queue.py"]})
        self.assertEqual((done.returncode, self.installed()), (1, set()))
        self.assertEqual(sorted(done.stderr.splitlines()), [f"cloud: refused a: {rule}" for rule in ("queue.py in more.md", "radio.py in more.md", "radio.py in notes.md")])
        done = self.install([], [], {name: ["queue.py", "radio.py"] for name in ("a/notes.md", "a/more.md")})
        self.assertEqual((done.returncode, self.installed()), (0, {"a"}), done.stderr)

    def test_an_allowance_nothing_needs_stops_the_installer(self):
        skill(self.skills, "a", BLOCK, {"notes.md": "Run queue.py.\n"})
        for name, rule in (("a/notes.md", "radio.py"), ("a/gone.md", "queue.py"), ("b/notes.md", "queue.py")):
            with self.subTest(file=name, rule=rule):
                done = self.install([], [], {"a/notes.md": ["queue.py"], name: ["queue.py", rule]})
                self.assertEqual((done.returncode, self.installed()), (2, set()))
                self.assertIn(f"{rule} in {name}", done.stderr)


class TestSetupLine(unittest.TestCase):
    def test_the_setup_line_pins_a_release_tag_and_refuses_every_other_ref(self):
        done = subprocess.run(["bash", str(SETUP), "v1.2.3"], capture_output=True, text=True, check=False, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(" --branch v1.2.3 ", done.stdout)
        for ref in ("main", "v1.2", "v1.2.3-rc1", "refs/tags/v1.2.3", ""):
            with self.subTest(ref=ref):
                refused = subprocess.run(["bash", str(SETUP), ref], capture_output=True, text=True, check=False, timeout=60)
                self.assertEqual((refused.returncode, refused.stdout), (2, ""))


class TestMakeCloud(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo, self.lane, self.home = self.base / "repo", self.base / "lane", self.base / "home"
        ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
        for part in ("cloud", "skills"):
            shutil.copytree(REPO_ROOT / part, self.repo / part, ignore=ignore)
        shutil.copy(REPO_ROOT / "Makefile", self.repo / "Makefile")
        stub("cloud/npx.sh", self.base / "bin" / "npx")
        self.lane.mkdir()
        self.home.mkdir()

    def make_cloud(self, setup_exit: str) -> subprocess.CompletedProcess:
        env = {"PATH": f"{self.base / 'bin'}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home), "SETUP_EXIT": setup_exit}
        return subprocess.run(["make", "--no-print-directory", "-C", str(self.repo), "cloud", f"REPO={self.lane}"], env=env, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, check=False, timeout=300)

    def test_make_cloud_installs_the_set_and_the_contract_then_runs_the_repositorys_agent_setup(self):
        shutil.copy(STUBS / "cloud" / "agent-setup.mk", self.lane / "Makefile")
        done = self.make_cloud("0")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue((self.lane / "agent-setup.ran").is_file())
        skills = self.home / ".claude" / "skills"
        names = {path.name for path in skills.iterdir()}
        self.assertLessEqual({"caveman", "ponytail", "kvb-check-score"}, names)
        self.assertFalse({"megacave", "kvb-org-queue", "kvb-org-radio"} & names)
        self.assertEqual((self.home / ".claude" / "CLAUDE.md").read_bytes(), CONTRACT.read_bytes())
        allowed = {name for name, rules in json.loads((REPO_ROOT / "cloud" / "cloud.json").read_text(encoding="utf-8"))["allow"].items() if "host path" in rules}
        named = {path.relative_to(skills).as_posix() for path in skills.rglob("*") if path.is_file() and HOST.search(path.read_text(encoding="utf-8", errors="replace"))}
        self.assertEqual(named, allowed)

    def test_a_failing_agent_setup_fails_make_cloud(self):
        shutil.copy(STUBS / "cloud" / "agent-setup.mk", self.lane / "Makefile")
        done = self.make_cloud("3")
        self.assertNotEqual(done.returncode, 0)
        self.assertTrue((self.lane / "agent-setup.ran").is_file())

    def test_a_repository_without_agent_setup_is_skipped_with_a_message(self):
        done = self.make_cloud("0")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("has no agent-setup target; skipped", done.stdout)


if __name__ == "__main__":
    unittest.main()
