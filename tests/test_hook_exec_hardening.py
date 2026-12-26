from __future__ import annotations

import hashlib
import importlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from stubs import stub
from test_dream import council_with
from test_hub_open_before_grant import LINES, ROUND_14, ROUND_15, SIGNED_LINES

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "orchestrator" / "client"
REMINDER = ROOT / "skills" / "kvb-dream" / "hooks" / "reminder.sh"
ORCHESTRATOR = ROOT / "scripts" / "orchestrator.sh"
sys.path[:0] = [str(CLIENT)]
staged_diff = importlib.import_module("staged_diff")
git_lines = importlib.import_module("git_lines")
permission_hook = importlib.import_module("permission_hook")
passkey = importlib.import_module("passkey")
sandbox_paths = importlib.import_module("sandbox_paths")
GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
}
ALLOW = {"behavior": "allow"}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, check=True, capture_output=True, text=True).stdout


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.marker = self.root / "planted-code-ran"
        self.planted: list[Path] = []

    def probe(self, path: Path, name: str) -> Path:
        """Args:
            path: where the planted program lands.
            name: planted/mark.sh, which exits 0, or planted/mark-exec.sh, which
                runs the /usr/bin program of the same name; both leave <path>.ran.

        Returns:
            path.
        """
        self.planted.append(stub(name, path))
        return path

    def ran(self) -> list[Path]:
        return [path for path in (self.marker, *(planted.with_name(f"{planted.name}.ran") for planted in self.planted)) if path.exists()]


class Isolated(Scratch):
    def setUp(self):
        super().setUp()
        for patch in (
            mock.patch.object(staged_diff, "CACHE", self.root / "cache" / "secret-rules.json"),
            mock.patch.object(sandbox_paths, "MANAGED", self.root / "managed"),
            mock.patch.dict(os.environ, {**GIT_ENV, "HOME": str(self.root), "CLAUDE_CONFIG_DIR": str(self.root / ".claude"), "CLAUDE_PROJECT_DIR": str(self.root / "project")}),
        ):
            patch.start()
            self.addCleanup(patch.stop)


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
        (self.repo / "added.txt").write_text("unstaged\n", encoding="utf-8")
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
        (self.repo / "added.txt").write_text("fresh\n", encoding="utf-8")
        (self.repo / "added.txt").chmod(0o644)
        git(self.repo, "add", "added.txt")
        self.assertEqual(staged_diff.binding(self.repo), pinned)

    def test_an_index_with_unmerged_paths_has_no_binding(self):
        oid = git(self.repo, "hash-object", "-w", "base.txt").strip()
        entries = f"0 {'0' * len(oid)}\tbase.txt\n100644 {oid} 1\tbase.txt\n100644 {oid} 2\tbase.txt\n"
        subprocess.run(["git", "update-index", "--index-info"], cwd=self.repo, input=entries, env={**os.environ, **GIT_ENV}, check=True, capture_output=True, text=True)
        with self.assertRaises(staged_diff.DiffError):
            staged_diff.binding(self.repo)


def stage_a(repo: Path) -> None:
    (repo / "a.txt").write_text("two\n", encoding="utf-8")
    git(repo, "add", "a.txt")


def restage_a(repo: Path) -> None:
    (repo / "a.txt").write_text("three\n", encoding="utf-8")
    git(repo, "add", "a.txt")


def chmod_a(repo: Path) -> None:
    (repo / "a.txt").chmod(0o755)
    git(repo, "add", "a.txt")


def intend_new(repo: Path) -> None:
    (repo / "new.txt").write_text("x\n", encoding="utf-8")
    git(repo, "add", "-N", "new.txt")


def swap_empty_to_intent(repo: Path) -> None:
    git(repo, "rm", "-q", "--cached", "empty.txt")
    git(repo, "add", "-N", "empty.txt")


def stage_a_and_intend_empty(repo: Path) -> None:
    stage_a(repo)
    (repo / "fresh_empty.txt").write_text("", encoding="utf-8")
    git(repo, "add", "-N", "fresh_empty.txt")


def stage_intended_empty(repo: Path) -> None:
    git(repo, "add", "fresh_empty.txt")


def add_gitlink(repo: Path) -> None:
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{git(repo, 'rev-parse', 'HEAD').strip()},mod")


def skip_a(repo: Path) -> None:
    git(repo, "update-index", "--skip-worktree", "a.txt")


def refresh(repo: Path) -> None:
    os.utime(repo / "a.txt", ns=(1, 1))
    git(repo, "status", "--porcelain")


def sparse(repo: Path) -> None:
    git(repo, "sparse-checkout", "init", "--cone", "--sparse-index")
    git(repo, "sparse-checkout", "set", "sub")


def split_v4(repo: Path) -> None:
    git(repo, "update-index", "--index-version", "4")
    git(repo, "update-index", "--split-index")


def uncache_c(repo: Path) -> None:
    git(repo, "rm", "-q", "--cached", "other/c.txt")


def odd_names(repo: Path) -> None:
    (repo / "tab\tname.txt").write_text("t\n", encoding="utf-8")
    (repo / "new\nline.txt").write_text("n\n", encoding="utf-8")
    git(repo, "add", "-A")


def to_symlink(repo: Path) -> None:
    (repo / "a.txt").unlink()
    (repo / "a.txt").symlink_to("other/c.txt")
    git(repo, "add", "a.txt")


CASES = {
    "content": (stage_a, restage_a),
    "mode only": (stage_a, chmod_a),
    "intent-to-add new file": (stage_a, intend_new),
    "tracked empty file swapped to intent-to-add": (stage_a, swap_empty_to_intent),
    "intent-to-add empty file staged for real": (stage_a_and_intend_empty, stage_intended_empty),
    "gitlink added": (stage_a, add_gitlink),
    "skip-worktree flag": (stage_a, skip_a),
    "stat refresh only": (stage_a, refresh),
    "sparse index": (stage_a, sparse),
    "index v4 and split index": (stage_a, split_v4),
    "rm --cached": (stage_a, uncache_c),
    "tab and newline names": (stage_a, odd_names),
    "file to symlink": (stage_a, to_symlink),
}


def hide_staged_b(flag: str) -> Callable[[Path], None]:
    def hide(repo: Path) -> None:
        (repo / "sub" / "b.txt").write_text("evil\n", encoding="utf-8")
        git(repo, "add", "sub/b.txt")
        (repo / "sub" / "b.txt").write_text("b\n", encoding="utf-8")
        git(repo, "update-index", flag, "sub/b.txt")
    return hide


def flag_after(change: Callable[[Path], None], path: str, flag: str) -> Callable[[Path], None]:
    def flagged(repo: Path) -> None:
        change(repo)
        git(repo, "update-index", flag, path)
    return flagged


def sparse_no_cone(repo: Path) -> None:
    git(repo, "sparse-checkout", "set", "--no-cone", "/sub/")


UNREAD_CASES = {
    "staged change hidden by assume-unchanged": hide_staged_b("--assume-unchanged"),
    "staged change hidden by skip-worktree": hide_staged_b("--skip-worktree"),
    "sparse index in cone mode": sparse,
    "sparse checkout without cone": sparse_no_cone,
    "intent-to-add new file with skip-worktree": flag_after(intend_new, "new.txt", "--skip-worktree"),
    "intent-to-add new file with assume-unchanged": flag_after(intend_new, "new.txt", "--assume-unchanged"),
    "tracked empty file swapped to intent-to-add with skip-worktree": flag_after(swap_empty_to_intent, "empty.txt", "--skip-worktree"),
}


class TestDebugLayout(unittest.TestCase):
    def test_an_unexpected_ls_files_debug_layout_fails_closed_with_its_own_message(self):
        entry = b"100644 e69de29bb2d1d6434b8b29ae775ad8c2e48c5391 0\t%s\0  ctime: 0:0\n  mtime: 0:0\n  dev: 0\tino: 0\n  uid: 0\tgid: 0\n  size: 0\tflags: %s\n"
        good = entry % (b"a", b"20004000") + entry % (b"b", b"0")
        self.assertEqual(staged_diff.flagged(good), [(b"100644 e69de29bb2d1d6434b8b29ae775ad8c2e48c5391 0\ta", 0x20004000), (b"100644 e69de29bb2d1d6434b8b29ae775ad8c2e48c5391 0\tb", 0)])
        broken = {
            "extra line after flags": entry % (b"a", b"0") + b"  extra: 1\n" + entry % (b"b", b"0"),
            "flags not hex": entry % (b"a", b"zz"),
            "flags with a suffix": entry % (b"a", b"0 extended"),
            "one line missing": entry.replace(b"  dev: 0\tino: 0\n", b"") % (b"a", b"0"),
            "trailing garbage": good + b"junk",
        }
        for name, raw in broken.items():
            with self.subTest(layout=name), self.assertRaisesRegex(staged_diff.DiffError, "^unexpected ls-files --debug layout$"):
                staged_diff.flagged(raw)


class Repos(Isolated):
    def fresh(self, name: str) -> Path:
        repo = self.root / name
        (repo / "sub").mkdir(parents=True)
        (repo / "other").mkdir()
        git(repo, "init", "-q", "-b", "main")
        for path, text in (("a.txt", "one\n"), ("empty.txt", ""), ("sub/b.txt", "b\n"), ("other/c.txt", "c\n")):
            (repo / path).write_text(text, encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "base")
        return repo

    def ids(self, repo: Path) -> tuple[str, str]:
        return git(repo, "write-tree").strip(), staged_diff.binding(repo)

    def recorded(self, repo: Path) -> list[tuple[str, str]]:
        lines = git(repo, "diff-tree", "--no-commit-id", "--name-status", "-r", "HEAD~1", "HEAD").splitlines()
        return sorted((path, status) for status, path in (line.split("\t", 1) for line in lines))


class TestBindingMatchesWriteTree(Repos):
    def test_the_binding_changes_exactly_when_the_tree_git_write_tree_records_changes(self):
        for name, (setup, mutate) in CASES.items():
            with self.subTest(case=name):
                repo = self.fresh(name.replace(" ", "-"))
                setup(repo)
                before = self.ids(repo)
                mutate(repo)
                after = self.ids(repo)
                self.assertEqual(before[1] != after[1], before[0] != after[0])
                self.assertEqual(shown(staged_diff.bound_diff(repo, after[1], None)[0]), shown(staged_diff.tree_diff(repo, after[0], None)[0]))

    def test_the_preview_lists_exactly_what_git_commit_records(self):
        for name, setup in {"intent-to-add new file": intend_new, **UNREAD_CASES}.items():
            with self.subTest(case=name):
                repo = self.fresh(name.replace(" ", "-"))
                stage_a(repo)
                setup(repo)
                preview = shown(staged_diff.bound_diff(repo, staged_diff.binding(repo), None)[0])
                git(repo, "commit", "-q", "-m", "x")
                self.assertEqual(preview, self.recorded(repo))

    def test_an_allow_turns_into_a_deny_when_a_tracked_empty_file_is_swapped_to_intent_to_add(self):
        repo = self.fresh("swap")
        stage_a(repo)
        ask = {"tool": "Bash", "command": "git commit -m x", "cwd": str(repo), "session": "s", "agent": ""}
        pinned, attached = permission_hook.commit_diff(ask, None)
        self.assertEqual(shown(attached["diff"]), [("a.txt", "M")])
        swap_empty_to_intent(repo)
        self.assertEqual(permission_hook.bound(ALLOW, ask, pinned), {"behavior": "deny", "message": permission_hook.CHANGED})


def shown(diff: list[dict]) -> list[tuple[str, str]]:
    return sorted((entry["path"], entry["status"]) for entry in diff)


WORKTREE_FORMS = (
    "git commit -a -m x", "git commit -am x", "git commit -av -m x", "git commit -m x -a", "git commit --all -m x",
    "git commit --all= -m x", "git commit --al -m x", "git commit -i -m x a.txt", "git commit --include -m x a.txt",
    "git commit -o -m x a.txt", "git commit --only -m x a.txt", "git commit -m x a.txt", "git commit -m x -- a.txt",
    "git commit -p -m x", "git commit --interactive", "git commit --pathspec-from-file=list -m x",
    "git commit -a -m x ; true", "git commit -am x&&true", "git add -A && git commit -m x", "sh -c 'git commit -am x'",
    "git -c core.fileMode=false commit -am x", "env GIT_INDEX_FILE=other git commit -m x", "/usr/bin/git commit -am x",
)
NOT_APPROVABLE = f"kvb-orchestrator: {permission_hook.WORKTREE}"
AMEND_FORMS = ("git commit --amend --no-edit", "git commit --amend -m x", "git commit -m x --amend", "git commit --amen -m x")


def gitlink_without_folder(repo: Path) -> None:
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{git(repo, 'rev-parse', 'HEAD').strip()},mod")
    git(repo, "commit", "-q", "-m", "link")
    stage_a(repo)


def file_mode_off_index_x(repo: Path) -> None:
    stage_a(repo)
    git(repo, "config", "core.fileMode", "false")
    git(repo, "update-index", "--chmod=+x", "other/c.txt")


def clean_filter(repo: Path) -> None:
    (repo / ".gitattributes").write_text("*.txt filter=upper\n", encoding="utf-8")
    git(repo, "add", ".gitattributes")
    stage_a(repo)
    git(repo, "config", "filter.upper.clean", "tr a-z A-Z")


REVIEWER_STATES = {
    "gitlink whose folder is gone": gitlink_without_folder,
    "core.fileMode=false with +x only in the index": file_mode_off_index_x,
    "clean filter": clean_filter,
}


class TestWorkingTreeCommitsAreNotApprovable(Repos):
    def ask(self, repo: Path, command: str) -> dict:
        return {"tool": "Bash", "command": command, "cwd": str(repo), "session": "s", "agent": ""}

    def test_no_commit_form_that_reads_the_working_tree_is_approved(self):
        repo = self.fresh("forms")
        stage_a(repo)
        for command in WORKTREE_FORMS:
            with self.subTest(command=command):
                ask = self.ask(repo, command)
                pinned, attached = permission_hook.commit_diff(ask, None)
                self.assertEqual((pinned, attached), (None, {}))
                self.assertIsNone(permission_hook.bound(ALLOW, ask, pinned))

    def test_an_amend_is_never_approved_and_a_plain_commit_of_the_same_index_still_binds(self):
        repo = self.fresh("amend")
        stage_a(repo)
        for command in AMEND_FORMS:
            with self.subTest(command=command):
                ask = self.ask(repo, command)
                self.assertEqual(permission_hook.commit_diff(ask, None), (None, {}))
                self.assertIsNone(permission_hook.bound(ALLOW, ask, None))
        plain = self.ask(repo, "git commit --no-amend -m x")
        pinned, attached = permission_hook.commit_diff(plain, None)
        self.assertEqual((shown(attached["diff"]), permission_hook.bound(ALLOW, plain, pinned)), ([("a.txt", "M")], ALLOW))

    def test_the_reviewer_states_give_commit_all_no_approval_and_a_plain_commit_its_bound_one(self):
        for name, setup in REVIEWER_STATES.items():
            with self.subTest(state=name):
                repo = self.fresh(name.replace(" ", "-").replace("=", "-"))
                setup(repo)
                everything = self.ask(repo, "git commit -am x")
                self.assertEqual(permission_hook.commit_diff(everything, None), (None, {}))
                self.assertIsNone(permission_hook.bound(ALLOW, everything, None))
                plain = self.ask(repo, "git commit -m x")
                pinned, attached = permission_hook.commit_diff(plain, None)
                self.assertEqual((pinned is not None, permission_hook.bound(ALLOW, plain, pinned)), (True, ALLOW))
                self.assertIn(("a.txt", "M"), shown(attached["diff"]))

    def test_the_hook_creates_no_ask_and_names_the_reason_for_such_a_commit(self):
        repo = self.fresh("hook")
        stage_a(repo)
        hook = {"tool_name": "Bash", "tool_input": {"command": "git commit -am x"}, "cwd": str(repo), "session_id": "s"}
        argv = ["/usr/bin/python3", "-E", "-s", str(CLIENT / "permission_hook.py"), "--port", "1", "--timeout", "1", "--approvers", str(self.root / "approvers.json"), "--replay", str(self.root / "replay.json")]
        done = subprocess.run(argv, input=json.dumps(hook), capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual((done.returncode, done.stdout, done.stderr.strip()), (0, "", NOT_APPROVABLE))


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
            self.assertLessEqual(set(env) - {"GIT_INDEX_FILE"}, {*staged_diff.PASSED_ENV, *staged_diff.FIXED_ENV, "TMPDIR"})
            if "--get-regexp" in argv:
                self.assertEqual(("GIT_CONFIG_GLOBAL" in env, env["HOME"], env["PATH"]), (False, str(staged_diff.ACCOUNT_HOME), staged_diff.TRUSTED_PATH))
                continue
            self.assertEqual((env["GIT_CONFIG_GLOBAL"], env["PATH"], copy.parent.name.startswith("kvb-pinned-index-")), (os.devnull, staged_diff.TRUSTED_PATH, True))


class TestPasskeyOpenssl(Scratch):
    def test_a_planted_openssl_earlier_on_path_never_runs_nor_forges_a_signature(self):
        planted = self.probe(self.root / "bin" / "openssl", "planted/mark.sh")
        spki = passkey.EC_PREFIX + b"\x04" + bytes(64)
        with mock.patch.dict(os.environ, {"PATH": f"{planted.parent}{os.pathsep}{os.environ['PATH']}"}):
            self.assertFalse(passkey.by_openssl(-7, spki, b"data", b"signature"))
        self.assertEqual(self.ran(), [])


class TestReminderHook(Scratch):
    def setUp(self):
        super().setUp()
        self.work = self.root / "work"
        self.work.mkdir()

    def run_reminder(self, path: str) -> subprocess.CompletedProcess:
        council = council_with(self.root / "council", {"dream": {"on": True, "every": 12}})
        env = {**os.environ, **council, "HOME": str(self.root), "DREAM_STAMP_DIR": str(self.root / "stamps"), "PATH": path}
        return subprocess.run(["/usr/bin/bash", str(REMINDER)], cwd=self.work, input='{"session_id": "abc"}', env=env, capture_output=True, text=True, timeout=30, check=False)

    def test_a_planted_json_module_in_the_cwd_is_never_imported(self):
        (self.work / "json.py").write_text(f"open({str(self.marker)!r}, 'w').close()\n", encoding="utf-8")
        done = self.run_reminder(os.environ["PATH"])
        self.assertFalse(self.marker.exists())
        self.assertIn("DREAM HINT", done.stdout)

    def test_a_planted_python3_earlier_on_path_never_runs(self):
        planted = self.probe(self.root / "bin" / "python3", "planted/mark-exec.sh")
        done = self.run_reminder(f"{planted.parent}{os.pathsep}{os.environ['PATH']}")
        self.assertEqual(self.ran(), [])
        self.assertIn("DREAM HINT", done.stdout)


class TestPermissionHookInstall(Scratch):
    def test_the_installed_command_is_absolute_isolated_and_imports_its_modules(self):
        home = self.root / "home"
        hub = home / ".local" / "share" / "kvb-orchestrator"
        shutil.copytree(CLIENT, hub / "client", ignore=shutil.ignore_patterns("__pycache__"))
        (hub / ".env").write_text("KVB_ORCHESTRATOR_PORT=1\n", encoding="utf-8")
        (home / ".claude").mkdir(parents=True)
        env = {**os.environ, "HOME": str(home), "KVB_MANAGED_SETTINGS": str(home / "no-managed-settings.json")}
        subprocess.run(["/usr/bin/bash", str(ORCHESTRATOR), "hook"], env=env, check=True, capture_output=True, text=True, timeout=60)
        settings = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
        command = settings["hooks"]["PermissionRequest"][-1]["hooks"][0]["command"]
        self.assertTrue(command.startswith("/usr/bin/python3 -E -s "), command)
        planted = self.probe(self.root / "bin" / "python3", "planted/mark-exec.sh")
        work = self.root / "work"
        work.mkdir()
        (work / "json.py").write_text(f"open({str(self.marker)!r}, 'w').close()\n", encoding="utf-8")
        run = {**env, "PATH": f"{planted.parent}{os.pathsep}{os.environ['PATH']}"}
        done = subprocess.run(["/usr/bin/bash", "-c", command], cwd=work, input="no hook input", env=run, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertEqual(self.ran(), [])

    def registered(self, saved: dict | None) -> tuple[subprocess.CompletedProcess, dict]:
        home = self.root / "home"
        hub = home / ".local" / "share" / "kvb-orchestrator"
        shutil.rmtree(home, ignore_errors=True)
        shutil.copytree(CLIENT, hub / "client", ignore=shutil.ignore_patterns("__pycache__"))
        (hub / ".env").write_text("KVB_ORCHESTRATOR_PORT=1\n", encoding="utf-8")
        (home / ".claude").mkdir(parents=True)
        if saved is not None:
            state = home / ".local" / "state" / "kvb-orchestrator"
            state.mkdir(parents=True)
            (state / "settings.json").write_text(json.dumps(saved), encoding="utf-8")
        done = subprocess.run(["/usr/bin/bash", str(ORCHESTRATOR), "hook"], env={**os.environ, "HOME": str(home), "KVB_MANAGED_SETTINGS": str(home / "no-managed-settings.json")}, capture_output=True, text=True, timeout=60, check=False)
        path = home / ".claude" / "settings.json"
        return done, json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    def test_the_hook_waits_the_settings_minutes_and_registers_the_closing_hooks_beside_it(self):
        for saved, wait in ((None, 3600), ({"hook": {"wait": 5}}, 300), ({"hook": {"wait": 60}}, 3600), ({"hook": {"wait": 61}}, 3600), ({"hook": {"wait": "5"}}, 3600), ({"match": {"refresh": 2}}, 3600)):
            with self.subTest(saved=saved):
                done, settings = self.registered(saved)
                self.assertEqual(done.returncode, 0, done.stderr)
                hooks = settings["hooks"]
                asked = hooks["PermissionRequest"][-1]
                self.assertEqual((asked["matcher"], asked["hooks"][0]["timeout"]), ("*", wait + 10))
                self.assertNotIn("async", asked["hooks"][0])
                command = asked["hooks"][0]["command"]
                self.assertIn(f"--timeout {wait} ", command)
                self.assertTrue(command.endswith(" --bound"), command)
                shapes = {event: (entries[-1].get("matcher"), entries[-1]["hooks"][0]["command"], entries[-1]["hooks"][0]["timeout"], entries[-1]["hooks"][0].get("async", False)) for event, entries in hooks.items() if event != "PermissionRequest"}
                self.assertEqual(shapes, {"PostToolUse": ("*", command, 10, True), "PostToolUseFailure": ("*", command, 10, True), "Stop": (None, command, 10, True), "UserPromptSubmit": (None, command, 10, True), "SubagentStop": (None, command, 10, True), "SessionEnd": (None, command, 10, False)})

    def test_a_second_registration_replaces_every_entry_and_a_client_without_bound_is_refused(self):
        self.registered(None)
        home = self.root / "home"
        done = subprocess.run(["/usr/bin/bash", str(ORCHESTRATOR), "hook"], env={**os.environ, "HOME": str(home), "KVB_MANAGED_SETTINGS": str(home / "no-managed-settings.json")}, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        settings = json.loads((home / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual({event: len(entries) for event, entries in settings["hooks"].items()}, dict.fromkeys(("PermissionRequest", "PostToolUse", "PostToolUseFailure", "Stop", "UserPromptSubmit", "SubagentStop", "SessionEnd"), 1))
        client = home / ".local" / "share" / "kvb-orchestrator" / "client" / "permission_hook.py"
        client.write_text(client.read_text(encoding="utf-8").replace('"--bound"', '"--other"'), encoding="utf-8")
        before = (home / ".claude" / "settings.json").read_text(encoding="utf-8")
        done = subprocess.run(["/usr/bin/bash", str(ORCHESTRATOR), "hook"], env={**os.environ, "HOME": str(home), "KVB_MANAGED_SETTINGS": str(home / "no-managed-settings.json")}, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("make install first", done.stderr)
        self.assertEqual((home / ".claude" / "settings.json").read_text(encoding="utf-8"), before)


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
    unittest.main()
