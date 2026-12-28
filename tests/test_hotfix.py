"""Exercise kvb-git-hotfix: hotfix rows in the rasci register, pending, match and void."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from _hotfix_support import SIGNATURE, HotfixCase, load_hotfix
from stubs import stub


class TestSignatures(unittest.TestCase):
    def test_only_runaway_repeats_are_refused(self):
        hotfix = load_hotfix()
        for pattern in ("(a+)+", "(?:x|y+)*z", "((ab)*c)+", r"(\d{2,})+"):
            with self.subTest(pattern=pattern):
                self.assertEqual(hotfix.risk(pattern), hotfix.NESTED)
        for pattern in ("(a|a)*b", "(ab|a|b)*c", r"(\w|\d\d)+$", "([^x]|y)*z"):
            with self.subTest(pattern=pattern):
                self.assertEqual(hotfix.risk(pattern), hotfix.OVERLAP)
        for pattern in (
            r"(\d{1,3}\.){3}\d{1,3}", r"(\d{1,3}\.)+\d+", r"(ab)+ timeout \d+", "(foo|bar)+ failed",
            r"(\d|x)+", "(foo|fob)*x", "(?>a+)*b", "(a++)*b", "port (5432|5433) refused",
        ):
            with self.subTest(pattern=pattern):
                self.assertIsNone(hotfix.risk(pattern))


class TestBoundedChildren(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.hotfix = load_hotfix()

    def test_match_exits_2_when_the_search_worker_fails_never_no_match(self):
        rows = {"hotfix/x": {"stage": "pr", "signature": "x", "branch": "fix/x", "sha": "0" * 40, "origin": "o"}}
        register = types.SimpleNamespace(load=lambda: rows)
        for name, patch in (
            ("no interpreter", mock.patch.object(self.hotfix.sys, "executable", str(self.base / "absent"))),
            ("worker exits 3", mock.patch.object(self.hotfix, "SEARCH", "import sys; sys.exit(3)")),
            ("worker answers short", mock.patch.object(self.hotfix, "SEARCH", "print('ready')")),
        ):
            with self.subTest(name):
                out, err = io.StringIO(), io.StringIO()
                with (
                    patch,
                    contextlib.redirect_stdout(out),
                    contextlib.redirect_stderr(err),
                    self.assertRaises(SystemExit) as raised,
                ):
                    self.hotfix.cmd_match(register, argparse.Namespace(line="x", repo=None))
                self.assertEqual(raised.exception.code, 2, err.getvalue())
                self.assertEqual(out.getvalue(), "")
                self.assertIn("signature search worker", err.getvalue())

    def test_a_fetch_never_prompts_and_stops_after_fetch_seconds(self):
        wrapper = stub("skills/hotfix/git/record-prompt.sh", self.base / "bin" / "git")
        marker = self.base / "bin" / "git.prompt"
        began = time.monotonic()
        with (
            mock.patch.object(self.hotfix, "FETCH_SECONDS", 1),
            mock.patch.dict(os.environ, {"PATH": f"{wrapper.parent}:/usr/bin:/bin"}),
        ):
            result = self.hotfix.fetch(str(self.base))
        self.assertLess(time.monotonic() - began, 20)
        self.assertEqual((result.returncode, result.stderr), (124, "stopped after 1 s"))
        self.assertEqual(marker.read_text(encoding="utf-8"), "0")


class TestHotfix(HotfixCase):
    def test_rows_are_register_tasks_with_the_author_as_r_and_a(self):
        rows = self.rows()
        db = rows["hotfix/db"]
        keys = ("common_dir", "origin", "branch", "sha", "pr", "signature", "targets", "stage", "status", "roles")
        self.assertEqual(
            {key: db[key] for key in keys},
            {"common_dir": str(self.seed / ".git"), "origin": str(self.base / "origin"), "branch": "fix/db",
             "sha": self.fix, "pr": 12, "signature": SIGNATURE, "targets": ["test-deploy"], "stage": "merged",
             "status": "done", "roles": {"One": "RA"}},
        )
        self.assertNotIn("repo", db)
        lint = rows["hotfix/lint"]
        self.assertEqual((lint["sha"], lint["stage"], lint["status"], lint["pr"]), (self.lint, "pr", "running", 13))
        self.assertEqual(rows["hotfix/other"]["targets"], [])
        shown = "\n".join(self.rasci("show"))
        self.assertIn("| hotfix/lint | running | - | One |", shown)
        self.assertNotIn("hotfix/db", shown)

    def test_add_adopts_a_register_task_without_hotfix_fields_and_keeps_its_own(self):
        self.rasci("set", "hotfix/queued", "--title", "held for a gate", "--branch", "fix/q", "--workdir", str(self.work), "--status", "running")
        self.rasci("role", "hotfix/queued", "Two", "RA")
        before = self.rows()["hotfix/queued"]
        self.assertEqual(self.out("add", "queued", *self.flags({"--branch": "fix/q", "--status": "pr", "--pr": "1950"})),
                         ["added hotfix/queued"])
        row = self.rows()["hotfix/queued"]
        self.assertEqual((row["title"], row["workdir"], row["start"]), ("held for a gate", str(self.work), before["start"]))
        self.assertEqual((row["roles"]["One"], row["roles"]["Two"]), ("RA", "R"))
        self.assertEqual([party for party, letters in row["roles"].items() if "A" in letters], ["One"])
        self.assertEqual((row["branch"], row["stage"], row["pr"], row["sha"], row["status"]),
                         ("fix/q", "pr", 1950, self.lint, "running"))
        self.assertIn("hotfix/queued", "\n".join(self.out("pending", "--repo", str(self.seed))))
        self.assertEqual(self.out("update", "queued", "--status", "staged"), ["updated hotfix/queued"])
        self.rasci("set", "hotfix/elsewhere", "--branch", "fix/other")
        foreign = self.base / "foreign"
        self.git(self.base, "init", "-q", str(foreign))
        self.rasci("set", "hotfix/foreign", "--workdir", str(foreign))
        register = self.root / "rasci.json"
        kept = register.read_text(encoding="utf-8")
        for slug, branch, message in (("queued", "fix/q", "already in the register; move it on with update"),
                                      ("elsewhere", "fix/x", "works on fix/other, --branch says fix/x"),
                                      ("foreign", "fix/f", f"works in {foreign}, another repository than --repo")):
            with self.subTest(slug=slug):
                result = self.hotfix("add", slug, *self.flags({"--branch": branch}))
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
        self.assertEqual(register.read_text(encoding="utf-8"), kept)

    def test_an_adopted_task_takes_its_status_from_the_hotfix_and_keeps_open_key_results_open(self):
        self.rasci("set", "hotfix/ended", "--status", "done")
        self.assertIn("end", self.rows()["hotfix/ended"])
        self.out("add", "ended", *self.flags({"--branch": "fix/e", "--status": "pr"}))
        row = self.rows()["hotfix/ended"]
        self.assertEqual((row["status"], "end" in row), ("running", False))
        self.rasci("set", "hotfix/landed", "--status", "running")
        self.rasci("kr", "hotfix/landed", "add", "the deploy is green")
        self.out("add", "landed", *self.flags({"--branch": "fix/db", "--sha": self.fix, "--status": "merged"}))
        row = self.rows()["hotfix/landed"]
        self.assertEqual((row["stage"], row["status"], "end" in row), ("merged", "stopped", True))
        old = "2000-01-01T00:00:00+00:00"
        self.rasci("set", "hotfix/landed", "--end", old)
        self.rasci("kr", "hotfix/landed", "met", "1")
        self.assertEqual(self.out("update", "landed", "--status", "merged", "--sha", self.fix), ["updated hotfix/landed"])
        row = self.rows()["hotfix/landed"]
        self.assertEqual(row["status"], "done")
        self.assertNotEqual(row["end"], old)
        self.rasci("set", "hotfix/closed", "--status", "done", "--end", old)
        self.out("add", "closed", *self.flags({"--branch": "fix/db", "--sha": self.fix, "--status": "merged"}))
        archived = json.loads((self.root / "rasci-archive.json").read_text(encoding="utf-8"))
        self.assertEqual(("hotfix/closed" in self.rows(), archived["hotfix/closed"]["end"]), (False, old))

    def test_pending_reports_missing_and_open_hotfixes_of_the_repository(self):
        expected = [
            f"missing (merge main)\thotfix/db\tmerged\tfix/db\t{self.fix}\t#12",
            f"open, not merged\thotfix/lint\tpr\tfix/lint\t{self.lint}\t#13",
            "hotfix: 1 missing, 1 open",
        ]
        for repo in (self.work, self.feature):
            with self.subTest(repo=repo.name):
                result = self.hotfix("pending", "--repo", str(repo))
                self.assertEqual((result.returncode, result.stdout.splitlines()), (1, expected), result.stderr)
        self.assertEqual(self.out("pending", "--repo", str(self.seed)), [expected[1], "hotfix: 0 missing, 1 open"])
        self.assertEqual(self.sync(self.work, "work/side").returncode, 0)
        self.assertEqual(self.out("pending", "--repo", str(self.work)), [expected[1], "hotfix: 0 missing, 1 open"])
        copy = self.base / "copy"
        self.git(self.base, "clone", "-q", f"file://{self.origin}", str(copy))
        self.assertEqual(self.out("pending", "--repo", str(copy)), [expected[1], "hotfix: 0 missing, 1 open"])

    def test_update_resolves_the_sha_in_the_recorded_git_dir_or_an_explicit_clone(self):
        lone = self.base / "lone"
        self.git(self.base, "clone", "-q", str(self.origin), str(lone))
        sha = self.commit(lone, "lone.txt", "lone\n", "fix lone")
        self.out("add", "lone", *self.flags({"--repo": str(lone), "--branch": "fix/lone", "--sha": sha}))
        self.git(lone, "push", "-q", "origin", "HEAD:main")
        shutil.rmtree(lone)
        self.assertEqual(self.out("update", "lone", "--status", "pr", "--pr", "7"), ["updated hotfix/lone"])
        result = self.hotfix("update", "lone", "--status", "merged", "--sha", sha)
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"hotfix/lone: its git dir {lone / '.git'} is gone; pass --repo", result.stderr)
        result = self.hotfix("update", "lone", "--status", "merged", "--sha", sha, "--repo", str(self.other))
        self.assertEqual(result.returncode, 2)
        self.assertIn("is another repository than hotfix/lone's", result.stderr)
        self.out("update", "lone", "--status", "merged", "--sha", sha, "--repo", str(self.seed))
        row = self.rows()["hotfix/lone"]
        self.assertEqual((row["common_dir"], row["stage"], row["sha"], row["pr"]), (str(self.seed / ".git"), "merged", sha, 7))

    def squash_merged(self) -> tuple[str, str]:
        self.git(self.seed, "switch", "-q", "-c", "fix/sq")
        branch_sha = self.commit(self.seed, "sq.txt", "sq\n", "fix sq")
        self.git(self.seed, "switch", "-q", "main")
        self.out("add", "sq", *self.flags({"--branch": "fix/sq", "--sha": branch_sha, "--status": "pr",
                                            "--target": "test-sq"}))
        self.git(self.seed, "merge", "-q", "--squash", "fix/sq")
        self.git(self.seed, "commit", "-q", "-m", "fix sq, squashed")
        self.git(self.seed, "push", "-q", "origin", "main")
        return branch_sha, self.head(self.seed)

    def test_merged_needs_the_sha_as_it_sits_on_the_default_branch(self):
        branch_sha, squashed = self.squash_merged()
        result = self.hotfix("update", "sq", "--status", "merged")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--status merged needs --sha", result.stderr)
        for args in (
            ("update", "sq", "--status", "merged", "--sha", branch_sha),
            ("add", "sq2", *self.flags({"--branch": "fix/sq", "--sha": branch_sha, "--status": "merged"})),
        ):
            with self.subTest(args=args[0]):
                result = self.hotfix(*args)
                self.assertEqual(result.returncode, 2)
                self.assertIn(f"--sha {branch_sha} is not on origin/main", result.stderr)
        self.assertEqual(self.rows()["hotfix/sq"]["stage"], "pr")
        self.out("update", "sq", "--status", "merged", "--sha", squashed)
        self.assertEqual(self.rows()["hotfix/sq"]["sha"], squashed)

    def test_a_merged_sha_off_the_default_branch_warns_and_never_voids(self):
        branch_sha, squashed = self.squash_merged()
        self.out("update", "sq", "--status", "merged", "--sha", squashed)
        rows = self.rows()
        rows["hotfix/sq"]["sha"] = branch_sha
        self.write_rows(rows)
        for _ in range(2):
            self.assertEqual(self.sync(self.work, "work/side").returncode, 0)
            result = self.hotfix("void", "--repo", str(self.work), "--target", "test-sq")
            self.assertEqual((result.returncode, result.stdout), (0, ""))
            self.assertIn(f"hotfix/sq: {branch_sha} is not on origin/main", result.stderr)
        result = self.hotfix("pending", "--repo", str(self.work))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"not on origin/main\thotfix/sq\tmerged\tfix/sq\t{branch_sha}\t-", result.stdout.splitlines())

    def test_match_finds_hotfixes_by_their_signature(self):
        origin = str(self.base / "origin")
        self.assertEqual(
            self.out("match", "--line", "psql: connection refused to db at port 5432"),
            [f"hotfix/db\tmerged\tfix/db\t{self.fix}\t#12\t{origin}"],
        )
        self.assertEqual(
            self.out("match", "--line", "ruff: E501 line too long", "--repo", str(self.work)),
            [f"hotfix/lint\tpr\tfix/lint\t{self.lint}\t#13\t{origin}"],
        )
        result = self.hotfix("match", "--line", "all green")
        self.assertEqual((result.returncode, result.stdout), (1, "hotfix: no signature matches\n"))
        foreign = f"hotfix/other\tmerged\tfix/x\t{self.loose}\t-\t{self.base / 'other'}"
        result = self.hotfix("match", "--line", "disk full on /var", "--repo", str(self.work))
        self.assertEqual(
            (result.returncode, result.stdout.splitlines()),
            (1, [f"foreign\t{foreign}", "hotfix: no signature of this repository matches"]),
        )
        self.assertEqual(self.out("match", "--line", "disk full on /var", "--repo", str(self.other)), [foreign])

    def test_add_refuses_only_a_signature_that_backtracks_without_end(self):
        for pattern, reason in (("(a+)+", "repeats a group that repeats itself"),
                                ("(a|a)*b", "repeats an alternation whose branches can start alike")):
            with self.subTest(pattern=pattern):
                result = self.hotfix("add", "nest", *self.flags({"--signature": pattern}))
                self.assertEqual(result.returncode, 2)
                self.assertIn(reason, result.stderr)
        self.out("add", "plain", *self.flags({"--signature": r"(ab)+ timeout \d+"}))
        self.out("add", "address", *self.flags({"--signature": r"no route to (\d{1,3}\.){3}\d{1,3}"}))

    def test_match_names_a_signature_that_runs_too_long_and_searches_the_rest(self):
        rows = self.rows()
        rows["hotfix/slow"] = {**rows["hotfix/lint"], "signature": "(x+x+)+y"}
        rows["hotfix/tail"] = {**rows["hotfix/lint"], "signature": "x{40}"}
        self.write_rows(rows)
        began = time.monotonic()
        result = self.hotfix("match", "--line", "ruff: E501 " + "x" * 40, "--repo", str(self.work))
        self.assertLess(time.monotonic() - began, 30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [f"{task}\tpr\tfix/lint\t{self.lint}\t#13\t{self.base / 'origin'}"
                                                      for task in ("hotfix/lint", "hotfix/tail")])
        self.assertIn("hotfix/slow: signature '(x+x+)+y' still searched this line at the 3 s deadline, skipped",
                      result.stderr)

    def test_void_only_for_a_missing_merged_hotfix_of_the_targets(self):
        result = self.hotfix("void", "--repo", str(self.work), "--target", "test", "--target", "test-deploy")
        self.assertEqual((result.returncode, result.stdout), (3, f"void\thotfix/db\t{self.fix}\ttest-deploy\n"))
        result = self.hotfix("void", "--repo", str(self.work), "--target", "test-lint")
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        self.assertEqual(self.sync(self.work, "work/side").returncode, 0)
        self.assertEqual(self.hotfix("void", "--repo", str(self.work), "--target", "test-deploy").returncode, 0)

        self.git(self.seed, "switch", "-q", "-c", "fix/any")
        anything = self.commit(self.seed, "any.txt", "any\n", "fix any")
        self.git(self.seed, "push", "-q", "origin", "HEAD:main")
        self.out("add", "any", *self.flags({"--branch": "fix/any", "--sha": anything, "--status": "merged"}))
        for target in ("test-lint", "deploy"):
            with self.subTest(target=target):
                result = self.hotfix("void", "--repo", str(self.work), "--target", target)
                self.assertEqual((result.returncode, result.stdout), (3, f"void\thotfix/any\t{anything}\tall targets\n"))

    def test_test_star_targets_void_the_umbrella_and_a_deploy_needs_deploy(self):
        result = self.hotfix("void", "--repo", str(self.work), "--target", "test")
        self.assertEqual((result.returncode, result.stdout), (3, f"void\thotfix/db\t{self.fix}\ttest-deploy\n"))
        self.assertEqual(self.hotfix("void", "--repo", str(self.work), "--target", "deploy").returncode, 0)
        self.git(self.seed, "switch", "-q", "-c", "fix/deploy")
        rollout = self.commit(self.seed, "deploy.txt", "deploy\n", "fix deploy")
        self.git(self.seed, "push", "-q", "origin", "HEAD:main")
        self.out("add", "deploy", *self.flags({"--branch": "fix/deploy", "--sha": rollout, "--status": "merged",
                                                "--target": "deploy"}))
        result = self.hotfix("void", "--repo", str(self.work), "--target", "deploy")
        self.assertEqual((result.returncode, result.stdout), (3, f"void\thotfix/deploy\t{rollout}\tdeploy\n"))
        result = self.hotfix("void", "--repo", str(self.work), "--target", "test-lint")
        self.assertEqual((result.returncode, result.stdout), (0, ""))

    def test_pending_filters_by_targets_as_void_does(self):
        lint = f"open, not merged\thotfix/lint\tpr\tfix/lint\t{self.lint}\t#13"
        result = self.hotfix("pending", "--repo", str(self.work), "--target", "test-lint")
        self.assertEqual((result.returncode, result.stdout.splitlines()), (0, [lint, "hotfix: 0 missing, 1 open"]))
        result = self.hotfix("pending", "--repo", str(self.work), "--target", "deploy")
        self.assertEqual((result.returncode, result.stdout.splitlines()), (0, ["hotfix: 0 missing, 0 open"]))
        result = self.hotfix("pending", "--repo", str(self.work), "--target", "test")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"missing (merge main)\thotfix/db\tmerged\tfix/db\t{self.fix}\t#12", result.stdout)

    def test_invalid_input_exits_2_and_leaves_the_register_alone(self):
        register = self.root / "rasci.json"
        before = register.read_text(encoding="utf-8")
        for args in (
            ("add", "Bad Slug", *self.flags({})),
            ("add", "db", *self.flags({})),
            ("add", "x", *self.flags({"--repo": "seed"})),
            ("add", "x", *self.flags({"--repo": str(self.base / "home")})),
            ("add", "x", *self.flags({"--sha": "HEAD"})),
            ("add", "x", *self.flags({"--sha": "0" * 40})),
            ("add", "x", *self.flags({"--signature": "("})),
            ("add", "x", *self.flags({"--signature": " "})),
            ("add", "x", *self.flags({"--signature": "(a+)+"})),
            ("add", "x", *self.flags({"--branch": "a..b"})),
            ("add", "x", *self.flags({"--status": "done"})),
            ("add", "x", *self.flags({"--status": None})),
            ("add", "x", *self.flags({"--pr": "0"})),
            ("add", "x", *self.flags({"--target": "a b"})),
            ("update", "none", "--status", "pr"),
            ("update", "db", "--status", "merged", "--sha", "zzz"),
            ("update", "db", "--status", "merged"),
            ("update", "db", "--status", "pr", "--repo", "seed"),
            ("update", "db"),
            ("pending", "--repo", str(self.base / "absent")),
            ("pending", "--repo", str(self.base / "home")),
            ("match", "--line", "x", "--repo", str(self.base / "absent")),
            ("void", "--repo", str(self.work)),
            ("match",),
            ("sync", "--repo", str(self.work), "--task", "work/none"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.hotfix(*args).returncode, 2)
        self.assertEqual(register.read_text(encoding="utf-8"), before)

        self.rasci("set", "work/twin", "--branch", "line", "--base", "feature", "--workdir", str(self.feature))
        result = self.sync(self.work, "work/side")
        self.assertEqual(result.returncode, 2)
        self.assertIn("branch line has several bases in the register: work/line=main, work/twin=feature", result.stderr)


if __name__ == "__main__":
    unittest.main()
