from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
OPERATOR = REPO_ROOT / "skills" / "kvb-org-operator" / "scripts" / "operator.py"
OPERATOR_SPEC = importlib.util.spec_from_file_location("kvb_operator_for_needs_you", OPERATOR)
operator_script = importlib.util.module_from_spec(OPERATOR_SPEC)
OPERATOR_SPEC.loader.exec_module(operator_script)
BEFORE_277 = re.compile(r"(?<![\w.-])(?:sudo|gpg2?)(?![\w./-])|(?<![\w-])(?:--ask-become-pass|-[A-Za-z]*K[A-Za-z]*)(?![\w-])")
PROMPTING = (
    "gh auth login", "gh auth refresh --hostname github.com", "ssh-keygen -t ed25519", "passwd", "/usr/bin/passwd kevin", "git credential fill",
    "ansible-playbook site.yml -K", "ansible-playbook site.yml --ask-become-pass", "sudo make install", "gpg --sign notes.txt",
)
LOOK_ALIKES = ("gh auth status", "grep root /etc/passwd", "git config credential.helper store")


class TestPrompted(unittest.TestCase):
    def test_every_listed_command_needs_the_terminal_and_no_look_alike_does(self):
        for command in PROMPTING:
            with self.subTest(command=command):
                self.assertTrue(operator_script.needs_terminal(command))
        for command in (*LOOK_ALIKES, "gh pr view 1"):
            with self.subTest(command=command):
                self.assertFalse(operator_script.needs_terminal(command))

    def test_negative_control_the_pattern_before_277_misses_gh_auth_refresh(self):
        self.assertIsNone(BEFORE_277.search("gh auth refresh --hostname github.com"))
        self.assertIsNotNone(operator_script.PROMPTED.search("gh auth refresh --hostname github.com"))


class TestOperatorRows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "council"
        self.root.mkdir()
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        gh.chmod(0o755)
        sessions = self.base / "home" / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "s1.json").write_text(json.dumps({"sessionId": "s1", "name": "One"}), encoding="utf-8")
        self.env = {"PATH": f"{bin_dir}{os.pathsep}/usr/bin:/bin", "HOME": str(self.base / "home"), "AGENTS_COUNCIL_ROOT": str(self.root), "CLAUDE_CODE_SESSION_ID": "s1"}

    def operator(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OPERATOR), *args], capture_output=True, text=True, env=self.env, check=False)

    def row(self, slug: str) -> dict:
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))[f"operator/{slug}"]

    def add(self, slug: str, command: str) -> None:
        done = self.operator("add", slug, "--dir", str(self.base), "--command", command, "--reason", "r", "--check", "manual", "--kind", "operator")
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_gh_auth_refresh_is_stored_as_a_terminal_row_and_gh_pr_view_is_not(self):
        self.add("token", "gh auth refresh --hostname github.com")
        self.add("view", "gh pr view 1")
        self.assertIs(self.row("token").get("terminal"), True)
        self.assertNotIn("terminal", self.row("view"))

    def test_cli_hands_the_open_row_to_the_terminal_with_why_and_a_new_add_clears_it(self):
        self.add("push", "gh pr view 1")
        other = self.operator("cli", "push", "--why", "x", "--command", "gh pr view 2", "--dir", str(self.base))
        self.assertEqual(other.returncode, 0, other.stderr)
        self.assertIn("nothing handed to the CLI", other.stdout)
        self.assertNotIn("terminal", self.row("push"))
        handed = self.operator("cli", "push", "--why", "it waited 15 min in the hub for your input", "--command", "gh pr view 1", "--dir", str(self.base))
        self.assertEqual(handed.returncode, 0, handed.stderr)
        row = self.row("push")
        self.assertEqual((row["terminal"], row["cli_why"], row["status"]), (True, "it waited 15 min in the hub for your input", "queued"))
        self.add("push", "gh pr view 1")
        self.assertNotIn("cli_why", self.row("push"))


if __name__ == "__main__":
    unittest.main()
