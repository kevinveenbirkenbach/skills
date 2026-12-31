from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest.mock
from pathlib import Path

from review_support import (
    REPO_ROOT,
    SKILL,
    ReviewCase,
    change,
    fixture,
    git,
)

sys.path.insert(0, str(SKILL / "scripts"))

import parsers
import review_accepted

ACCEPT = REPO_ROOT / "skills" / "kvb-check-security" / "scripts" / "security.py"
WATCHERS = "kvb-org-organize/scripts"
RULE = "MEDUSA-X"


def sha1(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


class AnAcceptBetweenTwoReviews(ReviewCase):
    """Two repositories that change the same line of the same file, and one accept in the first."""

    def setUp(self) -> None:
        super().setUp()
        shutil.copytree(REPO_ROOT / "skills" / WATCHERS, self.root / "skills" / WATCHERS, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        self.first = self.repo
        (self.root / "other").mkdir()
        self.second = fixture(self.root / "other")
        self.line = "VALUE = 2"
        for repo in (self.first, self.second):
            self.at(repo)
            self.review()
            self.ok("stamp", "--repo", str(repo), "--target", self.target)

    def at(self, repo: Path) -> None:
        self.repo = repo
        self.target = f"range {git(repo, 'rev-parse', '@{u}').strip()}..HEAD"

    def review(self) -> None:
        found = {"severity": "high", "rule": RULE, "path": "src/app.py", "line": 1, "sha1": sha1(self.line), "context": sha1(f"{self.line}\nNAME = 'app'")}
        self.env["REVIEW_FAKE"] = json.dumps({"security": {"out": {"security": 75, "findings": [found], "accepted": []}}})
        self.reviewed([])
        self.judge([{"key": entry["key"], "role": role, "verdict": "refuted", "evidence": "no input"} for entry in self.plan()["skeptics"] for role in entry["roles"]])

    def accept(self) -> None:
        argv = [sys.executable, str(ACCEPT), "accept", "--repo", str(self.repo), "--rule", RULE, "--path", "src/app.py", "--sha1", sha1(self.line), "--line", "1", "--reason", "constant"]
        laptop = {name: value for name, value in self.env.items() if name != "CLAUDE_CODE_REMOTE"}
        done = subprocess.run(argv, env=laptop, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)

    def raw(self) -> list[tuple[str, bool]]:
        """Returns:
            Path and acceptance of every raw finding of the security lens.
        """
        found = json.loads(self.ok("findings", "--repo", str(self.repo), "--target", self.target))
        return [(entry["path"], entry["accepted"]) for entry in found if entry["lens"] == "security"]

    def test_the_accept_leaves_the_stamp_of_both_and_counts_in_the_first_alone(self) -> None:
        self.at(self.first)
        self.accept()
        for repo, accepted in ((self.first, True), (self.second, False)):
            with self.subTest(repo=repo.parent.name):
                self.at(repo)
                self.assertEqual(self.ok("status", "--repo", str(repo)).strip(), "review: clean")
                self.review()
                self.assertEqual(self.raw(), [("src/app.py", accepted)])
                said = self.ok("verdict", "--repo", str(repo), "--target", self.target)
                self.assertEqual((f"MEDUSA {RULE}" in said, "accepted: 1 finding(s)" in said), (not accepted, accepted))

    def test_the_accepted_line_that_changes_is_judged_again(self) -> None:
        self.at(self.first)
        self.accept()
        self.line = "VALUE = 3"
        change(self.repo, {"src/app.py": f"{self.line}\nNAME = 'app'\n"}, "another line")
        self.assertEqual(self.lens("security")["status"], "run")
        self.review()
        self.assertEqual(self.raw(), [("src/app.py", False)])

    def test_an_accept_in_a_worktree_of_the_repository_counts_in_the_repository(self) -> None:
        side = self.root / "side"
        git(self.first, "worktree", "add", "-q", "--detach", str(side))
        self.repo = side
        self.accept()
        self.at(self.first)
        self.review()
        self.assertEqual(self.raw(), [("src/app.py", True)])


class WhatALensKeeps(unittest.TestCase):
    def test_a_scan_that_took_findings_out_still_gives_all_of_them_to_the_memory(self) -> None:
        entry = {"severity": "high", "rule": RULE, "line": 1, "sha1": "1", "context": "2"}
        report = {"security": 75, "findings": [{**entry, "path": "a.py"}], "accepted": [{**entry, "path": "new/b.py"}], "renames": {"new/b.py": "old/b.py"}}
        found, problem = parsers.security_findings(report)
        self.assertIsNone(problem)
        self.assertEqual([(row["path"], row["sha1"], row["context"], row["before"]) for row in found], [("a.py", "1", "2", None), ("new/b.py", "1", "2", "old/b.py")])


class TheListsAReviewReads(unittest.TestCase):
    def setUp(self) -> None:
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, folder)
        self.accepted, self.kept, self.repo = folder / "security-accepted.jsonl", folder / "kept.jsonl", folder / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        watch = folder / "watch.py"
        watch.write_text(f"from pathlib import Path\nACCEPTED = Path({str(self.accepted)!r})\nKEPT_ACCEPTED = Path({str(self.kept)!r})\n")
        patcher = unittest.mock.patch.object(review_accepted, "WATCH", watch)
        patcher.start()
        self.addCleanup(patcher.stop)

    def finding(self, path: str, line: int, **more: str | None) -> dict:
        return {"lens": "security", "rule": RULE, "path": path, "line": line, "sha1": "0" * 40, "context": None, "before": None, **more}

    def add(self, listing: Path, path: str) -> None:
        with listing.open("a", encoding="utf-8") as rows:
            rows.write(json.dumps({"rule": RULE, "path": path, "sha1": "0" * 40, "repo": str(self.repo)}) + "\n")

    def passed(self, *findings: dict) -> list[str]:
        """Returns:
            The paths of the findings the lists take out.
        """
        left, out = review_accepted.parted(self.repo, list(findings))
        self.assertEqual(len(left) + len(out), len(findings))
        return [entry["path"] for entry in out]

    def test_a_row_of_either_list_takes_out_its_finding_and_no_other(self) -> None:
        self.add(self.accepted, "src/app.py")
        self.add(self.kept, "src/two.py")
        self.assertEqual(self.passed(*(self.finding(path, 1) for path in ("src/app.py", "src/two.py", "src/other.py"))), ["src/app.py", "src/two.py"])

    def test_the_finding_of_another_lens_stays(self) -> None:
        self.add(self.accepted, "src/app.py")
        self.assertEqual(self.passed({**self.finding("src/app.py", 1), "lens": "quality"}), [])

    def test_a_row_without_a_place_covers_no_line_that_stands_twice(self) -> None:
        self.add(self.accepted, "src/app.py")
        self.assertEqual(self.passed(self.finding("src/app.py", 1, context="a"), self.finding("src/app.py", 9, context="b")), [])

    def test_a_row_on_the_old_path_covers_an_exact_rename(self) -> None:
        self.add(self.accepted, "src/old.py")
        self.assertEqual(self.passed(self.finding("src/new.py", 1, before="src/old.py"), self.finding("src/other.py", 1)), ["src/new.py"])

    def test_a_row_nobody_can_read_stops_the_review(self) -> None:
        for broken in ("no json\n", "[]\n", '{"rule": "MEDUSA-X"}\n'):
            with self.subTest(broken=broken):
                self.accepted.write_text(broken, encoding="utf-8")
                with self.assertRaises(ValueError):
                    self.passed(self.finding("src/app.py", 1))


if __name__ == "__main__":
    unittest.main()
