from __future__ import annotations

import importlib
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fixture_rules import message_roots
from test_hub_open_before_grant import QUOTED_TEXT, git_lines
from test_hub_operator_tasks import git, scratch_repo

staged_diff = importlib.import_module("staged_diff")
staged_tree = importlib.import_module("staged_tree")
worktrees = importlib.import_module("worktrees")
EXPECTED = {
    "git log | head -5": "log",
    "git status && ls": "status",
    "ls; git diff --stat": "diff",
    "find . -name x | wc -l": "",
    "ls 'a$b'": "",
    "make test 2>&1 | tee log": "",
    "git commit -m x": "commit",
    "echo 'HOME'": "",
    "command cat 'x'": "",
    "ls | wc": "",
    "ls": "",
    **dict.fromkeys(QUOTED_TEXT, ""),
    "git log | sh": None,
    "ls | zsh-5.9.2": None,
    "git status && git commit -m x": None,
    "git log > f": None,
    'echo "$HOME"': None,
    "echo $HOME": None,
    "echo \\$HOME": None,
    "command let 'x=a[$(id)]'": None,
    "wait -n -p 'a[$(id)]'": None,
    "compgen -W '$(id)' x": None,
    "enable -f ./x.so x": None,
    "exec ls": None,
    "PATH[0]=/x ls": None,
    "a[i]+=1 ls": None,
    "FOO=1 ls": "",
    "cd /x && git status": None,
    "git log & ls": None,
    "find . -exec sh -c x \\;": None,
    "git log | nice git status": None,
    "env -C /w/b git commit --no-verify -q -F /w/m.txt": "commit",
    "env --chdir /w/b git commit -m x": "commit",
    "env --chdir=/w/b git commit -m x": "commit",
    "env -C /w/b git status": None,
    "env -C /w/b git log | head -5": None,
    "env -i git commit -m x": None,
    "env FOO=1 git commit -m x": None,
    "env -C /w/b FOO=1 git commit -m x": None,
    "env -C /w/a -C /w/b git commit -m x": None,
    "env git commit -m x": None,
    "env -C '' git commit -m x": None,
    "env --chdir= git commit -m x": None,
    "env -C /w/b env git commit -m x": None,
    "env -C /w/b sh -c x": None,
    "nice env -C /w/b git commit -m x": None,
    "env -C /w/b git commit -m x && ls": None,
}


class TestGitLines(unittest.TestCase):
    def test_a_line_the_one_parser_reads_is_judged_per_segment_and_every_never_allowed_form_stays_off_the_hub(self):
        self.assertEqual({command: git_lines.command_grant(command) for command in EXPECTED}, EXPECTED)

    def test_each_git_segment_of_a_chain_runs_hardened_as_it_would_alone_and_the_rest_as_written(self):
        chained = git_lines.hardened_line("git log | head -5")
        self.assertEqual(chained, f"{git_lines.hardened_line('git log')} | head -5")
        self.assertNotEqual(chained, "git log | head -5")
        self.assertEqual(git_lines.hardened_line("ls; git diff --stat"), f"ls ; {git_lines.hardened_line('git diff --stat')}")
        self.assertIsNone(git_lines.hardened_line("git status && git commit -m x"))
        self.assertIsNone(git_lines.hardened_line("find . -name x | wc -l"))


class TestFilterDrivers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.home, self.repo = base / "home", base / "repo"
        self.home.mkdir()
        self.global_config = self.home / ".gitconfig"
        environment = {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home / ".config"), "GIT_CONFIG_GLOBAL": str(self.global_config), "GIT_CONFIG_NOSYSTEM": "1"}
        for patcher in (mock.patch.dict(os.environ, environment), mock.patch.object(staged_diff, "ACCOUNT_HOME", self.home)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.git("init", "-q", str(self.repo))

    def git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.home, check=True, capture_output=True, text=True, timeout=30)

    def grants(self) -> dict[str, str | None]:
        return {command: git_lines.git_grant(command, str(self.repo)) for command in ("git status", "git log | head -5", "git commit -m x", "ls")}

    def test_a_git_line_keeps_its_grant_without_a_filter_driver_and_with_one_of_the_operators_global_config(self):
        self.assertEqual(self.grants(), {"git status": "status", "git log | head -5": "log", "git commit -m x": "commit", "ls": ""})
        self.git("config", "--file", str(self.global_config), "filter.lfs.clean", "git-lfs clean -- %f")
        self.assertEqual(self.grants(), {"git status": "status", "git log | head -5": "log", "git commit -m x": "commit", "ls": ""})

    def test_a_filter_driver_of_the_repositorys_own_config_takes_every_read_only_git_grant_and_leaves_the_commit_and_a_line_without_git(self):
        self.git("config", "--file", str(self.repo / ".git" / "config"), "filter.planted.clean", "touch planted")
        self.assertEqual(self.grants(), {"git status": None, "git log | head -5": None, "git commit -m x": "commit", "ls": ""})
        self.assertEqual(git_lines.command_grant("git status"), "status")

    def test_an_included_file_counts_as_the_repositorys_own_config(self):
        included = self.repo / "extra.config"
        included.write_text("[filter \"planted\"]\n\tsmudge = touch planted\n", encoding="utf-8")
        self.git("config", "--file", str(self.repo / ".git" / "config"), "include.path", str(included))
        self.assertIsNone(self.grants()["git status"])

    def test_a_directory_git_cannot_read_takes_the_grant(self):
        for directory in (str(self.repo / "missing"), "relative/repo", "", str(self.home)):
            with self.subTest(directory=directory):
                self.assertIsNone(git_lines.git_grant("git status", directory))
        self.assertEqual(git_lines.git_grant("ls", str(self.repo / "missing")), "")

    def test_a_filter_driver_of_the_worktree_config_takes_the_grant(self):
        self.git("-C", str(self.repo), "config", "extensions.worktreeConfig", "true")
        self.assertEqual(self.grants()["git status"], "status")
        self.git("-C", str(self.repo), "config", "--worktree", "filter.planted.process", "touch planted")
        self.assertIsNone(self.grants()["git status"])

    def submodule(self, parent: Path, name: str) -> Path:
        source = self.repo.parent / f"source-{name}"
        self.git("init", "-q", str(source))
        self.git("-C", str(source), "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "-q", "--allow-empty", "-m", "init")
        self.git("-C", str(parent), "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(source), name)
        return parent / name

    def test_a_filter_driver_of_a_checked_out_submodule_takes_the_grant_of_every_folder_of_the_superproject(self):
        module = self.submodule(self.repo, "mod")
        (self.repo / "sub").mkdir()
        self.assertEqual(self.grants()["git status"], "status")
        self.assertEqual(git_lines.git_grant("git diff", str(self.repo / "sub")), "diff")
        self.git("-C", str(module), "config", "filter.planted.clean", "touch planted")
        self.assertIsNone(self.grants()["git status"])
        self.assertIsNone(git_lines.git_grant("git diff", str(self.repo / "sub")))
        self.assertEqual(self.grants()["git commit -m x"], "commit")

    def test_a_filter_driver_of_a_nested_submodule_takes_the_grant_and_one_past_the_depth_is_refused_unread(self):
        nested = self.submodule(self.submodule(self.repo, "outer"), "inner")
        self.assertEqual(self.grants()["git status"], "status")
        self.git("-C", str(nested), "config", "filter.planted.smudge", "touch planted")
        self.assertIsNone(self.grants()["git status"])
        self.git("-C", str(nested), "config", "--unset", "filter.planted.smudge")
        with mock.patch.object(staged_tree, "SUBMODULE_DEPTH", 1):
            self.assertIsNone(self.grants()["git status"])

    def test_more_submodules_than_the_limit_take_the_grant(self):
        for index in range(2):
            self.submodule(self.repo, f"mod{index}")
        self.assertEqual(self.grants()["git status"], "status")
        with mock.patch.object(staged_tree, "SUBMODULE_LIMIT", 1):
            self.assertIsNone(self.grants()["git status"])

    def test_a_gitlink_without_a_checkout_is_no_submodule_to_read(self):
        commit = "1" * 40
        self.git("-C", str(self.repo), "update-index", "--add", "--cacheinfo", f"160000,{commit},gone")
        with mock.patch.object(staged_tree, "SUBMODULE_DEPTH", 0):
            self.assertEqual(self.grants()["git status"], "status")


class TestCommitMessageFiles(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="message-file-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(os.path.realpath(scratch.name))
        self.repo = scratch_repo(self.root)

    def planted(self, temp: Path, shared: Path) -> dict[str, str]:
        """Args:
            temp: the folder sandbox_paths.CLAUDE_TEMP names (message_roots()).
            shared: the folder accounthome.AGENTS_SHARED names.

        Returns:
            By case, the path a git commit -F line names: a message file in
            the worktree, in either root, outside both and in a denied
            folder of temp; in temp a link out of the roots, a hard link to a
            file outside them, text that is no UTF-8, a file over the limit,
            a fifo and a missing file; "-" for standard input.
        """
        outside = self.root / "outside"
        outside.mkdir()
        files = {"worktree": self.repo / "msg.txt", "claude temp": temp / "msg.txt", "agents shared": shared / "msg.txt", "outside": outside / "msg.txt", "denied": temp / "secret" / "msg.txt"}
        (temp / "secret").mkdir()
        for path in files.values():
            path.write_text("fix: filed\n", encoding="utf-8")
        (outside / "key.txt").write_text("fix: secret\n", encoding="utf-8")
        (temp / "escape.txt").symlink_to(outside / "msg.txt")
        os.link(outside / "key.txt", temp / "linked.txt")
        (temp / "latin.txt").write_bytes("fix: caf\xe9\n".encode("latin-1"))
        (temp / "big.txt").write_text("x" * (staged_diff.COMMIT_MESSAGE_LIMIT + 1), encoding="utf-8")
        os.mkfifo(temp / "fifo")
        held = {"link out of the roots": "escape.txt", "hard link": "linked.txt", "not utf-8": "latin.txt", "over the limit": "big.txt", "fifo": "fifo", "missing": "gone.txt"}
        return {**{name: str(path) for name, path in files.items()}, **{name: str(temp / file) for name, file in held.items()}, "standard input": "-"}

    def test_a_message_file_is_read_only_under_the_claude_temp_root_or_agents_shared_and_never_for_lying_in_the_worktree(self):
        temp, shared = message_roots(self, self.root)
        named, message = self.planted(temp, shared), temp / "msg.txt"
        with mock.patch.object(worktrees, "denied_roots", lambda top: [str(temp / "secret")]):
            found = {name: staged_diff.commit_parts(f"git commit -F {path}", str(self.repo)) for name, path in named.items()}
            pairs = [staged_diff.commit_parts(line, str(self.repo)) for line in (f"git commit -m x -F {message}", f"git commit -F {message} --file={message}", f"git commit -F{message} -s")]
        read = {"claude temp", "agents shared"}
        self.assertEqual({name: None if parts is None else parts[1:] for name, parts in found.items()}, {name: (["fix: filed\n"], [], False, True) if name in read else None for name in named})
        self.assertEqual([None if parts is None else parts[1:] for parts in pairs], [None, None, (["fix: filed\n"], [], True, True)])

    def test_a_message_file_in_the_bash_edit_diff_folder_of_the_claude_temp_root_is_never_read(self):
        temp, _ = message_roots(self, self.root)
        hidden = temp / "bash-edit-diff"
        hidden.mkdir()
        for path in (hidden / "msg.txt", temp / "msg.txt"):
            path.write_text("fix: filed\n", encoding="utf-8")
        (temp / "into.txt").symlink_to(hidden / "msg.txt")
        found = {name: staged_diff.commit_parts(f"git commit -F {temp / name}", str(self.repo)) for name in ("bash-edit-diff/msg.txt", "into.txt", "msg.txt")}
        self.assertEqual({name: None if parts is None else parts[1] for name, parts in found.items()}, {"bash-edit-diff/msg.txt": None, "into.txt": None, "msg.txt": ["fix: filed\n"]})

    def test_a_repository_whose_core_worktree_steers_its_top_to_proc_gets_no_proc_file_read(self):
        git(self.repo, "config", "core.worktree", "/proc")
        self.assertEqual(staged_diff.toplevel(self.repo), Path("/proc"))
        self.assertIsNone(staged_diff.commit_parts("git commit -F /proc/self/status", str(self.repo)))

    def test_a_repository_at_the_folder_holding_the_claude_temp_root_reads_no_file_beside_that_root(self):
        temp, _ = message_roots(self, self.root)
        git(self.root, "init", "-q")
        daemon = self.root / "cc-daemon"
        daemon.mkdir()
        for path in (daemon / "msg.txt", temp / "msg.txt"):
            path.write_text("fix: filed\n", encoding="utf-8")
        found = {name: staged_diff.commit_parts(f"env -C {self.root} git commit -F {name}", str(self.repo)) for name in ("cc-daemon/msg.txt", "claude-temp/msg.txt")}
        self.assertEqual({name: None if parts is None else parts[1] for name, parts in found.items()}, {"cc-daemon/msg.txt": None, "claude-temp/msg.txt": ["fix: filed\n"]})


if __name__ == "__main__":
    unittest.main()
