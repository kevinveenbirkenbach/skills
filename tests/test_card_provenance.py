from __future__ import annotations

import importlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture_rules import rules_dir
from hub_support import GIT_ENV
from kvb_orchestrator import diffs, foldreasons
from kvb_orchestrator.errors import ToolError
from test_hub_operator_tasks import git

staged_diff = importlib.import_module("staged_diff")
staged_tree = importlib.import_module("staged_tree")


class TestCardProvenance(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="card-provenance-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(os.path.realpath(scratch.name))
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.write("conf.txt", "a\nb\nc\n")
        self.write("moved.txt", "moved whole\n")
        self.write("edited.txt", "one\ntwo\nthree\nfour\nfive\nsix\n")
        self.write("plain.txt", "plain\n")
        self.commit("base")
        self.masking = rules_dir(self.root)
        patch = mock.patch.object(staged_diff, "CACHE", self.root / "rules-cache.json")
        patch.start()
        self.addCleanup(patch.stop)

    def write(self, name: str, text: str) -> None:
        (self.repo / name).write_text(text, encoding="utf-8")

    def commit(self, message: str) -> None:
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", message)

    def head(self) -> str:
        return git(self.repo, "rev-parse", "HEAD").strip()

    def marks(self) -> dict[str, str]:
        parents = staged_tree.bound_parents(self.repo, self.head())
        tree = git(self.repo, "write-tree").strip()
        diff, _, _ = staged_tree.reviewed_diff(self.repo, tree, parents, "", self.masking)
        diffs.valid_diff(diff, [])
        return {entry["path"]: entry.get("provenance", "") for entry in diff}

    def merging(self) -> None:
        git(self.repo, "switch", "-q", "-c", "side")
        self.write("conf.txt", "a\nside\nc\n")
        self.write("side.txt", "brought by side\n")
        self.commit("side")
        git(self.repo, "switch", "-q", "main")
        self.write("plain.txt", "main changed\n")
        self.commit("main")
        subprocess.run(["git", "merge", "-q", "--no-ff", "--no-commit", "side"], cwd=self.repo, env={**os.environ, **GIT_ENV}, capture_output=True, check=True)

    def test_a_staged_merge_marks_every_file_equal_to_a_merge_parent_and_nothing_the_merge_changed_itself(self):
        self.merging()
        self.write("own.txt", "written during the merge\n")
        self.write("edited.txt", "one\ntwo\nTHREE\nfour\nfive\nsix\n")
        git(self.repo, "add", "-A")
        self.assertEqual(self.marks(), {"conf.txt": "parent", "side.txt": "parent", "own.txt": "", "edited.txt": ""})

    def test_a_pure_rename_is_moved_an_edited_rename_and_every_other_file_carry_nothing(self):
        git(self.repo, "mv", "moved.txt", "landed.txt")
        git(self.repo, "mv", "edited.txt", "reworked.txt")
        self.write("reworked.txt", "one\ntwo\nthree\nfour\nfive\nSIX\n")
        self.write("plain.txt", "changed\n")
        git(self.repo, "add", "-A")
        self.assertEqual(self.marks(), {"landed.txt": "moved", "moved.txt": "moved", "edited.txt": "", "reworked.txt": "", "plain.txt": ""})

    def test_without_merge_head_no_file_is_marked_parent_even_when_it_equals_another_branch(self):
        git(self.repo, "switch", "-q", "-c", "side")
        self.write("side.txt", "brought by side\n")
        self.commit("side")
        git(self.repo, "switch", "-q", "main")
        self.write("side.txt", "brought by side\n")
        git(self.repo, "add", "-A")
        self.assertEqual(self.marks(), {"side.txt": ""})

    def test_the_hub_keeps_a_known_provenance_refuses_another_and_digests_the_entry_as_before(self):
        entry = {"path": "a.txt", "status": "A", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -0,0 +1 @@\n+a", "note": ""}
        for mark in ("parent", "moved"):
            kept = diffs.diff_entry({**entry, "provenance": mark}, [])
            self.assertEqual(kept["provenance"], mark)
            self.assertEqual(foldreasons.file_digest(kept), foldreasons.file_digest(entry))
        self.assertNotIn("provenance", diffs.diff_entry(entry, []))
        with self.assertRaises(ToolError):
            diffs.diff_entry({**entry, "provenance": "trusted"}, [])


if __name__ == "__main__":
    unittest.main()
