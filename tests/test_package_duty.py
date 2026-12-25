"""An order names its tests and a package says what it checked (requirement 468)."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "kvb-org-parallel" / "scripts"))

import package_duty as duty

GREEN = dict.fromkeys(duty.CHECKS, duty.PASSED)
TASK = "Goal: x\nRequirement: docs/requirements/1-x.md\nStatic: make test\nE2E: make e2e\nMinutes: 25\n"


def counted(passed: int, failed: int, failed_before: int, skipped: int) -> dict:
    return {"passed": passed, "failed": failed, "failed_before": failed_before, "skipped": skipped}


def profile(**more: object) -> dict:
    return {"state": "ready", "e2e": duty.PASSED, "checks": GREEN, "tests": counted(3, 0, 0, 0), **more}


class PackageDutyTest(unittest.TestCase):
    def unmet(self, said: dict, evidence: str) -> list[str]:
        return list(duty.unmet(said, evidence))

    def test_a_package_names_each_check_with_a_known_word(self) -> None:
        self.assertTrue(duty.checked(GREEN))
        for value in (None, "passed", {}, {**GREEN, "more": "passed"}, {**GREEN, "medusa": "ok"}, {**GREEN, "medusa": True}, {name: "passed" for name in duty.CHECKS[1:]}):
            with self.subTest(value=value):
                self.assertFalse(duty.checked(value))

    def test_a_ready_package_has_nothing_failed(self) -> None:
        for said in (profile(), profile(e2e="running"), profile(tests=counted(3, 2, 2, 1)), profile(tests=counted(0, 0, 0, 0))):
            with self.subTest(said=said):
                self.assertEqual(self.unmet(said, ""), [])
        for said in (profile(checks={**GREEN, "quality": duty.FAILED}), profile(e2e=duty.FAILED), profile(tests=counted(3, 3, 2, 0)), profile(tests=counted(0, 0, 0, 900))):
            with self.subTest(said=said):
                self.assertEqual(len(self.unmet(said, "quality failed, but why\n")), 1)
                self.assertEqual(self.unmet({**said, "state": "proposal"}, ""), [])

    def test_what_did_not_run_has_its_reason(self) -> None:
        for said, name, word in ((profile(checks={**GREEN, "medusa": duty.NOT_RUN}), "medusa", "not run"), (profile(e2e="line"), "e2e", "line"), (profile(e2e="none"), "e2e", "none")):
            for evidence in ("", f"{name}: {word}\nand more\n", f"{name}: passed\n", f"I say {name}: {word}, because\n", f"{name}: {word}, <why>\n"):
                with self.subTest(name=name, evidence=evidence):
                    self.assertEqual(self.unmet(said, evidence), [f"EVIDENCE.md has no line '{name}: {word}, <why>'"])
            for evidence in (f"{name}: {word}, no network\n", f"# Checks\n\n- **{name.upper()}**: {word}, no Docker\n", f"| {name} | {word} | no Docker |\n"):
                with self.subTest(name=name, evidence=evidence):
                    self.assertEqual(self.unmet(said, evidence), [])

    def test_the_place_of_a_finding_stays_private(self) -> None:
        private = "`scripts/door.py:41` and Dockerfile:12 let anybody in, tried on 0.0.0.0:8000, localhost:80, db:5432, python:3.12 and http://a.org:81/x at 10:41\n"
        named = ("see /work/repo/scripts/door.py:41.", "door.py:41", "Dockerfile:12", f"{'a/' * 400}door.py:41", "https://a.org/r/scripts/door.py:41", "file:///work/door.py:41", "//scripts/door.py:41")
        for told in named:
            with self.subTest(told=told):
                self.assertEqual(list(duty.spread({"PRIVATE.md": private, "notes/a.txt": f"one\n{told}"})), ["'notes/a.txt' names in line 2 the place of a finding that belongs into PRIVATE.md only"])
        for told in ("door.py:4", "door.py:411", "other.py:41", "0.0.0.0:8000 localhost:80 http://a.org:81/x", "db:5432 python:3.12", "at 10:41"):
            with self.subTest(told=told):
                self.assertEqual(list(duty.spread({"PRIVATE.md": private, "notes/a.txt": told})), [])
        self.assertEqual(list(duty.spread({"EVIDENCE.md": "scripts/door.py:41"})), [])

    def test_a_long_line_costs_no_time(self) -> None:
        begun = time.monotonic()
        self.assertEqual(list(duty.places("a" * 5_000_000)), [])
        self.assertLess(time.monotonic() - begun, 5)

    def test_an_order_names_its_tests(self) -> None:
        for task in (TASK, TASK.replace("docs/requirements/1-x.md", "none, a typing error"), *(TASK.replace("Static: make test", f"Static:{below}make test") for below in ("\n- ", "\n  - ", "\n\n- ", "\n1. "))):
            with self.subTest(task=task):
                self.assertEqual(duty.ordered_tests(task), "")
        for name in duty.LINES:
            for value in (None, "", " none", " none.", " -", " ?", " TBD", "\nGoal: y"):
                with self.subTest(name=name, value=value), self.assertRaisesRegex(ValueError, f"nothing under {name}:"):
                    duty.ordered_tests("\n".join(text for text in ((f"{name}:{value}" if value is not None else "") if line.startswith(name) else line for line in TASK.splitlines())))
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, f"more than one line {name}:"):
                duty.ordered_tests(f"{TASK}{name}: 90\n")

    def test_long_tests_belong_to_the_line(self) -> None:
        for minutes, more in (
            *((said, "") for said in ("0", "59", "0 for you.", "40, not measured", "about 45; others took 58", "20 minutes", "25.")),
            *((said, duty.LINE_RUNS) for said in ("60", "240 on GitHub", "unknown", "unknown, nobody has run it")),
        ):
            with self.subTest(minutes=minutes):
                self.assertEqual(duty.ordered_tests(TASK.replace("25", minutes)), more)
        for minutes in ("-1", "2.5", "below 60", "99999", "none, no tests", "unknownish", "2 hours", "1 h 30", "2h", "50 to 190", "50-190", "50 – 190"):
            with self.subTest(minutes=minutes), self.assertRaisesRegex(ValueError, "one whole number of minutes or unknown"):
                duty.ordered_tests(TASK.replace("25", minutes))


if __name__ == "__main__":
    unittest.main()
