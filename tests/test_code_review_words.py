from __future__ import annotations

import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from review_support import SKILL

sys.path.insert(0, str(SKILL / "scripts"))

import review
import review_files
import review_lenses
import review_memory
import review_parts
import review_store
import review_tiers
import review_words

STANDARDS = next(lens for lens in review_lenses.LENSES if lens.name == "standards")
HARNESS = review_lenses.Lens(f"{review_lenses.HARNESS}code-review", "diff", False, False)
FILES = {"src/app.py": "blob-1"}
PARTS = {path: [review_parts.Part(path, blob)] for path, blob in FILES.items()}
RULES = dict.fromkeys(FILES, "rules")
FOUND = [{"rule": "AGENTS.md:1", "path": "src/app.py"}]


class ReadingsOutliveTheSkillText(unittest.TestCase):
    """A reading counts as long as its reader got the words of today."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.fresh("store")

    def fresh(self, name: str) -> None:
        opened = review_store.opened(self.folder / f"{name}.sqlite")
        self.connection = opened.__enter__()
        self.addCleanup(opened.__exit__, None, None, None)

    def read(self, number: int) -> None:
        """Args:
            number: under which of the keys that count today it is kept.
        """
        standards, harness = (review_lenses.versions(lens, FILES)[number] for lens in (STANDARDS, HARNESS))
        keys = [review_memory.file_key(STANDARDS.name, standards, path, blob, "rules") for path, blob in FILES.items()]
        review_store.written(self.connection, "files", [(key, FOUND, {}) for key in keys])
        review_store.written(self.connection, "diffs", [(review_memory.diff_key(HARNESS.name, harness, "patch", ""), {"findings": FOUND}, {})])

    def missing(self) -> tuple[list[str], list[str]]:
        with unittest.mock.patch.object(review_tiers, "kept", lambda record, *_: record is not None):
            files = review_files.file_state(self.connection, STANDARDS, PARTS, RULES, ({}, []))
            whole = review.diff_state(self.connection, HARNESS, FILES, "patch", "", ({}, []))
        if not files["missing"] and not whole["missing"]:
            self.assertEqual((files["findings"], whole["findings"]), (FOUND, FOUND))
        return files["missing"], whole["missing"]

    def test_a_reading_under_every_key_that_counts_is_found_again(self) -> None:
        for number in range(len(review_words.keys(""))):
            with self.subTest(number=number):
                self.fresh(str(number))
                self.assertEqual(self.missing(), (["src/app.py"], ["src/app.py"]))
                self.read(number)
                self.assertEqual(self.missing(), ([], []))

    def test_other_words_for_the_reader_ask_for_a_new_reading(self) -> None:
        for number in range(len(review_words.keys(""))):
            self.read(number)
        with unittest.mock.patch.object(review_words, "ANSWER", "Answer in prose."):
            self.assertEqual(self.missing(), (["src/app.py"], ["src/app.py"]))

    def test_other_rules_ask_for_a_new_reading_of_the_standards_alone(self) -> None:
        self.read(0)
        with unittest.mock.patch.object(review_lenses, "TESTS", self.folder / "tests.md"):
            self.assertEqual(self.missing(), (["src/app.py"], []))


if __name__ == "__main__":
    unittest.main()
