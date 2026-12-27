from __future__ import annotations

import functools
import hashlib
import importlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hub_support
from fixture_rules import rules_dir
from kvb_orchestrator import diffs, foldreasons
from kvb_orchestrator.errors import ToolError

staged_diff = importlib.import_module("staged_diff")
renames = importlib.import_module("renames")
BODY = "".join(f"value_{n} = {n}\n" for n in range(40))
KEPT = BODY + "extra = 1\n"
EDITED = KEPT.replace("value_7 = 7", "value_7 = 70")


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **hub_support.GIT_ENV}, check=True, capture_output=True)


def entry(path: str, status: str, **extra: object) -> dict:
    return {"path": path, "status": status, "mode": "100644", "additions": 0, "deletions": 0, "patch": "", "note": "", **extra}


class TestRenamedPreview(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.repo = self.root / "repo"
        (self.repo / "tests").mkdir(parents=True)
        git(self.repo, "init", "-q", "-b", "main")
        for name, text in {"pure.py": BODY, "edited.py": KEPT, "other.py": BODY.replace("value", "item"), "dropped.py": BODY.replace("value", "gone")}.items():
            (self.repo / "tests" / name).write_text(text, encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        git(self.repo, "mv", "tests", "roles")
        (self.repo / "roles" / "edited.py").write_text(EDITED, encoding="utf-8")
        git(self.repo, "mv", "roles/other.py", "roles/renamed.py")
        (self.repo / "roles" / "renamed.py").write_text(BODY.replace("value", "item").replace("item_3 = 3", "item_3 = 30"), encoding="utf-8")
        (self.repo / "roles" / "dropped.py").unlink()
        git(self.repo, "add", "-A")
        self.rules = rules_dir(self.root)

    def review(self) -> tuple[list[dict], dict[str, str], dict[str, dict]]:
        return staged_diff.bound_review(self.repo, staged_diff.binding(self.repo), self.rules)

    def test_a_pure_rename_ships_one_entry_with_its_old_path_and_no_patch(self) -> None:
        diff, _, files = self.review()
        found = {item["path"]: item for item in diff}
        self.assertEqual(found["roles/pure.py"], entry("roles/pure.py", "R", **{"from": "tests/pure.py"}))
        self.assertEqual(files["roles/pure.py"]["old"], files["roles/pure.py"]["new"])
        self.assertNotIn("tests/pure.py", found)

    def test_an_edited_rename_of_the_same_name_ships_only_its_changed_hunk(self) -> None:
        found = {item["path"]: item for item in self.review()[0]}["roles/edited.py"]
        self.assertEqual((found["status"], found["from"], found["additions"], found["deletions"]), ("R", "tests/edited.py", 1, 1))
        self.assertIn("-value_7 = 7\n+value_7 = 70", found["patch"])

    def test_an_edited_move_to_another_name_stays_deleted_and_added(self) -> None:
        found = {item["path"]: item["status"] for item in self.review()[0]}
        self.assertEqual((found["tests/other.py"], found["roles/renamed.py"], found["tests/dropped.py"]), ("D", "A", "D"))

    def test_the_hub_takes_the_diff_and_the_same_tree_gives_the_same_diff(self) -> None:
        first = self.review()
        self.assertEqual(diffs.valid_diff(first[0], []), first[0])
        self.assertEqual(self.review(), first)

    def test_without_rename_pairs_every_move_is_deleted_and_added(self) -> None:
        with mock.patch.object(renames, "pairs", return_value={}):
            statuses = sorted(item["status"] for item in self.review()[0])
        self.assertEqual(statuses, ["A", "A", "A", "D", "D", "D", "D"])

    def sides(self) -> tuple[dict, dict]:
        return staged_diff.head_tree(self.repo), staged_diff.listed(staged_diff.staged(self.repo), 1)

    def test_a_git_that_cannot_pair_leaves_the_preview_unpaired(self) -> None:
        old, new = self.sides()
        failing = functools.partial(staged_diff.git, self.repo / "missing")
        self.assertEqual(renames.pairs((old, new, {}), (failing, staged_diff.DiffError), 10), {})

    def test_a_denied_object_is_never_paired(self) -> None:
        old, new = self.sides()
        found = renames.pairs((old, new, {old["tests/pure.py"][1]: None}), (functools.partial(staged_diff.git, self.repo), staged_diff.DiffError), 10)
        self.assertNotIn("roles/pure.py", found)
        self.assertEqual(found["roles/edited.py"], "tests/edited.py")


class TestMovedEntries(unittest.TestCase):
    def test_the_hub_refuses_a_rename_without_from_and_from_beside_other_statuses(self) -> None:
        for bad in (entry("b.py", "R"), entry("b.py", "M", **{"from": "a.py"}), entry("b.py", "R", **{"from": "b.py"}), entry("b.py", "R", **{"from": ""}), entry("b.py", "R", **{"from": 7})):
            with self.subTest(bad=bad), self.assertRaises(ToolError):
                diffs.valid_diff([bad], [])

    def test_the_hub_refuses_an_old_path_listed_twice(self) -> None:
        for listed in ([entry("b.py", "R", **{"from": "a.py"}), entry("a.py", "A")], [entry("b.py", "R", **{"from": "a.py"}), entry("c.py", "R", **{"from": "a.py"})]):
            with self.subTest(listed=listed), self.assertRaises(ToolError):
                diffs.valid_diff(listed, [])

    def test_a_moved_entry_keeps_its_from_and_its_own_fold_digest(self) -> None:
        moved = entry("b.py", "R", **{"from": "a.py"})
        self.assertEqual(diffs.valid_diff([moved], []), [moved])
        self.assertNotEqual(foldreasons.file_digest(moved), foldreasons.file_digest({**moved, "from": "c.py"}))
        plain = entry("a.py", "M")
        before = hashlib.sha256(json.dumps([plain[key] for key in ("path", "status", "mode", "patch", "note")], ensure_ascii=False).encode("utf-8")).hexdigest()
        self.assertEqual(foldreasons.file_digest(plain), before)


if __name__ == "__main__":
    unittest.main()
