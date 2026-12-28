from __future__ import annotations

import os
import shutil
import tempfile
import unittest.mock

from _hotfix_support import HotfixCase, load_hotfix

mock = unittest.mock


class TestOriginUrls(unittest.TestCase):
    def test_spellings_of_one_repository_normalize_alike(self):
        hotfix = load_hotfix()
        top = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, top)
        for url in (
            "https://github.com/Org/Repo.git",
            "https://GitHub.com/org/REPO/",
            "git@github.com:Org/Repo.git",
            "ssh://git@github.com:22/Org/Repo.git/",
            "https://user@github.com/Org/Repo",
        ):
            with self.subTest(url=url):
                self.assertEqual(hotfix.normalized(url, top), "github.com/org/repo")
        self.assertEqual(hotfix.normalized("https://GitLab.com/Group/Sub/App.git", top), "gitlab.com/group/sub/app")
        self.assertEqual(hotfix.normalized("https://git.example.org/Org/Repo.git", top), "git.example.org/Org/Repo")
        for url in ("file:///srv/repo.git", "/srv/repo.git", "/srv/repo/"):
            with self.subTest(url=url):
                self.assertEqual(hotfix.normalized(url, top), os.path.realpath("/srv/repo"))
        parent = os.path.dirname(os.path.realpath(top))
        self.assertEqual(hotfix.normalized("../up.git", top), os.path.join(parent, "up"))
        self.assertEqual(hotfix.normalized("up", top), os.path.join(os.path.realpath(top), "up"))
        self.assertEqual(hotfix.normalized("", top), "")
        self.assertNotEqual(hotfix.normalized("git@github.com:Org/Other.git", top), "github.com/org/repo")

    def test_differing_origins_mean_different_repositories_even_in_one_git_dir(self):
        hotfix = load_hotfix()
        self.assertFalse(hotfix.same(("/x/.git", "github.com/a/x"), ("/x/.git", "github.com/b/y")))
        self.assertTrue(hotfix.same(("/x/.git", "github.com/a/x"), ("/y/.git", "github.com/a/x")))
        self.assertTrue(hotfix.same(("/x/.git", ""), ("/x/.git", "github.com/a/x")))
        self.assertFalse(hotfix.same(("/x/.git", ""), ("/y/.git", "github.com/a/x")))


class TestHotfix(HotfixCase):
    def test_a_row_outlives_the_worktree_it_was_recorded_in(self):
        self.git(self.work, "fetch", "-q", "origin")
        tree = self.base / "fixtree"
        self.git(self.work, "worktree", "add", "-q", "-b", "fix/tree", str(tree), "origin/main")
        sha = self.commit(tree, "tree.txt", "tree\n", "fix tree")
        self.out("add", "tree", *self.flags({"--repo": str(tree), "--branch": "fix/tree", "--sha": sha,
                                              "--target": "test-tree"}))
        self.git(tree, "push", "-q", "origin", "HEAD:main")
        self.git(self.work, "worktree", "remove", "--force", str(tree))
        self.assertEqual(self.out("update", "tree", "--status", "merged", "--sha", sha), ["updated hotfix/tree"])
        line = f"missing (merge main)\thotfix/tree\tmerged\tfix/tree\t{sha}\t-"
        copy = self.base / "copy"
        self.git(self.base, "clone", "-q", f"file://{self.origin}", str(copy))
        self.git(copy, "reset", "-q", "--hard", "HEAD~1")
        for repo in (self.work, self.feature, self.seed, copy):
            with self.subTest(repo=repo.name):
                result = self.hotfix("pending", "--repo", str(repo))
                self.assertEqual((result.returncode, result.stderr), (1, ""))
                self.assertIn(line, result.stdout.splitlines())
        result = self.hotfix("void", "--repo", str(copy), "--target", "test-tree")
        self.assertEqual((result.returncode, result.stdout), (3, f"void\thotfix/tree\t{sha}\ttest-tree\n"))

    def test_a_row_of_an_unknown_repository_is_named_on_stderr_and_changes_no_exit_code(self):
        rows = self.rows()
        legacy = {key: value for key, value in rows["hotfix/db"].items() if key not in ("common_dir", "origin")}
        rows["hotfix/legacy"] = {**legacy, "repo": str(self.base / "gone"), "targets": ["test-legacy"]}
        self.write_rows(rows)
        hint = (
            "hotfix/legacy: repository unknown (no origin URL, git dir - gone); record it with "
            f"`hotfix.py update legacy --status merged --sha {self.fix} --repo <clone>`"
        )
        result = self.hotfix("pending", "--repo", str(self.work))
        self.assertEqual(result.returncode, 1)
        self.assertIn(hint, result.stderr)
        self.assertIn(f"missing (merge main)\thotfix/db\tmerged\tfix/db\t{self.fix}\t#12", result.stdout)
        result = self.hotfix("void", "--repo", str(self.work), "--target", "test-lint")
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        self.assertIn(hint, result.stderr)
        self.assertEqual(self.hotfix("void", "--repo", str(self.work), "--target", "test-deploy").returncode, 3)
        self.out("update", "legacy", "--status", "merged", "--sha", self.fix, "--repo", str(self.work))
        result = self.hotfix("pending", "--repo", str(self.work))
        self.assertEqual((result.returncode, result.stderr), (1, ""))
        self.assertIn(f"missing (merge main)\thotfix/legacy\tmerged\tfix/db\t{self.fix}\t#12", result.stdout)

    def test_sync_without_an_origin_merges_local_branches_and_skips_the_fetch(self):
        lone = self.base / "lone"
        lone.mkdir()
        self.git(lone, "init", "-q", "-b", "main")
        self.commit(lone, "a.txt", "a\n", "init")
        self.git(lone, "switch", "-q", "-c", "line")
        self.commit(lone, "l1.txt", "l1\n", "line one")
        self.git(lone, "switch", "-q", "-c", "feat")
        self.commit(lone, "f.txt", "f\n", "feat")
        self.git(lone, "switch", "-q", "line")
        self.commit(lone, "l2.txt", "l2\n", "line two")
        self.git(lone, "switch", "-q", "main")
        self.commit(lone, "m.txt", "m\n", "main two")
        self.git(lone, "switch", "-q", "feat")
        self.rasci("set", "work/lone", "--branch", "feat", "--base", "line", "--workdir", str(lone))
        self.rasci("set", "work/loneline", "--branch", "line", "--base", "main", "--workdir", str(lone))
        result = self.sync(lone, "work/lone")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{lone} has no origin remote; pass --default <branch>", result.stderr)
        self.assertEqual(self.merges(self.sync(lone, "work/lone", "--default", "main")),
                         [["merged", "main"], ["merged", "line"]])
        for name in ("m.txt", "l2.txt", "f.txt"):
            self.assertTrue((lone / name).is_file(), name)

    def test_relative_origins_resolve_against_each_worktree(self):
        clones = []
        for name in ("p1", "p2"):
            clone = self.base / name / "app"
            clone.mkdir(parents=True)
            self.git(clone, "init", "-q", "-b", "main")
            self.git(clone, "remote", "add", "origin", "../up")
            clones.append((clone, self.commit(clone, "a.txt", f"{name}\n", "init")))
        (one, sha), (two, _) = clones
        self.out("add", "rel", *self.flags({"--repo": str(one), "--branch": "fix/rel", "--sha": sha,
                                             "--signature": "relative boom"}))
        self.assertEqual(self.rows()["hotfix/rel"]["origin"], str(self.base / "p1" / "up"))
        found = f"hotfix/rel\tstaged\tfix/rel\t{sha}\t-\t{self.base / 'p1' / 'up'}"
        self.assertEqual(self.out("match", "--line", "relative boom", "--repo", str(one)), [found])
        result = self.hotfix("match", "--line", "relative boom", "--repo", str(two))
        self.assertEqual((result.returncode, result.stdout.splitlines()[0]), (1, f"foreign\t{found}"))

    def test_another_origin_in_the_same_git_dir_is_another_repository(self):
        lint = f"hotfix/lint\tpr\tfix/lint\t{self.lint}\t#13\t{self.base / 'origin'}"
        self.assertEqual(self.out("match", "--line", "ruff: E501", "--repo", str(self.seed)), [lint])
        self.git(self.seed, "remote", "set-url", "origin", str(self.base / "elsewhere.git"))
        result = self.hotfix("match", "--line", "ruff: E501", "--repo", str(self.seed))
        self.assertEqual((result.returncode, result.stdout.splitlines()[0]), (1, f"foreign\t{lint}"))

    def test_origins_apply_insteadof_and_fold_case_on_caseless_hosts(self):
        first = self.base / "gh1"
        first.mkdir()
        self.git(first, "init", "-q", "-b", "main")
        self.git(first, "config", "url.https://github.com/.insteadOf", "gh:")
        self.git(first, "remote", "add", "origin", "gh:Org/App.git")
        sha = self.commit(first, "a.txt", "a\n", "init")
        self.out("add", "gh", *self.flags({"--repo": str(first), "--branch": "fix/gh", "--sha": sha,
                                            "--signature": "github boom"}))
        self.assertEqual(self.rows()["hotfix/gh"]["origin"], "github.com/org/app")
        second = self.base / "gh2"
        self.git(self.base, "clone", "-q", str(first), str(second))
        self.git(second, "remote", "set-url", "origin", "https://GitHub.com/ORG/app/")
        self.assertEqual(self.out("match", "--line", "github boom", "--repo", str(second)),
                         [f"hotfix/gh\tstaged\tfix/gh\t{sha}\t-\tgithub.com/org/app"])

    def test_a_funnel_clone_of_a_local_checkout_belongs_to_the_checkouts_upstream(self):
        funnel = self.base / "funnel"
        self.git(self.base, "clone", "-q", "--shared", str(self.seed), str(funnel))
        self.git(funnel, "config", f"url.{self.seed}.insteadOf", "gh:org/app")
        self.git(funnel, "remote", "set-url", "origin", "gh:org/app")
        sha = self.commit(funnel, "funnel.txt", "funnel\n", "fix funnel")
        self.out("add", "funnel", *self.flags({"--repo": str(funnel), "--branch": "fix/funnel", "--sha": sha,
                                                "--signature": "funnel boom", "--status": "pr", "--pr": "21"}))
        upstream = str(self.base / "origin")
        self.assertEqual(self.rows()["hotfix/funnel"]["origin"], upstream)
        self.assertEqual(self.out("match", "--line", "funnel boom", "--repo", str(self.seed)),
                         [f"hotfix/funnel\tpr\tfix/funnel\t{sha}\t#21\t{upstream}"])
        rows = self.rows()
        rows["hotfix/funnel"]["origin"] = str(self.seed)
        self.write_rows(rows)
        self.git(self.seed, "fetch", "-q", str(funnel), "HEAD")
        self.git(self.seed, "push", "-q", "origin", "FETCH_HEAD:refs/heads/main")
        self.out("update", "funnel", "--status", "merged", "--sha", sha, "--repo", str(self.seed))
        row = self.rows()["hotfix/funnel"]
        self.assertEqual((row["stage"], row["origin"], row["common_dir"]), ("merged", upstream, str(self.seed / ".git")))

    def test_only_the_top_level_of_a_checkout_is_followed_and_never_in_a_circle(self):
        one, two = self.base / "c1", self.base / "c2"
        for repo, other in ((one, two), (two, one)):
            repo.mkdir()
            self.git(repo, "init", "-q", "-b", "main")
            self.git(repo, "remote", "add", "origin", str(other))
        inner = self.seed / "inner"
        inner.mkdir()
        hotfix = load_hotfix()
        with mock.patch.dict(os.environ, self.env):
            self.assertEqual(hotfix.origin_url(str(one)), str(one))
            self.assertEqual(hotfix.upstream(str(inner)), str(inner))
            self.assertEqual(hotfix.upstream(str(self.seed)), str(self.base / "origin"))
            self.assertEqual(hotfix.upstream("github.com/org/app"), "github.com/org/app")


if __name__ == "__main__":
    unittest.main()
