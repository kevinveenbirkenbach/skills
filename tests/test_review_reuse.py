from __future__ import annotations

import json
import unittest

from review_support import HIGH, ReviewCase, change, git
from test_review_parts import program

PATH = "src/work.py"
HEAD = "import os\n\n\n"
ABOVE = "import re\n" + "\n" * 9
FLAWED = {**HIGH, "path": PATH, "line": 11, "message": "the first function is wrong"}


class ReuseCase(ReviewCase):
    def setUp(self) -> None:
        super().setUp()
        self.write(first="1", last="1")

    def write(self, above: str = "", **bodies: str) -> None:
        self.text = above + HEAD + program(**bodies)
        change(self.repo, {PATH: self.text}, "work")

    def shown(self) -> list[tuple[int | None, str]]:
        found = json.loads(self.ok("findings", "--repo", str(self.repo), "--target", self.target))
        return [(entry["line"], entry["message"]) for entry in found if entry["lens"] == "standards"]

    def answer(self, found: list[dict]) -> None:
        self.record("standards", found)
        self.record("legal", [])

    def confirm(self) -> None:
        self.judge([{"key": entry["key"], "role": role, "verdict": "confirmed", "evidence": "read"} for entry in self.plan()["skeptics"] for role in entry["roles"]])

    def roles(self) -> list[list[str]]:
        return [entry["roles"] for entry in self.plan()["skeptics"]]

    def brief(self) -> str:
        return self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards")


class APartKeepsItsVerdict(ReuseCase):
    def setUp(self) -> None:
        super().setUp()
        self.answer([FLAWED])
        self.confirm()

    def test_a_change_in_the_last_function_asks_only_for_the_last(self) -> None:
        self.write(first="1", last="2")
        self.assertEqual(self.lens("standards")["missing"], [PATH])
        self.assertIn("return 2", self.brief())
        self.assertNotIn("return 1", self.brief())
        self.answer([])
        self.assertEqual((self.shown(), self.roles(), self.lens("standards")["status"]), ([(11, FLAWED["message"])], [], "cached"))

    def test_a_finding_follows_its_part_to_another_line(self) -> None:
        self.write(ABOVE, first="1", last="1")
        self.answer([])
        self.assertEqual((self.shown(), self.roles()), ([(21, FLAWED["message"])], []))

    def test_negative_control_a_changed_line_is_judged_anew_by_reader_and_skeptic(self) -> None:
        self.write(first="2", last="1")
        self.assertEqual(self.shown(), [])
        self.assertIn("return 2", self.brief())
        self.answer([FLAWED])
        self.assertEqual(self.roles(), [["lens", "blocker"]])


class NoFindingIsLost(ReuseCase):
    """Findings on lines no reader was asked about, which a kept part has to carry."""

    def setUp(self) -> None:
        super().setUp()
        self.answer([])
        change(self.repo, {PATH: self.text, "docs/list.md": "one\ntwo\nthree\n"}, "docs")
        self.base = git(self.repo, "rev-parse", "HEAD").strip()
        self.target = f"range {self.base}..HEAD"

    def outside(self, line: int | None, path: str) -> dict:
        return {**FLAWED, "line": line, "path": path, "message": f"outside at {line}"}

    def test_a_finding_outside_the_change_stays_with_every_part_and_follows_its_line(self) -> None:
        self.write(first="2", last="2")
        self.answer([self.outside(17, PATH)])
        self.write(ABOVE, first="2", last="3")
        self.answer([])
        self.assertEqual(self.shown(), [(27, "outside at 17")])

    def test_it_goes_once_its_line_is_changed_and_that_line_is_judged(self) -> None:
        self.write(first="2", last="2")
        self.answer([self.outside(21, PATH)])
        self.assertEqual(self.shown(), [(21, "outside at 21")])
        self.write(first="2", second="9", last="2")
        self.assertEqual(self.shown(), [])
        self.assertIn("return 9", self.brief())

    def test_a_finding_without_a_line_and_one_on_an_unchanged_file_stay(self) -> None:
        self.write(first="2", last="2")
        self.answer([self.outside(None, PATH), self.outside(2, "docs/list.md")])
        self.write(first="2", last="3")
        self.answer([])
        self.assertEqual(sorted(self.shown(), key=str), [(2, "outside at 2"), (None, "outside at None")])

    def test_a_finding_of_a_lens_with_nothing_left_to_judge_is_refused(self) -> None:
        self.write(first="2", last="2")
        self.answer([])
        path = self.root / "late.json"
        path.write_text(json.dumps([FLAWED]), encoding="utf-8")
        done = self.call("record", "--repo", str(self.repo), "--target", self.target, "--lens", "standards", "--findings", str(path))
        self.assertEqual((done.returncode, "nothing is left to judge" in done.stderr), (2, True))


class RulesMakeDue(ReuseCase):
    def setUp(self) -> None:
        super().setUp()
        change(self.repo, {"README.md": "# App\n\nText.\n"}, "readme")
        self.answer([])

    def due(self) -> list[str]:
        return [path for path in self.lens("standards")["missing"] if not path.startswith("docs/contributing/")]

    def test_a_new_rule_file_makes_the_files_it_applies_to_due_and_no_other(self) -> None:
        for kind, wanted in (("programs", ["src/app.py", PATH]), ("documents", ["README.md"]), ("data", ["roles/web-app-x/tasks.yml"])):
            with self.subTest(kind=kind):
                change(self.repo, {f"docs/contributing/{kind}.md": f"# New\n\nApplies to: {kind}\n"}, "a rule")
                self.assertEqual(self.due(), wanted)
                self.answer([])

    def test_a_changed_rule_file_makes_the_files_it_applies_to_due_again(self) -> None:
        change(self.repo, {"docs/contributing/programs.md": "# New\n\nApplies to: programs\n"}, "a rule")
        self.answer([])
        change(self.repo, {"docs/contributing/programs.md": "# New\n\nApplies to: programs\n\nMore.\n"}, "a changed rule")
        self.assertEqual(self.due(), ["src/app.py", PATH])

    def test_a_rule_for_every_file_makes_every_file_due(self) -> None:
        change(self.repo, {"docs/contributing/all.md": "# New\n"}, "a rule")
        self.assertEqual(self.due(), ["README.md", "roles/web-app-x/tasks.yml", "src/app.py", PATH])
        self.assertEqual(self.lens("legal")["missing"], ["docs/contributing/all.md"])


class ASmallReview(ReuseCase):
    """Its one reader goes by the legal checks and by the standards."""

    tier = "small"

    def test_a_changed_legal_check_makes_the_files_it_applies_to_due(self) -> None:
        change(self.repo, {"README.md": "# App\n\nText.\n"}, "readme")
        self.record("reviewer", [])
        self.assertEqual(self.lens("reviewer")["missing"], [])
        checks = self.root / "skills" / "kvb-check-legal" / "checks.md"
        checks.write_text("# Legal checks\n\nApplies to: programs\n", encoding="utf-8")
        self.assertEqual(self.lens("reviewer")["missing"], ["README.md", "roles/web-app-x/tasks.yml", "src/app.py", PATH])
        self.record("reviewer", [])
        checks.write_text("# Legal checks\n\nApplies to: programs\n\nMore.\n", encoding="utf-8")
        self.assertEqual(self.lens("reviewer")["missing"], ["src/app.py", PATH])


if __name__ == "__main__":
    unittest.main()
