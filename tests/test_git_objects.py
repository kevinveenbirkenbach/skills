from __future__ import annotations

import hashlib
import importlib
import subprocess
import zlib
from pathlib import Path
from unittest import main, mock

from merge_fixture import MergeFixture, staged_diff, staged_tree
from test_hub_operator_tasks import git

gitobjects = importlib.import_module("gitobjects")
signing = importlib.import_module("signing")


class TestKeptUnderAnotherName(MergeFixture):
    def swap(self, oid: str, kind: str, body: bytes) -> None:
        place = self.repo / ".git" / "objects" / oid[:2] / oid[2:]
        place.chmod(0o644)
        place.write_bytes(zlib.compress(b"%s %d\0" % (kind.encode("ascii"), len(body)) + body))

    def raw(self, kind: str, oid: str) -> bytes:
        return subprocess.run(["git", "cat-file", kind, oid], cwd=self.repo, capture_output=True, check=True).stdout

    def oid(self, name: str) -> str:
        return git(self.repo, "rev-parse", name).strip()

    def refused(self, call, *args) -> None:
        with self.assertRaisesRegex(staged_diff.DiffError, "other bytes"):
            call(*args)

    def test_a_staged_file_is_never_shown(self):
        self.swap(self.oid(":conf.txt"), "blob", b"harmless\n")
        self.refused(staged_diff.review_diff, self.repo, None)

    def test_a_staged_file_too_large_to_hold_is_never_shown(self):
        self.write("conf.txt", "x" * 100)
        git(self.repo, "add", "conf.txt")
        self.swap(self.oid(":conf.txt"), "blob", b"y" * 100)
        with mock.patch.object(staged_diff, "BLOB_LIMIT", 10):
            self.refused(staged_diff.review_diff, self.repo, None)

    def test_a_folder_never_hides_a_change(self):
        tree = self.oid(f"{self.side}^{{tree}}")
        self.swap(tree, "tree", self.raw("tree", f"{self.main}^{{tree}}"))
        self.refused(staged_diff.commit_tree_diff, self.repo, tree, [self.main], None)

    def test_a_commit_never_names_other_parents(self):
        base = self.oid(f"{self.main}~1")
        self.swap(self.main, "commit", self.raw("commit", self.main).replace(base.encode("ascii"), self.side.encode("ascii")))
        with self.assertRaisesRegex(signing.Refused, "other bytes|hash mismatch"):
            staged_tree.committed(self.repo, self.main)
        with self.assertRaisesRegex(signing.Refused, "other bytes|hash mismatch"):
            staged_tree.ancestor(self.repo, self.side, self.main)

    def test_a_merge_is_never_compared_with_other_files_of_a_parent(self):
        self.swap(self.oid(f"{self.side}:conf.txt"), "blob", b"a\nresolved\nc\n")
        self.refused(staged_diff.remerge_review, self.repo, self.tree, [self.main, self.side], None)

    def test_an_index_never_names_a_tree_its_entries_do_not_make(self):
        self.write("conf.txt", "shown\n")
        shown = git(self.repo, "hash-object", "-w", "conf.txt").strip()
        index = self.repo / ".git" / "index"
        body = index.read_bytes()[:-20].replace(bytes.fromhex(self.oid(":conf.txt")), bytes.fromhex(shown))
        index.write_bytes(body + hashlib.sha1(body, usedforsecurity=False).digest())
        self.assertEqual(self.oid(":conf.txt"), shown)
        with self.assertRaisesRegex(staged_diff.DiffError, "names a tree"):
            staged_diff.pinned_commit(self.repo)


class TestForgedTree(MergeFixture):
    def made(self, entries: list[tuple[str, str, str]]) -> str:
        body = b"".join(f"{mode} {name}\0".encode() + bytes.fromhex(oid) for mode, name, oid in entries)
        return subprocess.run(["git", "hash-object", "-t", "tree", "-w", "--stdin", "--literally"], cwd=self.repo, input=body, capture_output=True, check=True).stdout.decode("ascii").strip()

    def setUp(self):
        super().setUp()
        self.hidden = git(self.repo, "rev-parse", f"{self.side}:conf.txt").strip()
        self.shown = git(self.repo, "rev-parse", f"{self.main}:conf.txt").strip()

    def refused(self, words: str, entries: list[tuple[str, str, str]]) -> None:
        with self.assertRaisesRegex(staged_diff.DiffError, words):
            staged_diff.commit_tree_diff(self.repo, self.made(entries), [self.main], None)

    def test_a_file_named_twice_is_never_shown_as_one(self):
        self.refused("more than once", [("100644", "conf.txt", self.hidden), ("100644", "conf.txt", self.shown)])

    def test_a_folder_named_twice_or_as_a_file_too_is_refused(self):
        folder = self.made([("100644", "a.txt", self.shown)])
        self.refused("more than once", [("40000", "sub", folder), ("40000", "sub", self.made([("100644", "b.txt", self.shown)]))])
        self.refused("more than once", [("100644", "sub", self.hidden), ("40000", "sub", folder)])

    def test_a_tree_git_would_search_in_vain_is_refused(self):
        self.refused("order", [("100644", "z.txt", self.shown), ("100644", "conf.txt", self.hidden)])

    def test_a_folder_stands_where_git_puts_it(self):
        folder = self.made([("100644", "x", self.shown)])
        good = self.made([("100644", "a-b", self.shown), ("40000", "a", folder), ("100644", "a0", self.shown)])
        self.assertEqual(list(gitobjects.tree_paths(self.repo, good)), ["a-b", "a/x", "a0"])


class TestCheckedCopy(MergeFixture):
    def test_history_without_a_common_commit_has_no_merge_base(self):
        alone = self.commit_tree([self.main], "alone.txt", "alone\n")
        tree = git(self.repo, "rev-parse", f"{alone}^{{tree}}").strip()
        root = git(self.repo, "commit-tree", tree, "-m", "root").strip()
        with gitobjects.neutral_repo(self.repo, [self.main, root]) as bare:
            self.assertEqual(gitobjects.pair_bases(bare, self.main, root), [])

    def test_a_missing_commit_is_no_answer(self):
        base = git(self.repo, "rev-parse", f"{self.main}~1").strip()
        (self.repo / ".git" / "objects" / base[:2] / base[2:]).unlink()
        with self.assertRaises(signing.Refused):
            staged_tree.ancestor(self.repo, self.side, self.main)

    def test_the_automatic_merge_is_the_one_git_makes(self):
        parents = [self.main, self.side]
        made = subprocess.run(["git", "merge-tree", "--write-tree", "--no-messages", *parents], cwd=self.repo, capture_output=True, text=True, check=False)
        with gitobjects.neutral_repo(self.repo, parents) as bare:
            self.assertEqual(gitobjects.remerged(self.repo, bare, parents), made.stdout.split("\n", 1)[0])

    def test_two_merge_bases_merge_as_git_merges_them(self):
        first = self.commit_tree([self.main, self.side], "one.txt", "one\n")
        second = self.commit_tree([self.side, self.main], "two.txt", "two\n")
        made = subprocess.run(["git", "merge-tree", "--write-tree", "--no-messages", first, second], cwd=self.repo, capture_output=True, text=True, check=False)
        with gitobjects.neutral_repo(self.repo, [first, second]) as bare:
            self.assertEqual(len(gitobjects.pair_bases(bare, first, second)), 2)
            self.assertEqual(gitobjects.remerged(self.repo, bare, [first, second]), made.stdout.split("\n", 1)[0])

    def test_a_shallow_clone_previews_a_merge_as_git_does(self):
        for name in ("one", "two"):
            git(self.repo, "branch", name, self.commit_tree([self.main], name, name))
        clones = {depth: self.root / f"cut{depth}" for depth in ("1", "2")}
        for depth, cut in clones.items():
            git(self.root, "clone", "-q", "--depth", depth, "--no-single-branch", "--branch", "one", f"file://{self.repo}", str(cut))
        target = git(self.repo, "rev-parse", "two").strip()
        self.assertEqual(staged_diff.merge_preview(clones["2"], target, None)["base"], self.main)
        with self.assertRaises(staged_diff.DiffError):
            staged_diff.merge_preview(clones["1"], target, None)

    def test_the_copy_leaves_nothing_behind(self):
        with gitobjects.neutral_repo(self.repo, [self.main]) as bare:
            self.assertTrue(Path(bare, "objects").is_dir())
        self.assertFalse(bare.exists())


if __name__ == "__main__":
    main()
