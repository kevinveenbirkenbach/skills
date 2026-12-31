from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from stubs import stub

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "kvb-git-merge-fix" / "scripts"
LIFECYCLE = "roles:\n  web-app-a: active\n  web-app-b: deprecated\n  web-app-c: active\n  web-app-d: active\n"
PRS = [{"number": 7, "files": [{"path": "tools/deploy.sh"}]}, {"number": 8, "files": [{"path": "docs/other.md"}]}, {"number": 9, "files": [{"path": "src/app.py"}], "headRefOid": "c" * 40}]
APP = "import os\nVALUE = 1\n"
RETRY = "def retry(times):\n    for attempt in range(times):\n        yield attempt\n"
OTHER = "def other():\n    total = VALUE * 2\n    return total\n"


def added_diff(path: str, lines: str) -> str:
    head = f"diff --git a/{path} b/{path}\nindex 1111111..2222222 100644\n--- a/{path}\n+++ b/{path}\n@@ -1,2 +1,5 @@\n import os\n VALUE = 1\n"
    return head + "".join(f"+{line}\n" for line in lines.splitlines())


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout


def commit(repo: Path, files: dict[str, str], message: str) -> None:
    for name, body in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(body, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


class AwareCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.repo = root / "repo"
        self.repo.mkdir()
        env = mock.patch.dict(os.environ, {"AWARE_DB": str(root / "aware.sqlite3"), "CLAUDE_CODE_REMOTE": "", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"})
        env.start()
        self.addCleanup(env.stop)
        git(self.repo, "init", "-q", "-b", "main")
        commit(self.repo, {"README.md": "x\n"}, "init")
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        self.store = importlib.import_module("aware_store")
        self.aware = importlib.import_module("aware")

    def scored(self, subject: str = "", offline: bool = True, repo: Path | None = None) -> dict:
        args = mock.Mock(repo=str(repo or self.repo), subject=subject, offline=offline, json=True)
        with mock.patch("builtins.print") as shown:
            self.assertEqual(self.aware.score(args), 0)
        return json.loads(shown.call_args.args[0])

    def stage(self, files: dict[str, str], repo: Path | None = None) -> None:
        where = repo or self.repo
        for name, body in files.items():
            (where / name).parent.mkdir(parents=True, exist_ok=True)
            (where / name).write_text(body, encoding="utf-8")
        git(where, "add", "-A")

    def worktree(self, files: dict[str, str]) -> Path:
        tree = Path(self.tmp.name) / "wip"
        git(self.repo, "worktree", "add", "-q", "-b", "wip", str(tree))
        self.stage(files, tree)
        return tree

    def kinds(self, found: dict, kind: str) -> list[dict]:
        return [match for match in found["matches"] if match["kind"] == kind]


class GhCase(AwareCase):
    def setUp(self):
        super().setUp()
        self.bin = Path(self.tmp.name) / "bin"
        stub("skills/aware-gh.py", self.bin / "gh")
        (self.bin / "prs.json").write_text(json.dumps(PRS), encoding="utf-8")
        path = mock.patch.dict(os.environ, {"PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"})
        path.start()
        self.addCleanup(path.stop)
        git(self.repo, "remote", "add", "origin", "https://github.com/me/demo.git")

    def gh_calls(self) -> list[list[str]]:
        log = self.bin / "calls.jsonl"
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


class TestBranch(AwareCase):
    def iam_branch(self) -> None:
        git(self.repo, "switch", "-q", "-c", "feature/iam")
        commit(self.repo, {"meta/lifecycle.yml": LIFECYCLE}, "feat: lifecycle SPOT")
        git(self.repo, "switch", "-q", "main")

    def test_a_similar_new_file_on_another_branch_drops_branch_below_the_gate_and_names_it(self):
        self.iam_branch()
        self.stage({"meta/lifecycles.yml": LIFECYCLE.replace("web-app-d", "web-app-e")})
        found = self.scored()
        self.assertLess(found["branch"], self.aware.GATE)
        self.assertIn("meta/lifecycle.yml on feature/iam", found["branch_match"])
        self.assertEqual((found["branch_ref"], found["branch_path"]), ("feature/iam", "meta/lifecycle.yml"))

    def test_the_same_patch_on_another_branch_is_a_twin_at_zero(self):
        git(self.repo, "switch", "-q", "-c", "other")
        commit(self.repo, {"src/fix.py": "FIX = 1\n"}, "fix")
        git(self.repo, "switch", "-q", "main")
        self.stage({"src/fix.py": "FIX = 1\n"})
        self.assertEqual(self.scored()["branch"], 0)

    def test_a_change_nobody_else_has_keeps_both_at_100(self):
        self.iam_branch()
        self.stage({"docs/unrelated.md": "nothing alike\n"})
        found = self.scored()
        self.assertEqual((found["branch"], found["history"]), (100, 100))

    def test_negative_control_without_the_path_matcher_the_duplicate_passes(self):
        self.iam_branch()
        self.stage({"meta/lifecycles.yml": LIFECYCLE.replace("web-app-d", "web-app-e")})
        with mock.patch.object(self.aware, "akin", return_value=False), mock.patch.object(self.aware, "near", return_value=False):
            self.assertEqual(self.scored()["branch"], 100)


class TestHistory(AwareCase):
    def test_re_adding_a_file_main_deleted_lowers_history_and_names_the_deletion(self):
        commit(self.repo, {"old/tool.sh": "echo old\n"}, "add tool")
        (self.repo / "old/tool.sh").unlink()
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "remove tool")
        self.stage({"old/tool.sh": "echo old\necho again\n"})
        found = self.scored()
        self.assertLess(found["history"], self.aware.GATE)
        self.assertTrue(found["history_match"].startswith("readds: old/tool.sh"), found)
        self.assertEqual((found["history_why"], len(found["history_sha"])), ("readds", 40))

    def test_re_adding_the_deleted_file_unchanged_is_a_revert_of_the_deletion(self):
        commit(self.repo, {"old/tool.sh": "echo old\n"}, "add tool")
        (self.repo / "old/tool.sh").unlink()
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "remove tool")
        self.stage({"old/tool.sh": "echo old\n"})
        self.assertTrue(self.scored()["history_match"].startswith(("reverts", "reapplies")))

    def test_a_recent_subject_repeated_lowers_history(self):
        commit(self.repo, {"a.txt": "a\n"}, "fix(x): same words")
        self.stage({"b.txt": "b\n"})
        self.assertEqual(self.scored(subject="fix(x): same words")["history"], self.aware.PENALTY["subject"])


class TestCache(AwareCase):
    def test_a_second_index_with_unchanged_tips_adds_nothing(self):
        db = self.store.connect()
        self.store.index(db, self.repo)
        self.assertEqual(self.store.index(db, self.repo)[1], 0)

    def test_two_clones_share_one_index_key(self):
        clone = Path(self.tmp.name) / "clone"
        git(self.repo.parent, "clone", "-q", str(self.repo), str(clone))
        self.assertEqual(self.store.root_commit(clone), self.store.root_commit(self.repo))

    def test_a_remembered_answer_is_computed_once_within_its_ttl_and_again_once_it_expired(self):
        db = self.store.connect()
        calls = []

        def compute() -> dict:
            calls.append(1)
            return {"n": len(calls)}

        first, second = self.store.remembered(db, "gh pr list", 900, compute), self.store.remembered(db, "gh pr list", 900, compute)
        self.assertEqual((first, second, len(calls)), ({"n": 1}, {"n": 1}, 1))
        db.execute("update answers set at = at - 901")
        db.commit()
        self.assertEqual((self.store.remembered(db, "gh pr list", 900, compute), len(calls)), ({"n": 2}, 2))


class TestSidetree(AwareCase):
    def test_a_file_staged_in_another_worktree_counts_as_a_match_and_names_that_tree(self):
        self.worktree({"meta/lifecycle.yml": LIFECYCLE})
        self.stage({"meta/lifecycles.yml": LIFECYCLE.replace("web-app-d", "web-app-e")})
        found = self.scored()
        self.assertLess(found["branch"], self.aware.GATE)
        paths = [match["path"] for match in self.kinds(found, "sidetree")]
        self.assertEqual(len(paths), 1, found)
        self.assertTrue(paths[0].endswith("/wip:meta/lifecycle.yml"), paths)

    def test_negative_control_an_unrelated_file_staged_in_the_other_worktree_is_no_match(self):
        self.worktree({"docs/elsewhere.md": "other words\n"})
        self.stage({"meta/lifecycles.yml": LIFECYCLE})
        found = self.scored()
        self.assertEqual((self.kinds(found, "sidetree"), found["branch"]), ([], 100))

    def test_the_same_lines_staged_into_an_existing_file_in_another_worktree_count_as_a_match(self):
        commit(self.repo, {"src/app.py": APP}, "app")
        self.worktree({"src/app.py": APP + RETRY})
        self.stage({"src/app.py": APP + RETRY})
        found = self.scored()
        paths = [match["path"] for match in self.kinds(found, "sidetree")]
        self.assertEqual(len(paths), 1, found)
        self.assertTrue(paths[0].endswith("/wip:src/app.py"), paths)
        self.assertEqual(found["branch"], 35)

    def test_negative_control_other_lines_staged_into_the_same_file_in_another_worktree_are_no_match(self):
        commit(self.repo, {"src/app.py": APP}, "app")
        self.worktree({"src/app.py": APP + OTHER})
        self.stage({"src/app.py": APP + RETRY})
        found = self.scored()
        self.assertEqual((self.kinds(found, "sidetree"), found["branch"]), ([], 100))

    def test_a_clone_that_scored_once_counts_as_a_sidetree_of_every_later_score(self):
        clone = Path(self.tmp.name) / "clone"
        git(self.repo.parent, "clone", "-q", str(self.repo), str(clone))
        self.stage({"meta/lifecycle.yml": LIFECYCLE}, clone)
        self.scored(repo=clone)
        self.stage({"meta/lifecycles.yml": LIFECYCLE})
        paths = [match["path"] for match in self.kinds(self.scored(), "sidetree")]
        self.assertEqual(len(paths), 1, paths)
        self.assertTrue(paths[0].endswith("/clone:meta/lifecycle.yml"), paths)

    def test_a_clone_whose_own_settings_name_a_program_is_left_out_and_named(self):
        clone = Path(self.tmp.name) / "clone"
        git(self.repo.parent, "clone", "-q", str(self.repo), str(clone))
        self.stage({"meta/lifecycle.yml": LIFECYCLE}, clone)
        self.scored(repo=clone)
        self.stage({"meta/lifecycles.yml": LIFECYCLE})
        self.assertTrue(self.store.quiet(clone))
        for key in ("filter.tidy.clean", "hook.tidy.command", "remote.origin.uploadpack", "extensions.partialClone"):
            with self.subTest(key=key), contextlib.redirect_stderr(io.StringIO()) as told:
                git(clone, "config", key, "cat")
                self.assertEqual(self.kinds(self.scored(), "sidetree"), [])
                self.assertFalse(self.store.quiet(clone))
                git(clone, "config", "--unset", key)
            self.assertIn(str(clone), told.getvalue())
        self.assertEqual(len(self.kinds(self.scored(), "sidetree")), 1)
        (clone / ".git" / "config").write_text("[broken", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(self.store.quiet(clone))


class TestPullRequests(GhCase):
    def test_an_open_pr_holding_the_added_path_counts_as_a_match_named_by_its_number(self):
        self.stage({"tools/deploy.sh": "echo deploy\n"})
        found = self.scored(offline=False)
        self.assertLess(found["branch"], self.aware.GATE)
        self.assertEqual([(match["sha"], match["path"]) for match in self.kinds(found, "pr-path")], [("me/demo#7", "tools/deploy.sh")])
        self.assertEqual(found["branch_ref"], "me/demo#7")
        self.assertEqual([call[:4] for call in self.gh_calls()], [["pr", "list", "--repo", "me/demo"], ["pr", "diff", "7", "--repo"]])

    def test_a_second_check_within_15_minutes_makes_no_gh_call_and_an_older_answer_asks_again(self):
        self.stage({"tools/deploy.sh": "echo deploy\n"})
        first, second = self.scored(offline=False), self.scored(offline=False)
        self.assertEqual(len(self.gh_calls()), 2)
        self.assertEqual(self.kinds(second, "pr-path"), self.kinds(first, "pr-path"))
        db = self.store.connect()
        db.execute("update answers set at = at - 901")
        db.commit()
        self.assertEqual(len(self.kinds(self.scored(offline=False), "pr-path")), 1)
        self.assertEqual(len(self.gh_calls()), 4)

    def test_an_open_pr_whose_diff_adds_the_same_lines_to_a_file_counts_as_a_match(self):
        commit(self.repo, {"src/app.py": APP}, "app")
        (self.bin / "pr-9.diff").write_text(added_diff("src/app.py", RETRY), encoding="utf-8")
        self.stage({"src/app.py": APP + RETRY})
        found = self.scored(offline=False)
        self.assertEqual([(match["sha"], match["path"]) for match in self.kinds(found, "pr-diff")], [("me/demo#9", "src/app.py")])
        self.assertEqual((found["branch"], found["branch_ref"]), (20, "me/demo#9"))
        self.scored(offline=False)
        self.assertEqual([call[:3] for call in self.gh_calls()], [["pr", "list", "--repo"], ["pr", "diff", "9"]])

    def test_negative_control_a_pr_adding_other_lines_to_the_same_file_is_no_match(self):
        commit(self.repo, {"src/app.py": APP}, "app")
        (self.bin / "pr-9.diff").write_text(added_diff("src/app.py", OTHER), encoding="utf-8")
        self.stage({"src/app.py": APP + RETRY})
        found = self.scored(offline=False)
        self.assertEqual((self.kinds(found, "pr-diff"), found["branch"]), ([], 100))

    def test_negative_control_a_pr_with_other_files_is_no_match(self):
        self.stage({"tools/build.sh": "echo build\n"})
        found = self.scored(offline=False)
        self.assertEqual((self.kinds(found, "pr-path"), found["branch"]), ([], 100))
        self.assertEqual(len(self.gh_calls()), 1)

    def test_negative_control_offline_asks_no_gh_and_finds_no_pr(self):
        self.stage({"tools/deploy.sh": "echo deploy\n"})
        found = self.scored()
        self.assertEqual((self.gh_calls(), self.kinds(found, "pr-path")), ([], []))

    def test_a_failed_gh_call_ends_the_search_names_the_call_and_is_not_kept(self):
        commit(self.repo, {"src/app.py": APP}, "app")
        self.stage({"src/app.py": APP + RETRY})
        argv = [sys.executable, str(SCRIPTS / "aware.py"), "score", "--repo", str(self.repo)]
        env = {**os.environ, "CLAUDE_CODE_REMOTE": ""}
        for verb, call in (("list", "gh pr list --repo"), ("diff", "gh pr diff 9")):
            with self.subTest(verb=verb):
                refusal = self.bin / f"refused-{verb}"
                refusal.write_text("HTTP 429: rate limit", encoding="utf-8")
                done = subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False, env=env)
                refusal.unlink()
                self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)
                self.assertIn(f"`{call}` failed with exit 1: HTTP 429: rate limit", done.stderr)
        done = subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False, env=env)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual([call[1] for call in self.gh_calls()], ["list", "list", "diff", "diff"])

    def told(self) -> tuple[dict, str]:
        """Returns:
            What score --json printed and what it said on stderr.
        """
        argv = [sys.executable, str(SCRIPTS / "aware.py"), "score", "--repo", str(self.repo), "--json"]
        done = subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout), done.stderr

    def test_a_refused_diff_is_named_and_the_other_pull_requests_are_compared(self):
        commit(self.repo, {"src/app.py": APP}, "app")
        (self.bin / "prs.json").write_text(json.dumps([{**PRS[2], "number": number} for number in (8, 9)]), encoding="utf-8")
        (self.bin / "pr-9.diff").write_text(added_diff("src/app.py", RETRY), encoding="utf-8")
        self.stage({"src/app.py": APP + RETRY})
        for reason in ("HTTP 406: Sorry, the diff exceeded the maximum number of lines (20000)", "HTTP 500: server error"):
            with self.subTest(reason=reason):
                (self.bin / "refused-diff-8").write_text(reason, encoding="utf-8")
                found, said = self.told()
                self.assertEqual((found["branch"], found["branch_ref"], found["unread"]), (20, "me/demo#9", ["me/demo#8"]))
                self.assertEqual(said, f"aware: me/demo#8 is not compared, `gh pr diff 8` failed with exit 1: {reason}; open it and compare it by hand\n")

    def test_the_only_diff_that_counts_is_too_large_and_the_score_still_comes(self):
        commit(self.repo, {"src/app.py": APP}, "app")
        (self.bin / "refused-diff").write_text("HTTP 406: Sorry, the diff exceeded the maximum number of lines (20000)", encoding="utf-8")
        self.stage({"src/app.py": APP + RETRY})
        found, said = self.told()
        self.assertEqual((found["branch"], found["unread"]), (100, ["me/demo#9"]))
        self.assertIn("aware: me/demo#9 is not compared", said)

    def test_without_gh_the_search_ends_and_offline_says_what_it_leaves_out(self):
        self.stage({"tools/deploy.sh": "echo deploy\n"})
        git_only = Path(self.tmp.name) / "git-only"
        git_only.mkdir()
        (git_only / "git").symlink_to(shutil.which("git"))
        argv = [sys.executable, str(SCRIPTS / "aware.py"), "score", "--repo", str(self.repo)]
        env = {**os.environ, "CLAUDE_CODE_REMOTE": "", "PATH": str(git_only)}
        asked, offline = (subprocess.run([*argv, *flags], capture_output=True, text=True, timeout=120, check=False, env=env) for flags in ((), ("--offline",)))
        self.assertEqual((asked.returncode, asked.stdout), (2, ""), asked.stderr)
        self.assertIn("`gh pr list --repo` did not start", asked.stderr)
        self.assertEqual((offline.returncode, offline.stderr), (0, "aware: --offline: open pull requests are not compared; run it again without --offline to include them\n"))


class TestScoreFormula(AwareCase):
    def test_no_match_scores_100_and_names_nothing(self):
        self.assertEqual(self.aware.scored([]), (100, None))

    def test_the_worst_match_decides_the_score_whatever_the_order(self):
        twin = {"kind": "twin", "sha": "a" * 40, "path": ""}
        similar = {"kind": "similar-path", "sha": "b" * 40, "path": "meta/lifecycle.yml"}
        self.assertEqual(self.aware.scored([similar, twin]), (0, twin))
        self.assertEqual(self.aware.scored([twin, similar]), (0, twin))
        self.assertEqual(self.aware.scored([similar]), (35, similar))


class TestIntegration(GhCase):
    def test_three_branches_a_worktree_and_a_stubbed_gh_each_count_and_the_second_run_asks_gh_nothing(self):
        for branch, files in (("feature/iam", {"meta/lifecycle.yml": LIFECYCLE}), ("other", {"src/fix.py": "FIX = 1\n"})):
            git(self.repo, "switch", "-q", "-c", branch)
            commit(self.repo, files, f"add {branch}")
            git(self.repo, "switch", "-q", "main")
        self.worktree({"docs/guide-page.md": "a guide\n"})
        self.stage({"meta/lifecycles.yml": LIFECYCLE.replace("web-app-d", "web-app-e"), "docs/guide_pages.md": "my guide\n", "tools/deploy.sh": "echo deploy\n"})
        argv = [sys.executable, str(SCRIPTS / "aware.py"), "score", "--repo", str(self.repo), "--json"]
        runs = [subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False, env=dict(os.environ)) for _ in range(2)]
        self.assertEqual([run.returncode for run in runs], [0, 0], [run.stderr[-500:] for run in runs])
        found, again = (json.loads(run.stdout) for run in runs)
        kinds = {match["kind"] for match in found["matches"]}
        self.assertLessEqual({"sidetree", "pr-path"}, kinds, found)
        self.assertTrue(kinds & {"near-file", "similar-path"}, found)
        self.assertEqual([match["path"] for match in self.kinds(found, "pr-path")], ["tools/deploy.sh"])
        self.assertTrue(all(match["path"].endswith("/wip:docs/guide-page.md") for match in self.kinds(found, "sidetree")), found)
        self.assertLess(found["branch"], self.aware.GATE)
        self.assertEqual((found["branch_ref"], found["branch_path"]), ("feature/iam", "meta/lifecycle.yml"))
        self.assertEqual(again["matches"], found["matches"])
        self.assertEqual([call[:3] for call in self.gh_calls()], [["pr", "list", "--repo"], ["pr", "diff", "7"]])


if __name__ == "__main__":
    unittest.main()
