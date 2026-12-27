from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from pathlib import Path

importlib.import_module("hub_support")

sandbox_paths = importlib.import_module("sandbox_paths")


@unittest.skipUnless(os.path.exists(os.devnull) and os.path.exists("/dev/zero"), "no /dev/null or /dev/zero")
class TestSandboxSettingsMask(unittest.TestCase):
    def test_the_null_device_mask_of_a_missing_settings_file_reads_as_absent(self):
        self.assertTrue(sandbox_paths.masked(Path(os.devnull)))
        self.assertIsNone(sandbox_paths.settings_text(Path(os.devnull)))
        self.assertEqual(sandbox_paths.settings_data(Path(os.devnull)), {})

    def test_negative_control_another_character_device_stays_unreadable(self):
        self.assertFalse(sandbox_paths.masked(Path("/dev/zero")))
        with self.assertRaises(sandbox_paths.Unreadable):
            sandbox_paths.settings_data(Path("/dev/zero"))

    def test_a_rule_no_path_can_have_is_unreadable(self):
        for rule in ("/a\0b/c", "/a/" + "**/" * (sandbox_paths.FOLDERS_LIMIT + 1) + "b", "/a" * sandbox_paths.RULE_LIMIT):
            with self.subTest(rule=rule), self.assertRaises(sandbox_paths.Unreadable):
                sandbox_paths.resolved(rule, Path("/"))

    def test_a_base_of_many_such_folders_is_unreadable(self):
        with self.assertRaises(sandbox_paths.Unreadable):
            sandbox_paths.resolved("x", Path("/" + "**/" * (sandbox_paths.FOLDERS_LIMIT + 1)))

    def test_settings_made_to_exhaust_the_reader_are_unreadable(self):
        many = json.dumps({"sandbox": {"filesystem": {"denyRead": [f"/{number}/" + "**/" * sandbox_paths.FOLDERS_LIMIT + "x" for number in range(400)]}}})
        for name, text in (("nested", "[" * 400_000), ("many", many)):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                (Path(folder) / ".claude").mkdir()
                (Path(folder) / ".claude" / "settings.json").write_text(text, encoding="utf-8")
                with self.assertRaises(sandbox_paths.Unreadable):
                    sandbox_paths.denied_roots(Path(folder))

    def test_a_missing_path_is_no_mask(self):
        self.assertFalse(sandbox_paths.masked(Path("/nonexistent/settings.json")))


if __name__ == "__main__":
    unittest.main()
