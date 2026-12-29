from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PATCHER = REPO_ROOT / "scripts" / "enable-plugins.js"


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


if __name__ == "__main__":
    unittest.main()
