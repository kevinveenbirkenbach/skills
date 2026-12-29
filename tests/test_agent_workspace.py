"""Exercise workspace.py: locate through a linked folder, add both files once, check the restart state."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "kvb-agent-workspace" / "scripts" / "workspace.py"


class TestWorkspace(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name).resolve()
        self.cloud = self.home / "Clouds" / "Workspaces"
        self.cloud.mkdir(parents=True)
        (self.home / "Workspaces").symlink_to(self.cloud)
        self.repos = self.home / "Repositories"
        self.old = self.repos / "old"
        self.new = self.repos / "new"
        self.old.mkdir(parents=True)
        self.new.mkdir()
        self.workspace = self.home / "Workspaces" / "main.code-workspace"
        self.workspace.write_text(json.dumps({"folders": [{"path": "../Repositories/old"}], "settings": {"git.ignoreLimitWarning": True}}), encoding="utf-8")
        history = self.cloud / "History" / "x"
        history.mkdir(parents=True)
        (history / "copy.code-workspace").write_text(self.workspace.read_text(encoding="utf-8"), encoding="utf-8")
        self.settings = self.home / "settings.json"
        self.settings.write_text(json.dumps({"permissions": {"allow": ["Read"], "additionalDirectories": [str(self.old)]}}), encoding="utf-8")

    def run_script(self, *args):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], capture_output=True, text=True, check=False)

    def add(self, *extra):
        return self.run_script("add", str(self.new), "--workspace", str(self.workspace), "--settings", str(self.settings), *extra)

    def test_locate_reads_relative_folders_through_the_linked_workspace_folder_and_skips_history(self):
        done = self.run_script("locate", "--folder", str(self.old), "--root", str(self.home / "Workspaces"))
        self.assertEqual((done.returncode, done.stdout.split()), (0, [str(self.workspace)]))

    def test_a_link_the_home_and_what_holds_it_are_no_folder_to_grant(self):
        link, before = self.repos / "harmless", self.settings.read_text(encoding="utf-8")
        link.symlink_to(self.cloud)
        for given, named in ((link, str(self.cloud)), (Path.home().resolve(), "home"), (Path("/"), "home")):
            with self.subTest(given=given):
                done = self.run_script("add", str(given), "--workspace", str(self.workspace), "--settings", str(self.settings))
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn(named, done.stderr)
        self.assertEqual(self.settings.read_text(encoding="utf-8"), before)

    def test_negative_control_a_folder_outside_the_workspace_is_not_located(self):
        done = self.run_script("locate", "--folder", str(self.new), "--root", str(self.home / "Workspaces"))
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_add_appends_a_relative_folder_and_an_additional_directory_and_keeps_the_rest(self):
        done = self.add()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split("\n")[:2], [f"workspace: added {self.workspace}", f"settings: added {self.settings}"])
        workspace = json.loads(self.workspace.read_text(encoding="utf-8"))
        settings = json.loads(self.settings.read_text(encoding="utf-8"))
        self.assertEqual(workspace["folders"], [{"path": "../Repositories/old"}, {"path": "../Repositories/new"}])
        self.assertEqual(workspace["settings"], {"git.ignoreLimitWarning": True})
        self.assertEqual(settings["permissions"], {"allow": ["Read"], "additionalDirectories": [str(self.old), str(self.new)]})
        self.assertEqual([path.read_text(encoding="utf-8")[-1] for path in (self.workspace, self.settings)], ["}", "}"])

    def test_a_second_add_changes_nothing(self):
        self.add()
        before = (self.workspace.read_bytes(), self.settings.read_bytes())
        done = self.add()
        self.assertEqual(done.stdout.split("\n")[:2], [f"workspace: present {self.workspace}", f"settings: present {self.settings}"])
        self.assertEqual((self.workspace.read_bytes(), self.settings.read_bytes()), before)

    def test_a_dry_run_writes_nothing(self):
        before = (self.workspace.read_bytes(), self.settings.read_bytes())
        done = self.add("--dry-run")
        self.assertIn("(dry run)", done.stdout)
        self.assertEqual((self.workspace.read_bytes(), self.settings.read_bytes()), before)

    def test_a_relative_or_missing_directory_is_refused_before_any_write(self):
        before = (self.workspace.read_bytes(), self.settings.read_bytes())
        for target in ("Repositories/new", str(self.repos / "absent")):
            with self.subTest(target=target):
                done = self.run_script("add", target, "--workspace", str(self.workspace), "--settings", str(self.settings))
                self.assertEqual(done.returncode, 2)
                self.assertIn("is no existing absolute directory", done.stderr)
        self.assertEqual((self.workspace.read_bytes(), self.settings.read_bytes()), before)

    def test_check_reports_a_listed_writable_directory(self):
        self.add()
        done = self.run_script("check", str(self.new), "--workspace", str(self.workspace), "--settings", str(self.settings))
        self.assertEqual((done.returncode, done.stdout.split("\n")[:3]), (0, ["workspace: yes", "settings: yes", "writable: yes"]))
        self.assertEqual(list(self.new.iterdir()), [])

    @unittest.skipIf(os.geteuid() == 0, "root writes into a read-only directory")
    def test_check_asks_for_a_restart_only_when_the_settings_list_it_but_it_is_not_writable(self):
        self.new.chmod(0o555)
        self.addCleanup(self.new.chmod, 0o755)
        check = ("check", str(self.new), "--workspace", str(self.workspace), "--settings", str(self.settings))
        unlisted = self.run_script(*check)
        workspace = json.loads(self.workspace.read_text(encoding="utf-8"))
        workspace["folders"].append({"path": "../Repositories/new"})
        self.workspace.write_text(json.dumps(workspace), encoding="utf-8")
        workspace_only = self.run_script(*check)
        self.add()
        listed = self.run_script(*check)
        self.assertEqual((unlisted.returncode, unlisted.stdout.splitlines()[-1]), (1, "restart: not enough, add it first"))
        self.assertEqual((workspace_only.stdout.splitlines()[0], workspace_only.stdout.splitlines()[-1]), ("workspace: yes", "restart: not enough, add it first"))
        self.assertEqual((listed.returncode, listed.stdout.splitlines()[-1]), (1, "restart: needed"))


if __name__ == "__main__":
    unittest.main()
