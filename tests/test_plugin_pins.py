from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PATCHER = REPO_ROOT / "scripts" / "enable-plugins.js"
HOME = ".claude/settings.local.json"
PROJECT = f"project/{HOME}"
OLD = "0123456789abcdef0123456789abcdef01234567"
FOREIGN = {"ponytail": {"source": {"source": "directory", "path": "/own/ponytail"}}}


def pins() -> dict[str, str]:
    skills = json.loads((REPO_ROOT / "skills-lock.json").read_text(encoding="utf-8"))["skills"]
    return {entry["source"]: entry["commit"] for entry in skills.values()}


class TestPluginPins(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.installed = self.home / ".claude" / "plugins" / "installed_plugins.json"
        self.installed.parent.mkdir(parents=True)

    def note(self, plugins: dict[str, list[str | None]]) -> None:
        """Args:
            plugins: id of an installed plugin -> the commit of each of its installs, None for one without a commit.
        """
        entries = {name: [{"scope": "user", "version": "4.7.0"} | ({"gitCommitSha": commit} if commit else {}) for commit in commits] for name, commits in plugins.items()}
        self.installed.write_text(json.dumps({"version": 2, "plugins": entries}), encoding="utf-8")

    def said(self, settings: str, markets: dict) -> list[str]:
        """Args:
            settings: the settings file of the install, below the home.
            markets: marketplaces the settings name already.

        Returns:
            What the install says on stderr.
        """
        file = self.home / settings
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps({"extraKnownMarketplaces": markets}), encoding="utf-8")
        env = {**os.environ, "HOME": str(self.home), "KVB_MANAGED_SETTINGS": str(self.home / "no-managed-settings.json")}
        done = subprocess.run(["node", str(PATCHER), str(file)], capture_output=True, text=True, env=env, check=True)
        return done.stderr.splitlines()

    def test_a_plugin_that_runs_another_commit_than_the_pin_is_named_with_both_and_the_way_to_update_it(self):
        pin = pins()["DietrichGebert/ponytail"]
        self.note({"ponytail@ponytail": [OLD, OLD], "caveman@caveman": [pins()["JuliusBrussee/caveman"]], "else@elsewhere": [OLD]})
        said = self.said(HOME, {})
        self.assertEqual(len(said), 1, said)
        for part in ("ponytail@ponytail 4.7.0", OLD[:12], pin[:12], "claude plugin update ponytail@ponytail"):
            self.assertIn(part, said[0])

    def test_a_plugin_without_a_noted_commit_is_named_too(self):
        self.note({"ponytail@ponytail": [None]})
        self.assertIn("ponytail@ponytail 4.7.0 runs an unknown commit", "\n".join(self.said(HOME, {})))

    def test_nothing_is_said_for_an_own_marketplace_for_a_project_on_the_pin_or_without_a_plugin(self):
        self.note({"ponytail@ponytail": [OLD]})
        self.assertEqual(self.said(HOME, FOREIGN), [])
        self.note({"own@own": [OLD]})
        self.assertEqual(self.said(HOME, {"own": {"source": {"source": "github", "repo": "me/own", "ref": "main"}}}), [])
        self.note({"ponytail@ponytail": [OLD]})
        self.assertEqual(self.said(PROJECT, {}), [])
        self.note({"ponytail@ponytail": [pins()["DietrichGebert/ponytail"]]})
        self.assertEqual(self.said(HOME, {}), [])
        self.installed.unlink()
        self.assertEqual(self.said(HOME, {}), [])

    def test_a_list_that_cannot_be_read_is_named_and_the_install_goes_on(self):
        for text in ("{", "{}", '{"plugins": {"ponytail@ponytail": {}}}'):
            with self.subTest(text=text):
                self.installed.write_text(text, encoding="utf-8")
                self.assertIn(str(self.installed), "\n".join(self.said(HOME, {})))


if __name__ == "__main__":
    unittest.main()
