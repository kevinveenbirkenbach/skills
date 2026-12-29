from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from _git_witness import program

REPO_ROOT = Path(__file__).resolve().parents[1]
RULE = REPO_ROOT / "skills" / "kvb-git-push" / "scripts" / "branch_rule.py"
spec = importlib.util.spec_from_file_location("branch_rule", RULE)
branch_rule = importlib.util.module_from_spec(spec)
spec.loader.exec_module(branch_rule)

URL = "git@github.com:acme/widget.git"
PUSH = f"approval.py push --worktree /wt --sha abc123 --tree t --url {URL} --branch {{branch}} --expected 0"


def pull(number: int, head: str, *paths: str) -> dict:
    return {
        "number": number,
        "headRefName": head,
        "files": [{"path": path} for path in paths],
    }


def row(branch: str, reason: str = "ship it") -> str:
    return f"operator.py add slug --reason '{reason}' --command '{PUSH.format(branch=branch)}'"


def event(command: str) -> str:
    return json.dumps({"tool_input": {"command": command}, "cwd": "/wt"})


class Hook(unittest.TestCase):
    def call(self, command: str, pulls=(), files=("a.py",), gh_fails: bool = False):
        def fake_run(argv, cwd=None):
            if gh_fails and argv[0] == "gh":
                raise branch_rule.Unreachable("no network")
            if argv[:3] == ["gh", "repo", "view"]:
                return json.dumps({"defaultBranchRef": {"name": "main"}})
            if argv[:3] == ["gh", "pr", "list"]:
                return json.dumps(list(pulls))
            if argv[0] == "git":
                return "\n".join(files)
            raise AssertionError(argv)

        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.object(branch_rule, "run", fake_run),
            mock.patch("sys.stdin", io.StringIO(event(command))),
            mock.patch("sys.stdout", out),
            mock.patch("sys.stderr", err),
        ):
            code = branch_rule.cmd_hook(None)
        return code, out.getvalue(), err.getvalue()

    def test_a_stacked_base_is_refused_and_names_the_pr(self):
        code, _out, err = self.call(
            "gh pr create --base feat/x --title t", [pull(7, "feat/x")]
        )
        self.assertEqual(code, 2)
        self.assertIn("stacked on PR #7", err)
        self.assertIn("One implementation, one PR", err)

    def test_the_default_base_and_a_missing_base_pass(self):
        for command in (
            "gh pr create --base main",
            "gh pr create -B main --title t",
            "gh pr create --title t",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.call(command), (0, "", ""))

    def test_a_stacked_base_inside_a_row_command_is_refused(self):
        code, _, err = self.call(
            "operator.py add s --command 'gh pr create --base feat/x'",
            [pull(7, "feat/x")],
        )
        self.assertEqual(code, 2)
        self.assertIn("#7", err)

    def test_a_new_branch_overlapping_an_open_pr_is_refused_with_pr_and_files(self):
        code, _, err = self.call(
            row("fix/new"),
            [pull(9, "feat/other", "a.py", "z.py")],
            files=("a.py", "b.py"),
        )
        self.assertEqual(code, 2)
        self.assertIn("PR #9: a.py", err)
        self.assertNotIn("b.py", err)

    def test_deploys_alone_reason_lets_an_overlap_through(self):
        code, out, err = self.call(
            row("fix/new", "deploys alone: needs no other PR"),
            [pull(9, "feat/other", "a.py")],
        )
        self.assertEqual((code, out, err), (0, "", ""))

    def test_an_empty_deploys_alone_reason_does_not_count(self):
        code, _, _ = self.call(
            row("fix/new", "deploys alone:"), [pull(9, "feat/other", "a.py")]
        )
        self.assertEqual(code, 2)

    def test_a_new_branch_without_overlap_passes(self):
        self.assertEqual(
            self.call(row("fix/new"), [pull(9, "feat/other", "z.py")]), (0, "", "")
        )

    def test_a_push_to_an_open_prs_head_passes_despite_overlap(self):
        self.assertEqual(
            self.call(row("feat/other"), [pull(9, "feat/other", "a.py")]), (0, "", "")
        )

    def test_unreachable_github_asks_and_never_denies_or_allows_silently(self):
        for command in (row("fix/new"), "gh pr create --base feat/x"):
            with self.subTest(command=command):
                code, out, err = self.call(command, gh_fails=True)
                answer = json.loads(out)["hookSpecificOutput"]
                self.assertEqual(
                    (code, err, answer["permissionDecision"]), (0, "", "ask")
                )
                self.assertIn("no network", answer["permissionDecisionReason"])

    def test_other_commands_exit_silently_without_any_call(self):
        def boom(*_args, **_kwargs):
            raise AssertionError("network call")

        for command in (
            "ls -la",
            "git push origin main",
            "gh pr view 3",
            "operator.py add s --command 'make test'",
        ):
            with (
                self.subTest(command=command),
                mock.patch.object(branch_rule, "run", boom),
                mock.patch("sys.stdin", io.StringIO(event(command))),
                mock.patch("sys.stdout", io.StringIO()) as out,
            ):
                self.assertEqual(branch_rule.cmd_hook(None), 0)
                self.assertEqual(out.getvalue(), "")


class ForeignRepository(unittest.TestCase):
    def test_a_missing_object_is_not_fetched_by_a_program_the_repository_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, repo = Path(tmp), Path(tmp) / "repo"
            env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

            def git(*args: str) -> str:
                return subprocess.run(["git", *args], cwd=repo, env=env, capture_output=True, text=True, check=True).stdout.strip()

            subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
            (repo / "a").write_text("a", encoding="utf-8")
            git("add", "a")
            git("commit", "-qm", "one")
            (repo / "b").write_text("b", encoding="utf-8")
            git("add", "b")
            git("commit", "-qm", "two")
            head, tree = git("rev-parse", "HEAD"), git("rev-parse", "HEAD^{tree}")
            git("update-ref", "refs/heads/main", "HEAD~1")
            self.assertEqual(branch_rule.changed_files(str(repo), "main", head), {"b"})
            (repo / ".git" / "objects" / tree[:2] / tree[2:]).unlink()
            for name, value in (("core.repositoryformatversion", "1"), ("extensions.partialclone", "origin"), ("remote.origin.promisor", "true"),
                                ("remote.origin.url", str(repo)), ("remote.origin.uploadpack", str(program(base)))):
                git("config", "--local", name, value)
            with self.assertRaises(branch_rule.Unreachable):
                branch_rule.changed_files(str(repo), "main", head)
            self.assertFalse((base / "started").exists())


if __name__ == "__main__":
    unittest.main()
