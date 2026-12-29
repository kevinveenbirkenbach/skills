"""What an install starts from outside: the skills program and the first step as root."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import os
import subprocess
import tempfile
import unittest.mock
from pathlib import Path

from hub_support import runner
from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALLER = REPO_ROOT / "operator-scripts" / "install.py"
LIBRARY = REPO_ROOT / "orchestrator" / "client" / "opscripts.py"
LOCK = REPO_ROOT / "tools" / "package-lock.json"


class TestSkillsProgram(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home, self.calls = self.base / "home", self.base / "calls"
        self.home.mkdir()
        stub("install/npm-ci.sh", self.base / "bin" / "npm")
        self.program = stub("install/skills-program.sh", self.base / "skills-program")

    def run_program(self, code: str) -> int:
        env = {"PATH": f"{self.base / 'bin'}:/usr/bin:/bin", "HOME": str(self.home), "CALLS": str(self.calls), "CODE": code, "LOCK": str(LOCK), "PROGRAM": str(self.program)}
        program = REPO_ROOT / "tools" / "skills-cli.sh"
        return subprocess.run([str(program), "add", "a b"], cwd=self.base, env=env, check=False, capture_output=True).returncode

    def test_the_locked_program_runs_in_the_folder_of_the_call_and_leaves_nothing_behind(self):
        for code in ("0", "3"):
            with self.subTest(code=code):
                self.assertEqual(self.run_program(code), int(code))
                self.assertEqual(self.calls.read_text(encoding="utf-8"), f"{self.base} add a b\n")
                self.assertEqual(self.calls.with_suffix(".npm").read_text(encoding="utf-8"), "ci --ignore-scripts\n")
                self.assertEqual(list((self.home / ".local" / "share").iterdir()), [])


class TestFirstRootInstall(unittest.TestCase):
    def setUp(self):
        with unittest.mock.patch.dict("sys.modules", {"opscripts": runner.opscripts}):
            spec = importlib.util.spec_from_file_location("first_install", INSTALLER)
            self.install = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.install)

    def test_a_tree_with_another_digest_is_refused_before_anything_is_written(self):
        args = argparse.Namespace(repo=REPO_ROOT, digest="0" * 64, user="u", origin="http://localhost:1", approvers=Path("/nowhere"))
        refused = self.assertRaisesRegex(runner.opscripts.Refused, "nothing changed")
        with unittest.mock.patch.object(runner.opscripts, "write_root_file") as write, refused:
            self.install.bootstrap(args)
        write.assert_not_called()

    def test_the_printed_row_compares_the_installer_its_library_and_the_tree(self):
        script = REPO_ROOT / "tools" / "operator-scripts-row.sh"
        done = subprocess.run(["bash", str(script), "8737"], env={**os.environ, "HOME": "/home/u"}, check=True, capture_output=True, text=True)
        copied, library, compared, run = done.stdout.strip().split(" && ")
        self.assertIn(str(INSTALLER), copied)
        self.assertIn(str(LIBRARY), library)
        for path in (INSTALLER, LIBRARY):
            self.assertIn(hashlib.sha256(path.read_bytes()).hexdigest(), compared)
        self.assertTrue(compared.endswith("| sudo sha256sum -c -"))
        digest = runner.opscripts.tree_digest(runner.opscripts.tree(REPO_ROOT))
        self.assertTrue(run.startswith(f"sudo /usr/bin/python3 -I -B /root/kvb-operator-install/install.py --bootstrap --digest {digest} "))


if __name__ == "__main__":
    unittest.main()
