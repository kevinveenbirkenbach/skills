from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase, main, mock

from hub_support import LOGIN_SHELL_STUB, runner
from kvb_orchestrator import batches
from stubs import stub
from test_hub_match import MatchCase, git, merge_repo, move_head

shown_files, shown_merge, signing = runner.shown_files, runner.shown_merge, runner.signing
TASK = "operator/merge"
QUEUE = Path("/skills/queue.py")


def head_in(repo: Path) -> str:
    return git(repo, "rev-parse", "HEAD").strip()


def replaced(repo: Path, target: str) -> str:
    """Returns:
        The commit git merges in place of target from now on, since
        refs/replace names it.
    """
    git(repo, "checkout", "-q", "-b", "other", f"{target}^")
    (repo / "app.py").write_text("keep = 1\nplanted = 3\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "other")
    other = head_in(repo)
    git(repo, "checkout", "-q", "main")
    git(repo, "replace", target, other)
    return other


def cut_at(repo: Path, commit: str) -> None:
    (repo / ".git" / "shallow").write_text(f"{commit}\n", encoding="utf-8")


class MergeCase(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo, self.target = merge_repo(self.base)
        self.command = f"git merge --ff-only {self.target}"

    def job(self, command: str) -> dict:
        """Returns:
            The job the runner claims for command once its card was signed
            with the preview the runner builds now.
        """
        row = {"task": TASK, "command": command, "directory": str(self.repo), "head": None}
        return self.signed(row, shown_merge.preview(row, None))

    def signed(self, row: dict, preview: dict) -> dict:
        digest = shown_files.preview_hash(row, preview)
        item = signing.item_hash(signing.match_item(f"operator:{TASK}", digest))
        return {"id": "a" * 16, **row, "shown": {"command": row["command"], "head": preview["head"], "error": preview.get("error", ""), "hash": digest}, "proof": {"payload": {"items": [item]}}}


class TestRefusal(MergeCase):
    def test_the_merge_and_the_commit_tree_the_card_showed_start(self):
        tree = git(self.repo, "rev-parse", f"{self.target}^{{tree}}").strip()
        for command in (self.command, f"git commit-tree {tree} -p {head_in(self.repo)} -m x"):
            with self.subTest(command=command):
                self.assertIsNone(shown_merge.refusal(self.job(command), None))

    def test_another_command_than_the_card_showed_is_refused(self):
        job = self.job(self.command)
        for command in (f"git merge --ff-only {head_in(self.repo)}", f"git commit-tree {self.target} -p {self.target} -m x", "true"):
            with self.subTest(command=command):
                self.assertEqual(shown_merge.refusal({**job, "command": command}, None), shown_merge.OTHER)

    def test_a_merge_the_signature_does_not_name_is_refused(self):
        job = self.job(self.command)
        self.assertEqual(shown_merge.refusal({**job, "shown": {**job["shown"], "hash": "0" * 64}}, None), shown_merge.UNSIGNED)
        self.assertEqual(shown_merge.refusal({**job, "task": "operator/other"}, None), shown_merge.UNSIGNED)

    def test_a_job_that_says_it_in_another_shape_is_refused(self):
        job = self.job(self.command)
        for shown in ({"hash": job["shown"]["hash"]}, {**job["shown"], "files": []}, {**job["shown"], "head": None}, {**job["shown"], "error": None}):
            with self.subTest(shown=sorted(shown)):
                self.assertEqual(shown_merge.refusal({**job, "shown": shown}, None), shown_merge.MISSHAPEN)

    def test_a_history_cut_after_the_card_is_refused(self):
        job = self.job(self.command)
        cut_at(self.repo, self.target)
        self.assertEqual(shown_merge.refusal(job, None), shown_merge.CHANGED)


    def test_a_card_that_showed_an_error_starts_only_while_the_head_stays(self):
        row, head = {"task": TASK, "command": self.command, "directory": str(self.repo)}, head_in(self.repo)
        job = self.signed(row, {"kind": shown_merge.MERGE, "head": head, "error": "the preview passes the hub's bytes"})
        self.assertIsNone(shown_merge.refusal(job, None))
        moved = move_head(self.repo)
        self.assertEqual(shown_merge.refusal(job, None), shown_merge.MOVED.format(head[:12], moved[:12]))

    def test_an_error_the_signature_does_not_name_never_hides_a_change(self):
        job = self.job(self.command)
        self.assertEqual(shown_merge.refusal({**job, "shown": {**job["shown"], "error": "x"}}, None), shown_merge.CHANGED)


class TestSettingsOfTheRepository(MergeCase):
    def test_a_repository_that_names_programs_or_options_for_a_merge_never_runs_one(self):
        job = self.job(self.command)
        for name in ("filter.x.smudge", "merge.x.driver", "merge.ff", "hook.x.command", "gpg.program", "branch.main.mergeoptions", "core.editor", "core.worktree", "gc.recentobjectshook"):
            with self.subTest(setting=name):
                git(self.repo, "config", name, ".." if name == "core.worktree" else "false")
                reason = shown_merge.STEERED.format(self.repo, name)
                self.assertEqual(shown_merge.refusal(job, None), reason)
                self.assertEqual(shown_merge.preview({**job, "head": None}, None)["error"], reason)
                git(self.repo, "config", "--unset", name)
        self.assertIsNone(shown_merge.refusal(job, None))


class TestAfterTheWait(MergeCase):
    def run_row(self, job: dict, queue: Path | None) -> subprocess.CompletedProcess:
        host = runner.Host(str(stub(LOGIN_SHELL_STUB, self.base / "shell")), operator=None, council=None, markers=self.base, queue=queue)
        argv, env = runner.held({**job, "queue_kind": "operator"}, host, runner.desktop.Prepared(f"cd {self.repo}; {job['command']}; printf '%s' \"${{KVB_ROW_MERGE-unset}}\"", {"PATH": "/usr/bin:/bin"}))
        return subprocess.run(argv if queue is None else argv[-2:], env=env, capture_output=True, text=True, check=False)

    def test_the_signed_merge_runs_and_the_command_sees_nothing_of_the_check(self):
        done = self.run_row(self.job(self.command), QUEUE)
        self.assertEqual((done.returncode, done.stdout.endswith("unset"), head_in(self.repo)), (0, True, self.target), done.stderr)

    def test_a_merge_whose_repository_changed_while_it_waited_never_runs(self):
        job = self.job(self.command)
        self.assertIsNone(shown_merge.refusal(job, None))
        moved = move_head(self.repo)
        done = self.run_row(job, QUEUE)
        self.assertEqual((done.returncode, done.stderr.strip()), (1, shown_merge.MOVED.format(job["shown"]["head"][:12], moved[:12])))
        self.assertEqual(head_in(self.repo), moved)

    def test_the_signed_merge_starts_no_program_of_its_repository(self):
        program = stub("touch-ran.sh", self.repo / ".git" / "hooks" / "post-merge")
        ran = program.with_name("post-merge.ran")
        git(self.repo, "config", "core.fsmonitor", str(program))
        for queue in (QUEUE, None):
            with self.subTest(queue=queue):
                ran.unlink(missing_ok=True)
                done = self.run_row(self.job(self.command), queue)
                self.assertEqual((done.returncode, head_in(self.repo)), (0, self.target), done.stderr)
                git(self.repo, "-c", "core.fsmonitor=false", "reset", "-q", "--hard", "HEAD~1")
        self.assertFalse(ran.exists())

    def test_the_signed_merge_leaves_the_clean_up_of_its_repository_alone(self):
        host = runner.Host(str(stub(LOGIN_SHELL_STUB, self.base / "shell")), operator=None, council=None, markers=self.base, queue=None)
        argv, env = runner.held({**self.job(self.command), "queue_kind": "operator"}, host, runner.desktop.Prepared(f"cd {self.repo}; {self.command}", {"PATH": "/usr/bin:/bin", "GIT_TRACE": "1"}))
        done = subprocess.run(argv, env=env, capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, head_in(self.repo)), (0, self.target), done.stderr)
        self.assertIn("trace: built-in: git merge", done.stderr)
        self.assertNotIn("maintenance", done.stderr)

    def test_only_git_itself_is_a_merge_and_a_program_of_its_name_is_a_file_the_card_lists(self):
        other = stub(LOGIN_SHELL_STUB, self.base / "bin" / "git")
        env = stub(LOGIN_SHELL_STUB, self.base / "bin" / "env")
        for words in (f"/usr/bin/{self.command}", f"env {self.command}", f"/usr/bin/env -C {self.repo} {self.command}"):
            with self.subTest(words=words):
                self.assertIsNotNone(shown_merge.named(words, str(self.repo)))
        for program, words in ((other, f"{other}{self.command.removeprefix('git')}"), (env, f"{env} {self.command}")):
            with self.subTest(words=words):
                self.assertIsNone(shown_merge.named(words, str(self.repo)))
                self.assertIn(str(program), [entry["path"] for entry in shown_files.listed(words, str(self.repo), [])])

    def test_a_merge_never_starts_without_a_card_that_showed_it(self):
        host = mock.Mock(docker=None, rules=None)
        bare = {"id": "a" * 16, "task": TASK, "directory": str(self.repo), "shown": None, "proof": {"payload": {"items": [signing.item_hash(signing.match_item(f"operator:{TASK}", ""))]}}}
        for command in (
            self.command, "git merge main", f"/bin/{self.command}", f"env /bin/{self.command}", f"/opt/x/{self.command}", "git -c core.pager=cat merge main", "git -C . --no-pager merge main", f"cd {self.repo} && git merge main", "bash -c 'git merge main'",
            "git -c 'user.name=a b' merge main", f"git -c user.name='a b' merge {'a' * 40}", "git -C 'a b' commit-tree x", "git m\"erge\" main", "env -S'git merge main'", "env --split-string='git merge main'", "bash -c \"git -c 'user.name=a b' merge main\"",
        ):
            with self.subTest(command=command):
                self.assertEqual(runner.changed_since({**bare, "command": command}, host), shown_files.UNPREVIEWED)
        for command in ("git merge-base main main", "git log --merges", "git status", "git log merge", "echo merge"):
            with self.subTest(command=command):
                self.assertIsNone(runner.changed_since({**bare, "command": command}, host))

    def test_a_replaced_commit_never_brings_other_files_into_the_merge(self):
        self.replaced_merge(QUEUE)

    def test_nor_does_it_without_a_queue(self):
        self.replaced_merge(None)

    def replaced_merge(self, queue: Path | None) -> None:
        job = self.job(self.command)
        replaced(self.repo, self.target)
        self.assertIsNone(shown_merge.refusal(job, None))
        done = self.run_row(job, queue)
        self.assertEqual((done.returncode, (self.repo / "app.py").read_text(encoding="utf-8")), (0, "keep = 1\nadded = 2\n"), done.stderr)


class TestHubRelease(MatchCase):
    def setUp(self):
        super().setUp()
        self.repo, self.target = merge_repo(self.work)
        self.command = f"git merge --ff-only {self.target}"
        self.operator_row(TASK, self.command, str(self.repo))
        self.card(f"operator:{TASK}")

    def release(self, task: str) -> None:
        card = self.card(f"operator:{task}")
        entry = {"kind": "operator", "id": task, "verb": "approve", "label": "", "sha256": card["sha256"], "payload": card["hash"]}
        with mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], self.pin()))[0], 202)
            self.settle(lambda: self.httpd.hub.jobs.listed() != [])

    def ended(self) -> tuple[str, str]:
        self.run_runner(register=False)
        self.settle(lambda: self.httpd.hub.jobs.listed()[0]["status"] in ("done", "failed", "refused"))
        job = self.httpd.hub.jobs.listed()[0]
        return job["status"], job["output"]

    def test_a_card_signed_over_an_invented_diff_never_merges(self):
        head = head_in(self.repo)
        invented = {"task": TASK, "command": self.command, "head": head, "base": head, "target": self.target, "diff": []}
        self.assertEqual(self.post_json("/api/runner/previews", invented, self.client())[0], 200)
        self.release(TASK)
        status, output = self.ended()
        self.assertEqual((status, head_in(self.repo)), ("refused", head))
        self.assertIn(shown_merge.CHANGED, output)
        self.assertIsNone(self.httpd.hub.merge_previews.get(f"operator:{TASK}"))
        self.run_runner(register=False)
        self.assertNotEqual(self.httpd.hub.merge_previews.get(f"operator:{TASK}")["diff"], [])

    def test_the_hub_hands_on_the_merge_its_card_showed_and_it_runs(self):
        self.run_runner(register=False)
        self.release(TASK)
        (job,) = self.runner_jobs()
        self.assertTrue(shown_merge.is_merge(job))
        self.assertEqual((self.ended()[0], head_in(self.repo)), ("done", self.target))

    def test_after_a_refused_merge_the_card_shows_what_the_runner_finds_next(self):
        self.run_runner(register=False)
        self.release(TASK)
        moved = move_head(self.repo)
        self.assertEqual(self.ended()[0], "refused")
        self.run_runner(register=False)
        card = self.card(f"operator:{TASK}")
        self.assertEqual((card["stale"], card["merge"]["head"]), (False, moved))

    def test_a_hub_that_stops_right_after_booking_a_refusal_shows_a_fresh_card_once_it_is_back(self):
        self.run_runner(register=False)
        shown = self.httpd.hub.merge_previews.get(f"operator:{TASK}")["diff"]
        self.httpd.hub.merge_previews.change(f"operator:{TASK}", {"diff": []})
        self.release(TASK)
        (job,) = self.runner_jobs()
        self.httpd.hub.claim(job["id"], b'{"shown": true}')
        refused = {"output": shown_merge.CHANGED, "code": None, "refused": True}
        with mock.patch.object(type(self.httpd.hub), "ended", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.httpd.hub.report(job["id"], json.dumps(refused).encode())
        self.reopen()
        self.run_runner(register=False)
        self.assertEqual(self.httpd.hub.merge_previews.get(f"operator:{TASK}")["diff"], shown)
        self.assertFalse(self.card(f"operator:{TASK}")["stale"])

    def test_after_a_refused_row_the_card_still_says_that_its_file_changed(self):
        task, script = "operator/script", self.work / "run.sh"
        script.write_text("true\n", encoding="utf-8")
        self.operator_row(task, f"bash {script}", str(self.work))
        self.run_runner(register=False)
        self.release(task)
        script.write_text("false\n", encoding="utf-8")
        self.assertEqual(self.ended()[0], "refused")
        self.run_runner(register=False)
        self.assertTrue(self.card(f"operator:{task}")["stale"])

    def test_a_queued_merge_keeps_the_head_an_older_hub_compares(self):
        self.run_runner(register=False)
        self.release(TASK)
        self.assertEqual([job["head"] for job in self.httpd.hub.jobs.listed()], [head_in(self.repo)])


if __name__ == "__main__":
    main()
