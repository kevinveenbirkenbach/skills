"""The claude-scope launcher and its install (requirement 328)."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = REPO_ROOT / "scripts" / "claude-scope.sh"
INSTALL = REPO_ROOT / "scripts" / "agent-scopes.sh"
FAKE = """#!/usr/bin/env python3
import json, sys
with open(sys.argv[0] + ".argv", "w", encoding="utf-8") as out:
    json.dump(sys.argv[1:], out)
"""


class LauncherCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.fake = self.base / "systemd-run"
        self.fake.write_text(FAKE, encoding="utf-8")
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)
        self.programs = self.base / "programs"
        self.programs.mkdir()
        self.scopes_live("false")

    def scopes_live(self, answer: str) -> None:
        """Args:
            answer: the program that answers as systemctl: `true` for a scope that lives, `false` for none.
        """
        (self.programs / "systemctl").unlink(missing_ok=True)
        (self.programs / "systemctl").symlink_to(shutil.which(answer))

    def launch(self, *args: str) -> tuple[subprocess.CompletedProcess, list[str]]:
        env = {**os.environ, "HOME": str(self.base), "PATH": f"{self.programs}{os.pathsep}{os.environ['PATH']}", "KVB_SYSTEMD_RUN": str(self.fake), "KVB_CLAUDE": "claude"}
        done = subprocess.run(["bash", str(LAUNCHER), *args], capture_output=True, text=True, env=env, check=False)
        argv_file = Path(f"{self.fake}.argv")
        return done, json.loads(argv_file.read_text(encoding="utf-8")) if argv_file.exists() else []


class TestLauncher(LauncherCase):
    def test_a_new_session_runs_in_its_own_scope_under_agents_slice_with_the_limits(self):
        done, argv = self.launch("--name", "Main 2.0", "--", "--model", "opus")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(argv[:5], ["--user", "--scope", "--quiet", "--collect", "--slice=agents.slice"])
        self.assertRegex(argv[5], r"^--unit=claude-main-2-0-[0-9a-f]{8}$")
        self.assertEqual(argv[6:], ["-p", "MemoryHigh=6G", "-p", "MemoryMax=8G", "--", "claude", "--model", "opus"])
        self.assertNotIn("app-code-oss", " ".join(argv))

    def test_a_resume_keeps_the_session_id_in_the_unit_and_passes_it_to_claude(self):
        done, argv = self.launch("--name", "Flow", "--resume", "1234abcd-5678-90ef")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("--unit=claude-flow-1234abcd", argv)
        self.assertEqual(argv[-3:], ["claude", "--resume", "1234abcd-5678-90ef"])

    def test_a_resume_starts_beside_the_scope_a_job_of_the_session_still_lives_in(self):
        self.scopes_live("true")
        done, argv = self.launch("--name", "Flow", "--resume", "1234abcd-5678-90ef")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(argv[5], r"^--unit=claude-flow-1234abcd-[0-9a-f]{8}$")
        _, fresh = self.launch("--name", "Flow")
        self.assertRegex(fresh[5], r"^--unit=claude-flow-[0-9a-f]{8}$")

    def test_a_session_id_with_shell_characters_is_refused_and_runs_nothing(self):
        done, argv = self.launch("--resume", "x;rm -rf /")
        self.assertEqual(done.returncode, 2)
        self.assertEqual(argv, [])

    def test_resume_command_prints_the_launcher_line(self):
        done, _ = self.launch("resume-command", "Main 2.0", "1234abcd")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), f"{self.base}/.local/bin/claude-scope --name Main\\ 2.0 --resume 1234abcd")

    def test_two_launches_get_two_scopes(self):
        names = {re.sub(r".*=", "", self.launch("--name", "a")[1][5]) for _ in range(2)}
        self.assertEqual(len(names), 2)


class TestInstall(unittest.TestCase):
    def test_install_writes_the_launcher_the_slice_and_the_drop_in_into_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = {**os.environ, "HOME": str(home), "KVB_SYSTEMCTL": str(home / "no-systemctl")}
            done = subprocess.run(["bash", str(INSTALL), "install"], capture_output=True, text=True, env=env, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            launcher = home / ".local" / "bin" / "claude-scope"
            self.assertTrue(os.access(launcher, os.X_OK))
            units = home / ".config" / "systemd" / "user"
            self.assertTrue((units / "agents.slice").is_file() and (units / "app-code-oss-.scope.d" / "kvb-oomd.conf").is_file())
            self.assertIn("one-time step", done.stdout)

    def test_install_enables_the_reserve_and_starts_its_new_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            home, calls = Path(tmp), Path(tmp) / "calls"
            fake = home / "systemctl"
            fake.write_text(f"#!/bin/sh\necho \"$*\" >> {calls}\n", encoding="utf-8")
            fake.chmod(0o755)
            env = {**os.environ, "HOME": str(home), "KVB_SYSTEMCTL": str(fake)}
            subprocess.run(["bash", str(INSTALL), "install"], capture_output=True, text=True, env=env, check=True)
            self.assertEqual(calls.read_text(encoding="utf-8").splitlines(), ["--user show-environment", "--user daemon-reload", "--user enable kvb-cpu-reserve.service", "--user restart kvb-cpu-reserve.service"])


if __name__ == "__main__":
    unittest.main()
