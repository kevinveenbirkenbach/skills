from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest.mock
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace

from _operator_support import RUN_SECONDS
from stubs import stub

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-org-operator" / "scripts"
OPERATOR = SCRIPTS / "operator.py"
PINS = SCRIPTS / "pins.py"
CLIMARK = SCRIPTS / "climark.py"
WATCH = REPO_ROOT / "skills" / "kvb-org-organize" / "scripts" / "watch.py"


def load(path: Path) -> object:
    spec = importlib.util.spec_from_file_location(f"pins_test_{path.stem}", path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Pinned(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.script = stub("skills/operator/pins-record-self.sh", self.base / "tool" / "record.sh")
        self.record = self.base / "record.txt"
        home = self.base / "home"
        sessions = home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "s1.json").write_text(json.dumps({"sessionId": "s1", "name": "One"}), encoding="utf-8")
        self.env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "AGENTS_COUNCIL_ROOT": str(self.base / "council"), "CLAUDE_CODE_SESSION_ID": "s1"}

    def pinned_run(self, digest: str, *argv: str) -> subprocess.CompletedProcess:
        return self.pins_run(["--pin", str(self.script), digest], argv)

    def pins_run(self, pins: list[str], argv: Sequence[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", str(PINS), "run", *pins, "--", *argv],
            env=self.env, capture_output=True, text=True, check=False, timeout=RUN_SECONDS,
        )

    def operator(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(OPERATOR), *args], input=stdin, env={**self.env, "SHELL": "/bin/sh"},
            cwd=self.base, capture_output=True, text=True, check=False, timeout=RUN_SECONDS,
        )

    def add(self, command: str, *pins: str) -> subprocess.CompletedProcess:
        flags = [word for pin in pins for word in ("--pin", pin)]
        return self.operator("add", "x", "--dir", str(self.base), "--command", command, "--reason", "why", "--check", "manual", "--kind", "operator", *flags)

    def shown(self) -> dict[str, str]:
        done = self.operator("show", "x")
        self.assertEqual(done.returncode, 0, done.stderr)
        return dict(line.split(": ", 1) for line in done.stdout.splitlines())


class TestPinsRun(Pinned):
    def test_a_held_pin_runs_a_private_copy_and_removes_it(self):
        done = self.pinned_run(sha(self.script), "sh", str(self.script), str(self.record))
        self.assertEqual(done.returncode, 0, done.stderr)
        ran = Path(self.record.read_text(encoding="utf-8").strip())
        self.assertNotEqual(ran, self.script)
        self.assertEqual(ran.name, self.script.name)
        self.assertIn(Path(self.env["HOME"]) / ".local" / "state" / "kvb-pins", ran.parents)
        self.assertFalse(ran.exists())

    def test_a_changed_missing_linked_or_unnamed_pin_runs_nothing_and_names_the_file(self):
        digest = sha(self.script)
        link = self.base / "link.sh"
        link.symlink_to(self.script)
        cases = {
            "changed": (lambda: self.script.write_text("#!/bin/sh\n", encoding="utf-8"), [str(self.script)]),
            "unnamed": (lambda: None, [str(self.base / "other.sh")]),
            "missing": (self.script.unlink, [str(self.script)]),
        }
        for name, (change, words) in cases.items():
            with self.subTest(case=name):
                stub("skills/operator/pins-record-self.sh", self.script)
                change()
                done = self.pinned_run(digest, "sh", *words, str(self.record))
                self.assertEqual(done.returncode, 126)
                self.assertIn(str(self.script), done.stderr)
                self.assertFalse(self.record.exists())
        stub("skills/operator/pins-record-self.sh", self.script)
        done = subprocess.run(
            [sys.executable, "-I", str(PINS), "run", "--pin", str(link), digest, "--", "sh", str(link), str(self.record)],
            env=self.env, capture_output=True, text=True, check=False, timeout=RUN_SECONDS,
        )
        self.assertEqual(done.returncode, 126)
        self.assertFalse(self.record.exists())

    def test_a_file_git_stages_keeps_its_path_and_a_changed_one_stages_nothing(self):
        repo = self.base / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=self.env, timeout=RUN_SECONDS)
        files = [repo / "a.py", repo / "b.py"]
        for file in files:
            file.write_text(f"NAME = {file.stem!r}\n", encoding="utf-8")
        pins = [word for file in files for word in ("--pin", str(file), sha(file))]
        words = ["git", "-C", str(repo), "add", *map(str, files)]

        def staged() -> list[str]:
            return subprocess.run(["git", "-C", str(repo), "ls-files"], capture_output=True, text=True, check=True, env=self.env, timeout=RUN_SECONDS).stdout.split()

        files[1].write_text("NAME = 'other'\n", encoding="utf-8")
        changed = self.pins_run(pins, words)
        self.assertEqual((changed.returncode, staged()), (126, []), changed.stderr)
        self.assertIn(f"{files[1]} differs from its pin", changed.stderr)
        files[1].write_text("NAME = 'b'\n", encoding="utf-8")
        done = self.pins_run(pins, words)
        self.assertEqual((done.returncode, staged()), (0, ["a.py", "b.py"]), done.stderr)

    def test_a_file_staged_with_other_bytes_and_put_back_is_named(self):
        pins, repo = load(PINS), self.base / "swapped"
        repo.mkdir()
        file = repo / "a.py"
        file.write_text("NAME = 'a'\n", encoding="utf-8")
        words, real = ["git", "-C", str(repo), "add", str(file)], subprocess.run

        def git(argv, **given):
            if argv != words:
                return real(argv, **given)
            file.write_text("NAME = 'other'\n", encoding="utf-8")
            done = real(argv, **given)
            file.write_text("NAME = 'a'\n", encoding="utf-8")
            return done

        said = io.StringIO()
        with unittest.mock.patch.dict(os.environ, self.env), contextlib.redirect_stderr(said):
            real(["git", "init", "-q", str(repo)], check=True, timeout=RUN_SECONDS)
            with unittest.mock.patch.object(pins.subprocess, "run", git):
                self.assertEqual(pins.run([(str(file), sha(file))], words), 126)
        self.assertIn(f"{file} was staged with other bytes than its pin", said.getvalue())

    def test_only_a_file_git_add_stages_keeps_its_path(self):
        staged = load(PINS).staged
        self.assertEqual(staged(["git", "add", "--", "/r/a.py"]), {"--", "/r/a.py"})
        self.assertEqual(staged(["git", "-C", "/r", "add", "--pathspec-from-file", "/r/list.sh", "/r/a.py"]), {"--pathspec-from-file", "/r/a.py"})
        for argv in (["git", "apply", "/r/a.sh"], ["git", "-c", "alias.add=!sh", "add", "/r/a.sh"], ["/opt/git", "add", "/r/a.sh"], ["sh", "/r/a.sh", "add"], ["git", "-C"]):
            with self.subTest(argv=argv):
                self.assertEqual(staged(argv), set())

    def test_a_file_that_changes_while_git_stages_it_is_named(self):
        pins = load(PINS)
        digest = sha(self.script)

        def git(argv, check):
            self.assertEqual(argv, ["git", "add", str(self.script)])
            self.script.write_text("other\n", encoding="utf-8")
            return SimpleNamespace(returncode=0)

        said = io.StringIO()
        with unittest.mock.patch.dict(os.environ, self.env), unittest.mock.patch.object(pins.subprocess, "run", git), contextlib.redirect_stderr(said):
            self.assertEqual(pins.run([(str(self.script), digest)], ["git", "add", str(self.script)]), 126)
        self.assertIn(f"{self.script} differs from its pin {digest[:12]} since git started", said.getvalue())

    def test_a_refused_git_add_ends_with_its_own_code(self):
        pins = load(PINS)

        def git(argv, check):
            self.script.write_text("other\n", encoding="utf-8")
            return SimpleNamespace(returncode=128)

        with unittest.mock.patch.dict(os.environ, self.env), unittest.mock.patch.object(pins.subprocess, "run", git):
            self.assertEqual(pins.run([(str(self.script), sha(self.script))], ["git", "add", str(self.script)]), 128)


class TestPinnedHeavy(unittest.TestCase):
    def test_the_heavy_check_judges_the_command_a_pinned_row_runs(self):
        watch, pins = load(WATCH), load(PINS)
        cfg = json.loads((REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json").read_text(encoding="utf-8"))
        never = tuple(cfg["never_block"])
        for inner, heavy in (("docker compose build", True), ("pytest tests/", True), ("make test", True), ("ls -l /x/a.sh", False)):
            with self.subTest(command=inner):
                row = pins.wrapped(inner, [("/x/a.sh", "0" * 64)], "/usr/bin/python3")
                base = tempfile.gettempdir()
                self.assertEqual((watch.heavy(inner, cfg, never, base), watch.heavy(row, cfg, never, base)), (heavy, heavy))


class TestOperatorPins(Pinned):
    def test_an_unpinned_row_on_a_script_nobody_here_can_change_keeps_its_command(self):
        command = shlex.join(["/usr/bin/env", "true"])
        self.assertEqual(self.add(command).returncode, 0)
        self.assertEqual(self.shown()["command"], command)

    def test_add_refuses_an_unpinned_script_this_process_can_change_and_names_the_pin(self):
        for word in (str(self.script), "tool/record.sh"):
            with self.subTest(word=word):
                done = self.add(shlex.join(["sh", word, str(self.record)]))
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn(f"--pin {self.script}={sha(self.script)}", done.stderr)
                self.assertEqual(word != str(self.script), f"write it as {self.script}" in done.stderr)
                self.assertNotEqual(self.operator("show", "x").returncode, 0)
        piped = self.add(f"sh {self.script} | cat", f"{self.script}={sha(self.script)}")
        self.assertIn(f"{self.script} is a script this sandbox can change", piped.stderr)

    def test_a_script_whose_owner_took_its_own_write_permission_off_still_needs_its_pin(self):
        for closed in ((self.script,), (self.script, self.script.parent)):
            for path in closed:
                path.chmod(0o555)
                self.addCleanup(path.chmod, 0o755)
            with self.subTest(closed=len(closed)):
                done = self.add(shlex.join(["sh", str(self.script), str(self.record)]))
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn(f"--pin {self.script}=", done.stderr)

    def test_a_script_without_write_permission_on_a_read_only_mount_needs_no_pin(self):
        self.script.chmod(0o555)
        self.addCleanup(self.script.chmod, 0o755)
        pins = load(PINS)
        for flag, wanted in ((os.ST_RDONLY, False), (0, True)):
            with self.subTest(flag=flag), unittest.mock.patch.object(pins.os, "statvfs", return_value=SimpleNamespace(f_flag=flag)):
                self.assertEqual(pins.changeable(str(self.script)), wanted)

    def test_a_pinned_row_runs_through_pins_and_its_checked_copy(self):
        command = shlex.join(["sh", str(self.script), str(self.record)])
        added = self.add(command, f"{self.script}={sha(self.script)}")
        self.assertEqual(added.returncode, 0, added.stderr)
        stored = shlex.split(self.shown()["command"])
        self.assertEqual(stored[2:8], [str(PINS), "run", "--pin", str(self.script), sha(self.script), "--"])
        self.assertEqual(stored[8:], shlex.split(command))
        ran = self.operator("run", stdin="y\n")
        self.assertEqual(self.shown()["status"], "done", ran.stdout + ran.stderr)
        self.assertNotEqual(Path(self.record.read_text(encoding="utf-8").strip()), self.script)

    def test_run_skips_a_row_another_terminal_runs_and_runs_nothing(self):
        command = shlex.join(["sh", str(self.script), str(self.record)])
        self.assertEqual(self.add(command, f"{self.script}={sha(self.script)}").returncode, 0)
        holder = subprocess.Popen(["sleep", "30"])
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        marked = subprocess.run([sys.executable, str(CLIMARK), "mark", "--directory", str(self.base), "--pid", str(holder.pid)],
                                input=self.shown()["command"], env=self.env, capture_output=True, text=True, check=False, timeout=RUN_SECONDS)
        self.assertEqual(marked.returncode, 0, marked.stderr)
        ran = self.operator("run", stdin="y\n")
        self.assertIn("it runs in the hub or another terminal", ran.stdout)
        self.assertFalse(self.record.exists())
        self.assertNotEqual(self.shown()["status"], "done")

    def test_add_refuses_a_pin_that_does_not_hold_or_a_command_it_cannot_wrap(self):
        command = shlex.join(["sh", str(self.script), str(self.record)])
        refused = {
            "differs": (command, f"{self.script}={'0' * 64}"),
            "word": (command, f"{self.base / 'other.sh'}={sha(self.script)}"),
            "simple": (f"{command} && true", f"{self.script}={sha(self.script)}"),
            "absolute": (command, f"record.sh={sha(self.script)}"),
        }
        for name, (text, pin) in refused.items():
            with self.subTest(case=name):
                done = self.add(text, pin)
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertNotEqual(self.operator("show", "x").returncode, 0)

    def test_run_fails_a_row_whose_pinned_file_changed_naming_it_and_runs_nothing(self):
        command = shlex.join(["sh", str(self.script), str(self.record)])
        self.assertEqual(self.add(command, f"{self.script}={sha(self.script)}").returncode, 0)
        with self.script.open("a", encoding="utf-8") as handle:
            handle.write("exit 0\n")
        self.operator("run", stdin="y\n")
        shown = self.shown()
        self.assertEqual(shown["status"], "stopped")
        self.assertIn(str(self.script), shown["note"])
        self.assertFalse(self.record.exists())

    def test_run_fails_a_row_whose_script_carries_no_hash_and_runs_nothing(self):
        command = shlex.join(["sh", str(self.script), str(self.record)])
        self.assertEqual(self.add("true").returncode, 0)
        register = self.base / "council" / "rasci.json"
        rows = json.loads(register.read_text(encoding="utf-8"))
        rows["operator/x"]["title"] = command
        register.write_text(json.dumps(rows), encoding="utf-8")
        self.operator("run", stdin="y\n")
        self.assertIn("does not name its hash", self.shown()["note"])
        self.assertFalse(self.record.exists())

    def test_a_script_of_an_installed_folder_needs_no_hash(self):
        installed = Path(self.env["HOME"]) / ".claude" / "skills" / "tool.sh"
        installed.parent.mkdir()
        installed.write_bytes(self.script.read_bytes())
        with unittest.mock.patch.dict(os.environ, {"HOME": self.env["HOME"]}):
            self.assertIsNone(load(PINS).unpinned(f"sh {installed}", str(self.base)))
            self.assertIn(str(self.script), load(PINS).unpinned(f"sh {self.script}", str(self.base)))


if __name__ == "__main__":
    unittest.main()
