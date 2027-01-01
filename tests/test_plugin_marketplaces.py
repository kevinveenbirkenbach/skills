from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PATCHER = REPO_ROOT / "scripts" / "enable-plugins.js"
VARIABLE = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"


class TestPluginMarketplaces(unittest.TestCase):
    def known(self, settings: Path) -> dict:
        env = {**os.environ, "KVB_MANAGED_SETTINGS": str(settings.with_name("no-managed-settings.json"))}
        subprocess.run(["node", str(PATCHER), str(settings)], check=True, capture_output=True, env=env)
        return json.loads(settings.read_text(encoding="utf-8"))["extraKnownMarketplaces"]

    def test_the_plugin_marketplaces_stand_on_the_locked_commit_and_a_foreign_one_stays(self):
        skills = json.loads((REPO_ROOT / "skills-lock.json").read_text(encoding="utf-8"))["skills"]
        locked = {entry["source"]: entry["commit"] for entry in skills.values()}
        own = {"source": {"source": "directory", "path": "/own/ponytail"}}
        loose = {"source": {"source": "github", "repo": "JuliusBrussee/caveman"}, "autoUpdate": False}
        with tempfile.TemporaryDirectory() as folder:
            settings = Path(folder) / "settings.json"
            settings.write_text(json.dumps({"extraKnownMarketplaces": {"caveman": loose, "ponytail": own}}), encoding="utf-8")
            known = self.known(settings)
            self.assertEqual(known["caveman"], {**loose, "source": {**loose["source"], "ref": locked["JuliusBrussee/caveman"]}})
            self.assertEqual(known["ponytail"], own)
            settings.write_text("{}", encoding="utf-8")
            self.assertEqual(self.known(settings)["ponytail"]["source"]["ref"], locked["DietrichGebert/ponytail"])


class TestCompactWindow(unittest.TestCase):
    def window(self, home: Path, value: str | None) -> str | None:
        settings = home / "settings.local.json"
        settings.write_text(json.dumps({"env": {VARIABLE: value}} if value else {}), encoding="utf-8")
        env = {**os.environ, "HOME": str(home), "KVB_MANAGED_SETTINGS": str(home / "no-managed-settings.json")}
        self.said = subprocess.run(["node", str(PATCHER), str(settings)], check=True, capture_output=True, text=True, env=env).stdout
        return json.loads(settings.read_text(encoding="utf-8"))["env"].get(VARIABLE)

    def test_a_project_file_gets_a_window_only_where_the_user_set_none_and_its_own_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            self.assertEqual([self.window(home, value) for value in (None, "360000", "280000")], ["500000", "360000", "500000"])
            (home / ".claude").mkdir()
            (home / ".claude" / "settings.json").write_text(json.dumps({"env": {VARIABLE: "400000"}}), encoding="utf-8")
            self.assertEqual([self.window(home, value) for value in (None, "360000", "280000", "500000")], [None, "360000", None, None])

    def test_a_window_the_repository_shares_in_its_settings_wins_over_the_one_of_the_installer(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            shared = home / "settings.json"
            shared.write_text(json.dumps({"env": {VARIABLE: "300000"}}), encoding="utf-8")
            self.assertEqual([self.window(home, value) for value in (None, "360000", "500000")], [None, "360000", None])
            self.assertIn(f"took {VARIABLE} 500000 out of {home / 'settings.local.json'}; {shared} sets the size now", self.said)
            self.window(home, "360000")
            self.assertNotIn(VARIABLE, self.said)
            self.assertEqual(json.loads(shared.read_text(encoding="utf-8")), {"env": {VARIABLE: "300000"}})


if __name__ == "__main__":
    unittest.main()
