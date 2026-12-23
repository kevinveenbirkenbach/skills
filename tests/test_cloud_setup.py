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
CLOUD = REPO_ROOT / "cloud"
AUTHOR = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@localhost", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@localhost", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
OFFLINE = {"PIP_INDEX_URL": "http://127.0.0.1:9", "PIP_RETRIES": "0"}
WHO = ("account-2", "a-robot", "42")


class CloudCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.bin, self.home = self.base / "bin", self.base / "home"
        self.home.mkdir()

    def run_with(self, argv: list[str], **extra: str) -> subprocess.CompletedProcess:
        env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "HOME": str(self.home), "TMPDIR": str(self.base), **extra}
        return subprocess.run(argv, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False, timeout=300)


class TestSetupText(CloudCase):
    """The text loads one commit and starts nothing when a file differs."""

    def setUp(self):
        super().setUp()
        self.repo = self.base / "repo"
        (self.repo / "cloud").mkdir(parents=True)
        (self.repo / "cloud" / "setup.sh").write_bytes((CLOUD / "setup.sh").read_bytes())
        (self.repo / "cloud" / "ready.py").write_text("import sys\nprint('ready', *sys.argv[1:])\n", encoding="utf-8")
        (self.repo / "a file.md").write_text("one\n", encoding="utf-8")
        (self.repo / "link").symlink_to("a file.md")
        self.git("init", "--quiet")
        self.commit = self.committed()
        stub("cloud/curl.sh", self.bin / "curl")

    def git(self, *args: str) -> str:
        done = subprocess.run(["git", *args], cwd=self.repo, env={**os.environ, **AUTHOR}, capture_output=True, text=True, check=True, timeout=60)
        return done.stdout.strip()

    def committed(self) -> str:
        self.git("add", "--all")
        self.git("commit", "--quiet", "--message", "x")
        return self.git("rev-parse", "HEAD")

    def text(self, *args: str) -> subprocess.CompletedProcess:
        return self.run_with(["bash", str(self.repo / "cloud" / "setup.sh"), *args])

    def loaded(self, text: str, commit: str) -> subprocess.CompletedProcess:
        """Args:
            text: the setup text.
            commit: the one whose files GitHub hands out.
        """
        archive = self.base / "archive.tgz"
        self.git("archive", "--format=tar.gz", f"--prefix=skills-{commit}/", "--output", str(archive), commit)
        return self.run_with(["bash", "-c", text], ARCHIVE=str(archive))

    def test_the_text_of_a_commit_hands_its_files_over(self):
        made = self.text(self.commit, *WHO)
        self.assertEqual(made.returncode, 0, made.stderr)
        done = self.loaded(made.stdout, self.commit)
        self.assertEqual((done.returncode, done.stdout), (0, f"ready {self.commit} {' '.join(WHO)}\n"), done.stderr)
        self.assertIn(self.commit, (self.base / "curl.asked").read_text(encoding="utf-8"))

    def test_one_difference_stops_the_text_before_anything_is_installed(self):
        text = self.text(self.commit, *WHO).stdout
        changes = {
            "a byte": lambda: (self.repo / "a file.md").write_text("onf\n", encoding="utf-8"),
            "a new file": lambda: (self.repo / "more.md").write_text("", encoding="utf-8"),
            "a new name": lambda: (self.repo / "a file.md").rename(self.repo / "b file.md"),
            "a link": lambda: ((self.repo / "link").unlink(), (self.repo / "link").symlink_to("cloud")),
        }
        for name, change in changes.items():
            with self.subTest(differs=name):
                change()
                done = self.loaded(text, self.committed())
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertIn("nothing is installed", done.stderr)
                self.git("reset", "--quiet", "--hard", self.commit)

    def test_whatever_can_move_or_says_too_much_is_refused(self):
        self.git("tag", "v1.2.3")
        good = (self.commit, *WHO)
        wrong = ((0, "main"), (0, "v1.2.3"), (0, self.commit[:12]), (0, ""), (1, "someone@localhost"), (1, "account-0"), (2, "a b"), (3, "me"))
        for place, value in wrong:
            with self.subTest(value=value):
                refused = self.text(*(value if index == place else kept for index, kept in enumerate(good)))
                self.assertEqual((refused.returncode, refused.stdout), (2, ""))


class TestReady(CloudCase):
    """The helper runs from the real tree, without network."""

    def ready(self) -> subprocess.CompletedProcess:
        return self.run_with([sys.executable, "-I", str(CLOUD / "ready.py"), "0" * 40, *WHO], **OFFLINE)

    def setUp(self):
        super().setUp()
        for name in ("uv", "npm"):
            stub("exit/1.sh", self.bin / name)
        self.settings = self.home / ".claude" / "settings.json"
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"model": "x", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "theirs"}]}]}}), encoding="utf-8")

    def test_the_machine_holds_skills_rules_tool_and_hooks_also_without_the_programs(self):
        for _ in range(2):
            done = self.ready()
            self.assertEqual(done.returncode, 0, done.stderr)
        skills = {path.name for path in (self.home / ".claude" / "skills").iterdir()}
        self.assertLessEqual({"kvb-code-review", "kvb-check-security", "kvb-code-clean", "kvb-check-legal", "kvb-create-requirement"}, skills)
        self.assertFalse({"caveman", "ponytail"} & skills)
        self.assertEqual((self.home / ".claude" / "CLAUDE.md").read_bytes(), (CLOUD / "CLAUDE.md").read_bytes())
        self.assertEqual(done.stderr.count("setup: not installed"), 4)
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        tool = str(self.home / ".local" / "share" / "cloud-agent" / "cloud" / "agent" / "cloud-agent")
        commands = {event: [hook["command"] for group in groups for hook in group["hooks"]] for event, groups in settings["hooks"].items()}
        self.assertEqual((settings["model"], commands), ("x", {"Stop": ["theirs", f"{tool} hook"], "PostToolUse": [f"{tool} hook"]}))

    def test_the_tool_finds_its_settings(self):
        self.assertEqual(self.ready().returncode, 0)
        asked = f"import sys; sys.path.insert(0, {str(CLOUD / 'agent')!r}); import json, memory; print(json.dumps(memory.settings()))"
        found = json.loads(self.run_with([sys.executable, "-c", asked]).stdout)
        self.assertEqual((found["operator_id"], found["cloud_login"], found["account"], found["setup"]), (42, "a-robot", "account-2", "0" * 40))
        self.assertFalse(found.get("trust_shared_login"))
        with_folder = json.loads(self.run_with([sys.executable, "-c", asked], CLOUD_AGENT_UPLOAD="https://files.example.org/in/").stdout)
        self.assertEqual((found["upload"], with_folder["upload"]), ("", "https://files.example.org/in/"))
        helped = self.run_with([str(self.home / ".local" / "bin" / "cloud-agent"), "--help"])
        self.assertEqual(helped.returncode, 0, helped.stderr)


if __name__ == "__main__":
    unittest.main()
