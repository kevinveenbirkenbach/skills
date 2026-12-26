from __future__ import annotations

import hashlib
import importlib
import os
import shlex
import subprocess
from pathlib import Path
from unittest import main, mock

from test_hook_exec_hardening import (
    ALLOW,
    GIT_ENV,
    Isolated,
    Repos,
    Scratch,
    git,
    shown,
    stage_a,
)
from test_hub_open_before_grant import LINES, ROUND_14, ROUND_15, SIGNED_LINES

git_lines = importlib.import_module("git_lines")
gitobjects = importlib.import_module("gitobjects")
passkey = importlib.import_module("passkey")
permission_hook = importlib.import_module("permission_hook")
staged_diff = importlib.import_module("staged_diff")


class TestPermissionHookGit(Isolated):
    def setUp(self):
        super().setUp()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "base.txt").write_text("one\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        (self.repo / "base.txt").write_text("two\n", encoding="utf-8")
        (self.repo / "added.txt").write_text("fresh\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        self.ask = {"tool": "Bash", "command": "git commit -m x", "cwd": str(self.repo), "session": "s", "agent": ""}

    def hook_path(self) -> tuple[str | None, dict, dict | None]:
        pinned, shown = permission_hook.commit_diff(self.ask, None)
        return pinned, shown, permission_hook.bound(ALLOW, self.ask, pinned)

    def assert_clean_run(self) -> None:
        _, shown, chosen = self.hook_path()
        self.assertEqual(([entry["path"] for entry in shown["diff"]], chosen), (["added.txt", "base.txt"], ALLOW))
        self.assertEqual(self.ran(), [])

    def test_a_planted_post_index_change_hook_never_runs(self):
        self.probe(self.repo / ".git" / "hooks" / "post-index-change", "planted/mark.sh")
        self.assert_clean_run()

    def test_a_planted_core_hooks_path_never_runs(self):
        hooks = self.root / "planted-hooks"
        for name in ("post-index-change", "pre-commit", "reference-transaction"):
            self.probe(hooks / name, "planted/mark.sh")
        git(self.repo, "config", "core.hooksPath", str(hooks))
        self.assert_clean_run()

    def test_a_hook_the_repository_config_names_never_runs(self):
        for event in ("post-index-change", "reference-transaction"):
            git(self.repo, "config", f"hook.planted-{event}.command", str(self.probe(self.root / f"by-config-{event}", "planted/mark.sh")))
            git(self.repo, "config", f"hook.planted-{event}.event", event)
            git(self.repo, "config", f"hook.{event}.enabled", "true")
        head = git(self.repo, "rev-parse", "HEAD").strip()
        self.assertEqual(self.ran(), [])
        git(self.repo, "update-ref", "refs/heads/control", head)
        git(self.repo, "update-index", "--add", "--cacheinfo", f"100644,{git(self.repo, 'rev-parse', 'HEAD:base.txt').strip()},late.txt")
        self.assertEqual(len(self.ran()), 2)
        for path in self.ran():
            path.unlink()
        gitobjects.git(self.repo, ["update-ref", "refs/heads/signed", head], None)
        gitobjects.git(self.repo, ["write-tree"], None)
        self.assertEqual(self.ran(), [])

    def test_a_planted_git_earlier_on_path_never_runs(self):
        planted = self.probe(self.root / "bin" / "git", "planted/mark-exec.sh")
        with mock.patch.dict(os.environ, {"PATH": f"{planted.parent}{os.pathsep}{os.environ['PATH']}"}):
            self.assert_clean_run()

    def test_the_hook_path_leaves_the_index_file_untouched(self):
        index = self.repo / ".git" / "index"
        before = (index.read_bytes(), index.stat().st_mtime_ns)
        self.hook_path()
        self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)

    def test_the_binding_changes_with_the_staged_tree_and_only_with_it(self):
        pinned = staged_diff.binding(self.repo)
        self.assertEqual(staged_diff.bound_diff(self.repo, pinned, None), staged_diff.review_diff(self.repo, None))
        (self.repo / "added.txt").write_text("unstaged\n", encoding="utf-8")  # nocheck: clean.embedded-code -- plain text whose file mode the test changes
        git(self.repo, "status", "--porcelain")
        self.assertEqual(staged_diff.binding(self.repo), pinned)
        git(self.repo, "add", "added.txt")
        content = staged_diff.binding(self.repo)
        self.assertNotEqual(content, pinned)
        with self.assertRaises(staged_diff.DiffError):
            staged_diff.bound_diff(self.repo, pinned, None)
        (self.repo / "added.txt").chmod(0o755)
        git(self.repo, "add", "added.txt")
        self.assertNotIn(staged_diff.binding(self.repo), (pinned, content))
        (self.repo / "added.txt").write_text("fresh\n", encoding="utf-8")  # nocheck: clean.embedded-code -- plain text whose file mode the test changes
        (self.repo / "added.txt").chmod(0o644)
        git(self.repo, "add", "added.txt")
        self.assertEqual(staged_diff.binding(self.repo), pinned)

    def test_an_index_with_unmerged_paths_has_no_binding(self):
        oid = git(self.repo, "hash-object", "-w", "base.txt").strip()
        entries = f"0 {'0' * len(oid)}\tbase.txt\n100644 {oid} 1\tbase.txt\n100644 {oid} 2\tbase.txt\n"
        subprocess.run(["git", "update-index", "--index-info"], cwd=self.repo, input=entries, env={**os.environ, **GIT_ENV}, check=True, capture_output=True, text=True)
        with self.assertRaises(staged_diff.DiffError):
            staged_diff.binding(self.repo)


class TestShellLinesReachingGit(Repos):
    def ask(self, repo: Path, command: str) -> dict:
        return {"tool": "Bash", "command": command, "cwd": str(repo), "session": "s", "agent": ""}

    def test_the_hook_refuses_exactly_the_lines_the_page_refuses(self):
        repo = self.fresh("lines")
        stage_a(repo)
        found = {command: permission_hook.unapprovable(self.ask(repo, command)) for command in LINES}
        self.assertEqual(found, {command: command not in SIGNED_LINES for command in LINES})
        self.assertIsNone(permission_hook.bound(ALLOW, self.ask(repo, "git commi\\t -am x"), None))

    def test_the_round_14_lines_are_unapprovable_and_the_reviewed_commit_still_becomes_a_tree_commit(self):
        repo = self.fresh("round14")
        stage_a(repo)
        self.assertEqual([command for command in ROUND_14 if not permission_hook.unapprovable(self.ask(repo, command))], [])
        command = 'git commit --no-verify -m "fix: thing" --trailer "Created-with: https://s.veen.world/skills"'
        ask = self.ask(repo, command)
        pinned, _ = permission_hook.commit_diff(ask, None)
        grant = {"ask": "0" * 16, "salt": "1" * 64, "proof": {}, "port": 1, "approvers": "/a", "replay": "/r/hook.json"}
        words = shlex.split(permission_hook.reviewed_commit({"tool_input": {"command": command}}, ask, pinned, grant)["updatedInput"]["command"])
        self.assertEqual((permission_hook.unapprovable(ask), words[2], words[words.index("--tree") + 1]), (False, "tree-commit", pinned["tree"]))

    def test_the_round_15_lines_are_unapprovable_and_a_bare_remote_show_is_not(self):
        repo = self.fresh("round15")
        self.assertEqual(([command for command in ROUND_15 if not permission_hook.unapprovable(self.ask(repo, command))], git_lines.git_grant("git remote show", str(repo))), ([], "remote"))

    def test_a_granted_read_only_git_call_runs_hardened_so_a_planted_hook_never_runs(self):
        repo = self.fresh("hardened")
        self.probe(repo / ".git" / "hooks" / "post-index-change", "planted/mark.sh")
        hook = {"tool_name": "Bash", "tool_input": {"command": "git status", "description": "look"}}
        chosen = permission_hook.hardened(hook, self.ask(repo, "git status"))
        os.utime(repo / "a.txt", ns=(1, 1))
        subprocess.run(shlex.split(chosen["updatedInput"]["command"]), cwd=repo, env={**os.environ, **GIT_ENV}, check=True, capture_output=True)
        self.assertEqual((chosen["updatedInput"]["description"], self.ran()), ("look", []))
        os.utime(repo / "a.txt", ns=(2, 2))
        git(repo, "status")
        self.assertEqual(len(self.ran()), 1)
        plain = {"tool_name": "Bash", "tool_input": {"command": "make deploy"}}
        self.assertEqual((permission_hook.hardened(plain, self.ask(repo, "make deploy")), git_lines.hardened_line("git commit -m x")), (ALLOW, None))

    def test_a_granted_read_only_git_call_never_runs_a_planted_external_diff_or_textconv_driver(self):
        repo = self.fresh("drivers")
        (repo / ".gitattributes").write_text("*.txt diff=conv\n", encoding="utf-8")
        (repo / "a.txt").write_text("two\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "convert")
        (repo / "a.txt").write_text("three\n", encoding="utf-8")
        git(repo, "stash", "-q")
        (repo / "a.txt").write_text("four\n", encoding="utf-8")
        git(repo, "config", "diff.external", str(self.probe(self.root / "external-diff", "planted/mark.sh")))
        git(repo, "config", "diff.conv.textconv", str(self.probe(self.root / "textconv", "planted/mark.sh")))
        planted = ("git diff", "git log -p -1", "git -P log -p -1", "git show", "git --no-pager show HEAD", "git blame a.txt", "git stash list -p")
        quiet = ("git status", "git diff-tree -p HEAD", "git stash show -p", "git grep -e two HEAD", "git remote -v", "git branch --list")
        for command in planted:
            with self.subTest(command=command):
                self.assertNotEqual(self.drive(repo, command)[1], [])
                self.assertEqual(self.drive(repo, git_lines.hardened_line(command)), (0, []))
        for command in quiet:
            with self.subTest(command=command):
                self.assertEqual(self.drive(repo, git_lines.hardened_line(command)), (0, []))

    def test_a_granted_read_only_git_call_never_lazy_fetches_through_a_planted_promisor_upload_pack(self):
        repo = self.fresh("promisor")
        git(repo, "config", "core.repositoryformatversion", "1")
        git(repo, "config", "extensions.partialClone", "origin")
        git(repo, "config", "remote.origin.promisor", "true")
        git(repo, "config", "remote.origin.url", str(self.root))
        git(repo, "config", "remote.origin.uploadpack", str(self.probe(self.root / "upload-pack", "planted/mark.sh")))
        missing = "1" * 40
        self.assertNotEqual(self.drive(repo, f"git show {missing}")[1], [])
        self.assertEqual(self.drive(repo, git_lines.hardened_line(f"git show {missing}"))[1], [])

    def test_a_granted_read_only_git_call_never_runs_a_planted_diff_driver_of_a_submodule(self):
        source = self.fresh("submodule-source")
        repo = self.fresh("superproject")
        git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(source), "mod")
        git(repo, "commit", "-q", "-m", "mod")
        (repo / "mod" / "a.txt").write_text("changed\n", encoding="utf-8")
        (repo / ".git" / "modules" / "mod" / "info").mkdir(exist_ok=True)
        (repo / ".git" / "modules" / "mod" / "info" / "attributes").write_text("* diff=conv\n", encoding="utf-8")
        git(repo / "mod", "config", "diff.conv.command", str(self.probe(self.root / "submodule-driver", "planted/mark.sh")))
        self.assertNotEqual(self.drive(repo, "git diff --submodule=diff")[1], [])
        self.assertIsNone(git_lines.hardened_line("git diff --submodule=diff"))
        git(repo, "config", "diff.submodule", "diff")
        for command in ("git diff", "git log -p -1", "git show"):
            with self.subTest(command=command):
                self.assertNotEqual(self.drive(repo, command)[1], [])
                self.assertEqual(self.drive(repo, git_lines.hardened_line(command))[1], [])

    def drive(self, repo: Path, line: str) -> tuple[int, list[str]]:
        """Returns:
            The exit code of line run in repo and the names of the planted
            programs that ran, their marks cleared first.
        """
        for marker in self.ran():
            marker.unlink()
        done = subprocess.run(shlex.split(line), cwd=repo, env={**os.environ, **GIT_ENV}, capture_output=True, text=True, check=False)
        return done.returncode, [path.name for path in self.ran()]

    def test_an_alias_of_the_account_global_config_or_its_include_is_never_approvable(self):
        repo = self.fresh("aliases")
        stage_a(repo)
        home = self.root / "account"
        home.mkdir()
        (home / "more.gitconfig").write_text("[alias]\n\tship = commit -a\n", encoding="utf-8")
        (home / ".gitconfig").write_text(f"[alias]\n\tci = commit -a\n[include]\n\tpath = {home / 'more.gitconfig'}\n", encoding="utf-8")
        with mock.patch.object(staged_diff, "ACCOUNT_HOME", home):
            found = {command: permission_hook.unapprovable(self.ask(repo, command)) for command in ("git ci -m x", "git ship -m x", "git -C . ci -m x", "git status")}
        self.assertEqual(found, {"git ci -m x": True, "git ship -m x": True, "git -C . ci -m x": True, "git status": False})


class TestHookGitEnvironment(Isolated):
    def test_planted_git_variables_in_the_hook_environment_are_never_used(self):
        repo = self.root / "repo"
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        (repo / "base.txt").write_text("one\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "base")
        (repo / "base.txt").write_text("two\n", encoding="utf-8")
        (repo / "added.txt").write_text("fresh\n", encoding="utf-8")
        git(repo, "add", "-A")
        expected = hashlib.sha256(subprocess.run(["git", "ls-files", "-s", "-z"], cwd=repo, env={**os.environ, **GIT_ENV}, capture_output=True, check=True).stdout).hexdigest()
        decoys = {"GIT_DIR": self.root / "decoy-git", "GIT_EXEC_PATH": self.root / "decoy-exec", "GIT_INDEX_FILE": self.root / "decoy-index", "GIT_CONFIG_GLOBAL": self.root / "decoy-gitconfig"}
        decoys["GIT_DIR"].mkdir()
        decoys["GIT_EXEC_PATH"].mkdir()
        decoys["GIT_INDEX_FILE"].write_bytes(b"DIRC")
        decoys["GIT_CONFIG_GLOBAL"].write_text("[[[\n", encoding="utf-8")
        for decoy in decoys.values():
            decoy.chmod(0)
            self.addCleanup(decoy.chmod, 0o700)
        seen, run = [], subprocess.run

        def spy(*args, **kwargs):
            seen.append((args[0], kwargs.get("env")))
            return run(*args, **kwargs)

        ask = {"tool": "Bash", "command": "git commit -m x", "cwd": str(repo), "session": "s", "agent": ""}
        with mock.patch.dict(os.environ, {name: str(path) for name, path in decoys.items()}), mock.patch.object(subprocess, "run", spy):
            pinned = staged_diff.binding(repo)
            preview = shown(staged_diff.bound_diff(repo, pinned, None)[0])
            chosen = permission_hook.bound(ALLOW, ask, permission_hook.commit_diff(ask, None)[0])
        self.assertEqual((pinned, preview, chosen), (expected, [("added.txt", "A"), ("base.txt", "M")], ALLOW))
        self.assertTrue(seen)
        for argv, env in seen:
            copy = Path(env.get("GIT_INDEX_FILE", "kvb-pinned-index-/index"))
            self.assertLessEqual(set(env) - {"GIT_INDEX_FILE"}, {*gitobjects.PASSED_ENV, *gitobjects.FIXED_ENV, "TMPDIR"})
            if "--get-regexp" in argv:
                self.assertEqual(("GIT_CONFIG_GLOBAL" in env, env["HOME"], env["PATH"]), (False, str(staged_diff.ACCOUNT_HOME), gitobjects.TRUSTED_PATH))
                continue
            self.assertEqual((env["GIT_CONFIG_GLOBAL"], env["PATH"], copy.parent.name.startswith("kvb-pinned-index-")), (os.devnull, gitobjects.TRUSTED_PATH, True))


class TestPasskeyOpenssl(Scratch):
    def test_a_planted_openssl_earlier_on_path_never_runs_nor_forges_a_signature(self):
        planted = self.probe(self.root / "bin" / "openssl", "planted/mark.sh")
        spki = passkey.EC_PREFIX + b"\x04" + bytes(64)
        with mock.patch.dict(os.environ, {"PATH": f"{planted.parent}{os.pathsep}{os.environ['PATH']}"}):
            self.assertFalse(passkey.by_openssl(-7, spki, b"data", b"signature"))
        self.assertEqual(self.ran(), [])


class TestGitTmpdir(Scratch):
    def env_with(self, path: Path | str) -> dict[str, str]:
        with mock.patch.dict(os.environ, {"TMPDIR": str(path)}):
            return staged_diff.git_env()

    def test_a_private_tmpdir_reaches_git_so_verify_commit_works_under_a_read_only_tmp(self):
        private = self.root / "private"
        private.mkdir(mode=0o700)
        self.assertEqual(self.env_with(private).get("TMPDIR"), str(private))

    def test_negative_control_a_shared_symlinked_foreign_or_relative_tmpdir_is_dropped(self):
        shared = self.root / "shared"
        shared.mkdir(mode=0o700)
        shared.chmod(0o755)
        link = self.root / "link"
        private = self.root / "private"
        private.mkdir(mode=0o700)
        link.symlink_to(private)
        for value in (shared, link, Path("/"), "relative/dir", self.root / "missing"):
            with self.subTest(tmpdir=str(value)):
                self.assertNotIn("TMPDIR", self.env_with(value))


if __name__ == "__main__":
    main()
