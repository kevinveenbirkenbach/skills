from __future__ import annotations

import json
import shutil
import unittest

from _forks_support import FORK, ID, SILENT, UP, Fault, ForkCase


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestCheck(ForkCase):
    def status(self, code: int) -> tuple:
        row = self.rows(code, "check", "tool")[0]
        return row["status"], row["ahead"], row["behind"]

    def test_each_standing_is_told_apart_and_nothing_is_written(self):
        self.assertEqual(self.status(0), ("current", 0, 0))
        self.advance(UP, "a.txt", "a")
        self.assertEqual(self.status(0), ("behind", 0, 1))
        self.advance(FORK, "b.txt", "b")
        self.assertEqual(self.status(1), ("diverged", 1, 1))
        self.assertEqual(self.hub.writes, [])

    def test_a_fork_with_only_own_commits_is_ahead(self):
        self.advance(FORK, "b.txt", "b")
        self.assertEqual(self.status(0), ("ahead", 1, 0))

    def test_another_upstream_is_an_identity_problem_and_sync_leaves_the_fork_alone(self):
        self.advance(UP, "a.txt", "a")
        good = self.hub.parent
        cases = {
            "id": {**good, "id": ID + 1}, "name": {**good, "full_name": "thief/tool"}, "branch": {**good, "default_branch": "next"}, "gone": None,
        }
        for name, parent in cases.items():
            self.hub.parent = parent
            with self.subTest(case=name):
                row = self.rows(1, "sync", "tool")[0]
                self.assertEqual((row["status"], row["problem"]), ("unreadable", "identity"))
        self.assertEqual(self.hub.writes, [])

    def test_a_failed_read_is_unreadable(self):
        self.hub.broken = "git/ref/heads"
        row = self.rows(1, "check", "tool")[0]
        self.assertEqual((row["status"], row["problem"]), ("unreadable", "failed"))

    def test_active_is_a_push_to_a_work_branch_or_an_open_pull_request_or_listed(self):
        def names() -> list[str]:
            return [row["name"] for row in self.rows(0, "check", "--all")]

        self.assertEqual(names(), [])
        self.hub.pushes = [self.pushed_now("main"), {**self.pushed_now("feature/x"), "timestamp": "2001-01-01T00:00:00Z"}]
        self.assertEqual(names(), [])
        self.hub.pushes = [self.pushed_now("feature/x")]
        self.assertEqual(names(), ["tool"])
        self.hub.pushes, self.hub.theirs = [], 1
        self.assertEqual(names(), ["tool"])
        self.hub.theirs, self.pin["listed"] = 0, True
        self.assertEqual(names(), ["tool"])

    def test_an_active_fork_without_a_pin_is_shown_and_never_synced(self):
        self.hub.others = [{"name": "other", "fork": True, "default_branch": "main"}, {"name": "source", "fork": False, "default_branch": "main"}]
        self.hub.others_pushes = [self.pushed_now("feature/x")]
        rows = self.rows(1, "sync", "--all")
        self.assertEqual([(row["name"], row["problem"]) for row in rows], [("other", "unpinned")])
        self.assertEqual(self.hub.writes, [])

    def test_bad_settings_and_an_unknown_project_are_refused(self):
        self.assertEqual(self.call("check", "nobody").returncode, 2)
        self.assertEqual(self.call("check", "tool", GITHUB_TOKEN="").returncode, 2)
        for key, value in (("upstream", "robot/tool"), ("branch", "--force"), ("use", "always"), ("id", "7")):
            with self.subTest(key=key):
                self.settings["forks"] = {"tool": {**self.pin, key: value}}
                self.assertEqual(self.call("check", "tool").returncode, 2)


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestSync(ForkCase):
    def test_a_fork_that_is_only_behind_moves_forward_without_force(self):
        self.hub.git(FORK, "update-ref", "refs/heads/feature/x", self.first)
        new, before = self.advance(UP, "a.txt", "a"), self.refs(UP)
        self.assertEqual(self.rows(0, "sync", "tool")[0]["status"], "current")
        self.assertEqual(self.heads(), (new, new))
        self.assertEqual(self.hub.head(FORK, "feature/x"), self.first)
        self.assertEqual(self.refs(UP), before)
        self.assertEqual(self.hub.writes, [("PATCH", f"repos/{FORK}/git/refs/heads/main", {"sha": new, "force": False})])

    def test_a_commit_that_reaches_the_fork_meanwhile_survives(self):
        self.advance(UP, "a.txt", "a")
        self.hub.meanwhile = lambda: self.advance(FORK, "b.txt", "b")
        row = self.rows(1, "sync", "tool")[0]
        self.assertEqual((row["status"], row["ahead"]), ("diverged", 1))
        self.assertIn("not brought forward", row["reason"])

    def test_current_and_ahead_write_nothing(self):
        self.rows(0, "sync", "tool")
        self.advance(FORK, "b.txt", "b")
        self.assertEqual(self.rows(0, "sync", "tool")[0]["status"], "ahead")
        self.assertEqual(self.hub.writes, [])

    def test_a_diverged_fork_gets_one_pull_request_with_its_conflicts_and_no_merge(self):
        theirs, ours = self.advance(UP, "shared.txt", "theirs\n"), self.advance(FORK, "shared.txt", "ours\n")
        before = self.refs(UP)
        row = self.rows(1, "sync", "tool")[0]
        self.assertEqual(self.refs(UP), before)
        self.assertEqual((row["status"], row["conflicts"], row["pull"]), ("diverged", ["shared.txt"], "https://hub.test/robot/tool/pull/1"))
        self.rows(1, "sync", "tool")
        self.assertEqual((len(self.hub.pulls), self.heads(), self.hub.head(FORK, "sync/upstream")), (1, (theirs, ours), theirs))
        self.assertIn("shared.txt", self.hub.pulls[0]["body"])
        newer = self.advance(UP, "a.txt", "a")
        self.rows(1, "sync", "tool")
        self.assertEqual((len(self.hub.pulls), self.hub.head(FORK, "sync/upstream")), (1, newer))
        self.assertTrue(all(path.startswith(f"repos/{FORK}/") and "merge" not in path for _, path, _ in self.hub.writes))

    def test_a_diverged_fork_without_a_conflict_says_so(self):
        self.advance(UP, "a.txt", "a")
        self.advance(FORK, "b.txt", "b")
        self.assertEqual(self.rows(1, "sync", "tool")[0]["conflicts"], [])

    def test_a_pull_request_a_person_closed_stays_closed_until_the_upstream_moves(self):
        self.advance(UP, "a.txt", "a")
        self.advance(FORK, "b.txt", "b")
        self.rows(1, "sync", "tool")
        self.hub.pulls[0]["state"] = "closed"
        self.rows(1, "sync", "tool")
        self.assertEqual(len(self.hub.pulls), 1)
        self.advance(UP, "c.txt", "c")
        self.rows(1, "sync", "tool")
        self.assertEqual(len(self.hub.pulls), 2)


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestStart(ForkCase):
    def setUp(self):
        super().setUp()
        self.clone, self.path = self.root / "clone", self.root / "new"
        self.git(self.root, "clone", "-q", str(self.root / f"{FORK}.git"), str(self.clone))
        (self.clone / "shared.txt").write_text("not committed\n", encoding="utf-8")

    def start(self, branch: str):
        return self.call("start", "tool", "--clone", str(self.clone), "--branch", branch, "--path", str(self.path))

    def test_work_starts_at_the_new_upstream_and_local_work_stays(self):
        new = self.advance(UP, "a.txt", "a")
        done = self.start("feature/x")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["commit"], new)
        self.assertEqual((self.git(self.path, "rev-parse", "HEAD"), self.git(self.path, "status", "--porcelain")), (new, ""))
        self.assertEqual(self.heads(), (new, new))
        self.assertEqual((self.git(self.clone, "rev-parse", "main"), (self.clone / "shared.txt").read_text(encoding="utf-8")), (self.first, "not committed\n"))

    def test_an_own_commit_on_the_fork_is_not_carried_into_new_work(self):
        self.advance(FORK, "b.txt", "b")
        self.assertEqual(self.start("feature/x").returncode, 0)
        self.assertEqual(self.git(self.path, "rev-parse", "HEAD"), self.first)

    def refused(self, branch: str, reason: str) -> None:
        done = self.start(branch)
        self.assertEqual(done.returncode, 2)
        self.assertIn(reason, done.stderr)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.hub.writes, [])

    def test_a_diverged_or_foreign_or_unreadable_fork_is_refused_with_the_reason(self):
        self.advance(UP, "a.txt", "a")
        self.advance(FORK, "b.txt", "b")
        self.refused("feature/x", "tool is diverged")
        self.hub.broken = "compare"
        self.refused("feature/x", "HTTP 500")
        self.hub.parent = {**self.hub.parent, "full_name": "thief/tool"}
        self.refused("feature/x", "thief/tool")

    def test_a_taken_branch_or_a_clone_of_something_else_is_refused(self):
        self.refused("main", "default branch")
        self.git(self.clone, "branch", "feature/here")
        self.refused("feature/here", "exists already")
        self.hub.git(FORK, "update-ref", "refs/heads/feature/there", self.first)
        self.refused("feature/there", "exists already")
        self.git(self.clone, "remote", "set-url", "origin", "https://hub.test/someone/else.git")
        self.refused("feature/x", "no remote of tool")


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestUse(ForkCase):
    def use(self, commit: str, area: str) -> tuple[int, str]:
        done = self.call("use", "tool", "--commit", commit, "--current", self.first, "--area", area)
        answer = json.loads(done.stdout)
        self.assertEqual((answer["fallback"], answer["commit"]), (self.first, commit))
        self.assertEqual(self.hub.writes, [])
        return done.returncode, answer["answer"]

    def test_an_own_project_is_used_directly_and_a_foreign_one_only_when_this_commit_is_green(self):
        new = self.advance(UP, "a.txt", "a")
        self.assertEqual(self.use(new, "tool"), (0, "yes"))
        self.pin["use"] = "foreign"
        passed, failed = {"status": "completed", "conclusion": "success"}, {"status": "completed", "conclusion": "failure"}
        self.hub.checks[self.first] = [passed]
        self.assertEqual(self.use(new, "tool"), (1, "no"))
        for name, checks, states, runs, wanted in (
            ("green", [passed], [], [], (0, "yes")), ("red", [passed, failed], [], [], (1, "no")), ("running", [{"status": "queued", "conclusion": None}], [], [], (1, "no")),
            ("skipped", [{"status": "completed", "conclusion": "skipped"}], [], [], (1, "no")), ("status red", [passed], [{"state": "failure"}], [], (1, "no")),
            ("waits for approval", [passed], [], [{"status": "completed", "conclusion": "action_required"}], (1, "no")),
        ):
            self.hub.checks[new], self.hub.statuses[new], self.hub.runs[new] = checks, states, runs
            with self.subTest(case=name):
                self.assertEqual(self.use(new, "tool"), wanted)

    def test_protected_areas_paths_and_projects_need_the_operator(self):
        new = self.advance(UP, "a.txt", "a")
        for area in ("charter", "access", "secrets", "box", "deploy"):
            with self.subTest(area=area):
                self.assertEqual(self.use(new, area), (3, "needs the operator"))
        self.pin["use"] = "operator"
        self.assertEqual(self.use(new, "tool"), (3, "needs the operator"))
        self.pin["use"] = "own"
        for path in (
            "access.yml", "inner/SOUL.md", "secrets/a.txt", "roles/x/deploy/a.sh", "charter/a.md", "secrets.yml", "inner/access.yaml", "myvault.yaml", ".env.production",
            "inventory.yml", "deploy.sh", ".github/workflows/deploy-prod.yml", "x/credentials", "b/deploy",
        ):
            commit = self.advance(UP, path, "x")
            with self.subTest(path=path):
                self.assertEqual(self.use(commit, "tool"), (3, "needs the operator"))
            self.first = commit

    def test_a_guarded_word_inside_another_word_and_a_pattern_of_the_settings_are_told_apart(self):
        for path, wanted in (("src/environment.py", (0, "yes")), ("accessible/a.md", (0, "yes")), ("house/rules.md", (3, "needs the operator"))):
            self.pin["guarded"] = ["House/*"]
            commit = self.advance(UP, path, "x")
            with self.subTest(path=path):
                self.assertEqual(self.use(commit, "tool"), wanted)
                self.first = commit

    def test_a_commit_that_is_not_on_the_upstream_is_no_new_state(self):
        self.assertEqual(self.use(self.advance(FORK, "b.txt", "b"), "tool"), (1, "no"))
        self.assertEqual(self.use(self.first, "tool"), (1, "no"))


@unittest.skipUnless(shutil.which("git"), "git not installed")
class TestSchedule(ForkCase):
    def setUp(self):
        super().setUp()
        self.pin["listed"] = True

    def silent(self, command: str) -> None:
        self.assertEqual(json.loads(self.scheduled(command)), SILENT)

    def test_current_behind_ahead_and_a_forward_move_stay_silent(self):
        self.silent("check")
        self.advance(UP, "a.txt", "a")
        self.silent("check")
        self.silent("sync")
        self.advance(FORK, "b.txt", "b")
        self.silent("check")
        self.assertEqual(self.kept()["forks"]["tool"]["status"], "ahead")

    def test_a_conflict_is_told_once_until_the_fork_was_level_again(self):
        self.advance(UP, "shared.txt", "theirs\n")
        self.advance(FORK, "shared.txt", "ours\n")
        self.assertEqual(self.scheduled("sync"), "CONFLICT tool shared.txt https://hub.test/robot/tool/pull/1")
        self.silent("sync")
        self.silent("check")
        row = self.kept()["forks"]["tool"]
        self.assertEqual((row["conflicts"], row["pull"]), (["shared.txt"], "https://hub.test/robot/tool/pull/1"))
        self.hub.broken = "compare"
        self.silent("sync")
        self.hub.broken = ""
        self.silent("sync")
        level = self.hub.head(UP, "main")
        self.hub.share()
        self.hub.git(FORK, "update-ref", "refs/heads/main", level)
        self.silent("sync")
        self.advance(UP, "shared.txt", "again\n")
        self.advance(FORK, "b.txt", "b")
        self.assertEqual(self.scheduled("check"), "DIVERGED tool")

    def test_a_changed_upstream_is_told_once(self):
        self.hub.parent = {**self.hub.parent, "id": ID + 1}
        self.assertEqual(self.scheduled("sync"), "IDENTITY tool")
        self.silent("sync")

    def refuse(self) -> None:
        raise Fault(422)

    def test_a_move_that_github_refuses_is_told_once_until_the_fork_moved(self):
        for text in ("a", "b"):
            self.advance(UP, "a.txt", text)
            self.hub.meanwhile = self.refuse
            self.assertEqual(self.scheduled("sync"), "REFUSED tool")
            self.hub.meanwhile = self.refuse
            self.silent("sync")
            self.silent("check")
            self.silent("sync")
            self.assertEqual(self.kept()["forks"]["tool"]["status"], "current")

    def test_only_the_third_failed_read_in_a_row_is_told_and_known_commits_stay(self):
        self.silent("check")
        self.hub.broken = f"repos/{FORK}$"
        self.silent("check")
        self.silent("check")
        self.assertEqual(self.scheduled("check"), "UNREADABLE tool")
        self.silent("check")
        row = self.kept()["forks"]["tool"]
        self.assertEqual((row["failed"], row["fork_sha"]), (4, self.first))
        self.hub.broken = ""
        self.silent("check")
        self.assertEqual(self.kept()["forks"]["tool"]["failed"], 0)

    def test_a_foreign_state_file_is_refused_and_kept(self):
        self.state.parent.mkdir()
        self.state.write_text("{}", encoding="utf-8")
        self.assertEqual(self.call("check", "tool").returncode, 2)
        self.assertEqual(self.state.read_text(encoding="utf-8"), "{}")


if __name__ == "__main__":
    unittest.main()
