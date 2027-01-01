from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from _cloud_setup import WHO, committed, git
from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
CLOUD = REPO_ROOT / "cloud"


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
        git(self.repo, "init", "--quiet")
        self.commit = committed(self.repo)
        stub("cloud/curl.sh", self.bin / "curl")

    def text(self, *args: str) -> subprocess.CompletedProcess:
        return self.run_with(["bash", str(self.repo / "cloud" / "setup.sh"), *args])

    def loaded(self, text: str, commit: str) -> subprocess.CompletedProcess:
        """Args:
            text: the setup text.
            commit: the one whose files GitHub hands out.
        """
        archive = self.base / "archive.tgz"
        git(self.repo, "archive", "--format=tar.gz", f"--prefix=skills-{commit}/", "--output", str(archive), commit)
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
                done = self.loaded(text, committed(self.repo))
                self.assertEqual((done.returncode, done.stdout), (0, ""))
                self.assertIn("nothing is installed", done.stderr)
                self.assertEqual(json.loads((self.home / ".cloud-ready.json").read_text(encoding="utf-8"))["state"], "nothing")
                git(self.repo, "reset", "--quiet", "--hard", self.commit)

    def test_whatever_can_move_or_says_too_much_is_refused(self):
        git(self.repo, "tag", "v1.2.3")
        good = (self.commit, *WHO)
        wrong = ((0, "main"), (0, "v1.2.3"), (0, self.commit[:12]), (0, ""), (1, "someone@localhost"), (1, "account-0"), (2, "a b"), (3, "me"))
        for place, value in wrong:
            with self.subTest(value=value):
                refused = self.text(*(value if index == place else kept for index, kept in enumerate(good)))
                self.assertEqual((refused.returncode, refused.stdout), (2, ""))


if __name__ == "__main__":
    unittest.main()
