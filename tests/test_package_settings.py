from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts" / "package_settings.py"
sys.path[:0] = [str(SCRIPT.parent)]
import package_settings as settings

PLACE = settings.PLACE


class TestPackageSettings(unittest.TestCase):
    def valued(self, **levels: dict) -> dict[str, tuple]:
        found = settings.valued(settings.checked(levels), "o/r", "walle-tv")
        return {name: (row["value"], row["level"]) for name, row in found.items()}

    def test_without_an_entry_everything_has_its_value(self):
        self.assertEqual(self.valued(), {"answers": (3, "without an entry"), "calls": (list(settings.EVENTS), "without an entry"), "keep_days": (30, "without an entry")})

    def test_the_most_exact_entry_wins_field_by_field_and_names_its_level(self):
        found = self.valued(
            general={"keep_days": 60, "calls": ["package"]}, repositories={"o/r": {"keep_days": 7}, "o/other": {"calls": [], "keep_days": 1}},
            orders={"walle-tv": {"answers": 1}, "gui-look": {"answers": 0}},
        )
        self.assertEqual(found, {"answers": (1, "order walle-tv"), "calls": (["package"], "general"), "keep_days": (7, "o/r")})

    def test_a_finer_level_gives_fewer_answers_and_never_more(self):
        self.assertEqual(self.valued(general={"answers": 1}, orders={"walle-tv": {"answers": 3}})["answers"], (1, "general"))
        self.assertEqual(self.valued(general={"answers": 2}, repositories={"o/r": {"answers": 0}}, orders={"walle-tv": {"answers": 1}})["answers"], (0, "o/r"))

    def test_an_unknown_field_level_value_or_name_is_refused_and_named(self):
        for raw, words in (
            ({"general": {"colour": 1}}, f"{PLACE}.general.colour is no setting"), ({"everybody": {}}, f"{PLACE}.everybody is no setting"), ({"general": {"answers": 4}}, f"{PLACE}.general.answers must be"),
            ({"general": {"answers": True}}, f"{PLACE}.general.answers must be"), ({"general": {"keep_days": 0}}, f"{PLACE}.general.keep_days must be"), ({"general": {"keep_days": "30"}}, f"{PLACE}.general.keep_days must be"),
            ({"repositories": {"o/r": {"calls": ["silent"]}}}, f"{PLACE}.repositories.o/r.calls must be"), ({"repositories": {"o/r": {"calls": ["red", "red"]}}}, f"{PLACE}.repositories.o/r.calls must be"),
            ({"repositories": {"r": {}}}, f"{PLACE}.repositories has no place for 'r'"), ({"orders": {"Walle TV": {}}}, f"{PLACE}.orders has no place for 'Walle TV'"), ({"orders": []}, f"{PLACE}.orders must be"), ([], f"{PLACE} must be"),
        ):
            with self.subTest(raw=raw), self.assertRaises(settings.Unfit) as caught:
                settings.checked(raw)
            self.assertIn(words, str(caught.exception))


class TestCommand(unittest.TestCase):
    def shown(self, text: str | None) -> subprocess.CompletedProcess:
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        if text is not None:
            (folder / settings.FILE).write_text(text, encoding="utf-8")
        return subprocess.run([sys.executable, str(SCRIPT), str(folder), "--repository", "o/r", "--topic", "walle-tv"], capture_output=True, text=True, timeout=60, check=False)

    def test_it_shows_each_value_with_its_level_and_names_what_it_cannot_read(self):
        for text in (None, "{}", '{"cloud": {}}'):
            with self.subTest(text=text):
                self.assertEqual(json.loads(self.shown(text).stdout)["answers"], {"value": 3, "level": "without an entry"})
        self.assertEqual(json.loads(self.shown('{"cloud": {"packages": {"general": {"answers": 2}}}}').stdout)["answers"], {"value": 2, "level": "general"})
        for text, words in (("{", "does not read"), ('{"cloud": {"packages": {"general": {"answers": 9}}}}', f"{PLACE}.general.answers must be"), ('{"cloud": 3}', "does not read")):
            with self.subTest(text=text):
                done = self.shown(text)
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertIn(words, done.stderr)
                self.assertIn("correct it on the page Rules, Routing", done.stderr)


if __name__ == "__main__":
    unittest.main()
