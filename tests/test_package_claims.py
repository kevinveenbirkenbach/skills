"""A package names what it says in the operator's name and which criterion it rewrites."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "kvb-org-parallel" / "scripts"))

import package_claims

PAGE = "docs/requirements/500-x.md"


def section(path: str, *lines: str) -> str:
    return "\n".join((f"diff --git a/{path} b/{path}", "index 1..2 100644", f"--- a/{path}", f"+++ b/{path}", "@@ -1,9 +1,9 @@ ## Title", *lines, ""))


class TestClaims(unittest.TestCase):
    def told(self, path: str, *lines: str) -> list[str]:
        return list(package_claims.claimed(section(path, *lines)))

    def test_a_decision_without_its_number_is_named(self):
        for line in ("+## Decisions (operator-confirmed 2026-12-23; do not re-litigate)", "+The owner decided on six views.", "+Approved by the operator tonight.", "+- [ ] As the operator ordered it."):
            with self.subTest(line=line):
                [found] = self.told(PAGE, line)
                self.assertIn("without its number", found)

    def test_a_decision_with_its_number_and_other_talk_of_the_operator_are_not(self):
        self.assertEqual(self.told(PAGE, "+The operator decided it (decision 3).", "+See 092.6: the operator confirmed it.", "+Answer 0ee6bb927b63eca2 of the operator.", "+The operator clicks the row.", "+As the operator, I want one list.", "+P1 --> P2{Operator approves?}", " The owner decided on six views.", "-The owner decided on six views."), [])
        self.assertEqual(self.told("README.md", "+The operator decided it."), [])

    def test_a_criterion_whose_words_changed_is_named_and_a_new_tick_is_not(self):
        [found] = self.told(PAGE, "-- [ ] It answers in 2 s.", "-- [ ] It is signed.", "+- [x] It answers in 5 s.", "+- [x] It is signed.")
        self.assertIn("It answers in 2 s.", found)

    def test_a_long_line_costs_no_time(self):
        begun = time.monotonic()
        self.assertEqual(self.told(PAGE, "+" + "owner " * 200_000), [])
        self.assertEqual(self.told(f"{'requirements/' * 100_000}x.txt", "+The owner decided."), [])
        self.assertLess(time.monotonic() - begun, 5)

    def test_a_file_that_goes_away_names_its_criteria(self):
        text = section(PAGE, "-- [ ] It is signed.").replace(f"+++ b/{PAGE}", "+++ /dev/null")
        self.assertEqual(len(list(package_claims.claimed(text))), 1)


if __name__ == "__main__":
    unittest.main()
