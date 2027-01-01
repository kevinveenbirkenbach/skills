from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from review_support import SKILL

sys.path.insert(0, str(SKILL / "scripts"))

import review_rules

STYLE = "style.md"


class WhichFiles(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def rule(self, text: str, name: str) -> review_rules.Rule:
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_text(text, encoding="utf-8")
        return review_rules.read(self.root, [name])[0]

    def test_a_rule_file_applies_to_the_kinds_it_names(self) -> None:
        rule = self.rule("# Style\n\nApplies to: programs, tests\n\n## Names\n", STYLE)
        for path, wanted in (("src/app.py", True), ("scripts/run.sh", True), ("tests/data/list.json", True), ("README.md", False), ("config.toml", False), ("data/list.csv", False)):
            with self.subTest(path=path):
                self.assertIs(review_rules.applies(rule, path), wanted)

    def test_a_rule_file_without_a_readable_line_applies_to_every_file(self) -> None:
        texts = {"no line": "# Style\n\n## Names\n", "no such kind": "# Style\n\nApplies to: programs, all of us\n", "a line for one section": "# Style\n\n## Shell\n\nApplies to: programs\n",
                 "a line inside a sentence": "# Style\n\nThis applies to: programs\n"}
        for name, text in texts.items():
            with self.subTest(name):
                rule = self.rule(text, STYLE)
                self.assertTrue(all(review_rules.applies(rule, path) for path in ("README.md", "src/app.py", "data/list.csv", "Makefile")))

    def test_a_file_whose_name_tells_nothing_gets_every_rule(self) -> None:
        for kind in review_rules.KINDS:
            with self.subTest(kind=kind):
                self.assertTrue(review_rules.applies(self.rule(f"# Style\n\nApplies to: {kind}\n", STYLE), "Makefile"))

    def test_the_rules_of_a_role_are_for_the_files_of_that_role(self) -> None:
        rule = self.rule("# Role\n", "roles/web/AGENTS.md")
        self.assertEqual([review_rules.applies(rule, path) for path in ("roles/web/tasks.yml", "roles/webapp/tasks.yml", "src/app.py")], [True, False, False])

    def test_the_index_says_what_a_rule_is_for_only_when_it_is_not_for_all_files(self) -> None:
        rules = [self.rule("# Agents\n", "AGENTS.md"), self.rule("# Style\n\nApplies to: programs\n\n## Names\n", STYLE)]
        self.assertEqual(review_rules.index(rules, ["a.py", "README.md"]).splitlines(), ["AGENTS.md:1 # Agents", "style.md is only for programs", "style.md:1 # Style", "style.md:5 ## Names"])
        self.assertEqual(review_rules.index([self.rule("# Role\n", "roles/web/AGENTS.md")], ["roles/web/x.yml", "a.py"]).splitlines()[0], "roles/web/AGENTS.md is only for files below roles/web/")
        self.assertEqual(review_rules.index(rules, ["a.py"]).splitlines(), ["AGENTS.md:1 # Agents", "style.md:1 # Style", "style.md:5 ## Names"])


if __name__ == "__main__":
    unittest.main()
