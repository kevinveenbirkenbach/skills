from __future__ import annotations

import datetime
import importlib
import json
import os
import subprocess
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

from _livefail_support import (
    DEADLINE,
    FAILURES,
    LIVEFAIL,
    PROGRAMS,
    SECONDS,
    XDIST,
    LivefailCase,
    load,
    named,
)


class TestLiveFile(LivefailCase):
    def read_while_running(self, *args: str) -> list[dict]:
        """Returns:
            What the live file held after the run, checked to be the three
            failures it held while test_slow was still waiting.
        """
        self.made("runs/kinds.py", "runs/waits.py")
        with subprocess.Popen(self.command("-p", "livefail", *args), cwd=self.folder, env=self.loaded(self.live),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as run:
            try:
                deadline = time.monotonic() + DEADLINE
                while len(self.rows()) < len(FAILURES) and time.monotonic() < deadline:
                    time.sleep(0.01)
                early = self.rows()
                self.assertIsNone(run.poll())
            finally:
                (self.folder / "go").touch()
            self.assertEqual(run.wait(DEADLINE), 1)
        self.assertEqual(named(early), FAILURES)
        self.assertEqual(self.rows(), early)
        return early

    def test_every_failure_stands_in_the_file_while_a_later_test_still_runs(self):
        begun = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
        rows = self.read_while_running()
        self.assertEqual([(row["done"], row["all"]) for row in rows], [(2, 5), (3, 5), (4, 5)])
        for row in rows:
            self.assertTrue(begun <= datetime.datetime.fromisoformat(row["at"]) <= datetime.datetime.now(datetime.UTC), row["at"])
        self.assertEqual(self.live.stat().st_mode & 0o777, 0o600)

    @XDIST
    def test_two_workers_write_each_failure_once_and_count_the_tests_of_both(self):
        rows = self.read_while_running("-n", "2")
        done = [row["done"] for row in rows]
        self.assertEqual(done, sorted(done))
        self.assertLessEqual(done[-1], 5)
        self.assertGreaterEqual(done[-1], len(FAILURES))
        self.assertEqual({row["all"] for row in rows}, {5})

    @XDIST
    def test_a_test_another_worker_still_runs_is_not_done(self):
        self.made("runs/two_workers.py")
        self.run_made("-p", "livefail", "-n", "2", env=self.loaded(self.live))
        self.assertEqual([(row["done"], row["all"]) for row in self.rows()], [(1, 2)])

    @XDIST
    def test_a_worker_that_dies_is_one_failure_of_the_test_it_ran(self):
        self.made("runs/dies.py")
        self.run_made("-p", "livefail", "-n", "2", env=self.loaded(self.live))
        [row] = self.rows()
        self.assertEqual((row["test"], row["error"].count("crashed")), ("test_made.py::test_dies", 1))

    def test_a_test_that_fails_in_call_and_teardown_and_a_strict_xpass_are_written(self):
        self.made("runs/phases.py")
        self.run_made("-p", "livefail", env=self.loaded(self.live))
        self.assertEqual([(row["test"].partition("::")[2], row["phase"]) for row in self.rows()], [
            ("test_twice", "call"), ("test_twice", "teardown"), ("test_mended", "call"),
            ("test_parts_and_more [first] (size=1)", "call"), ("test_parts_and_more", "call"),
            ("test_parts_and_mended [part] (size=3)", "call"), ("test_parts_and_mended", "call"),
            ("test_parts_only [only] (size=2)", "call"),
        ])

    def test_a_test_that_patches_what_writes_the_line_keeps_its_line(self):
        self.made("runs/patched.py")
        self.run_made("-s", "-p", "livefail", env=self.loaded(self.live))
        self.assertEqual(len(self.rows()), 8)

    def test_each_run_of_one_process_writes(self):
        self.made("runs/fails.py")
        subprocess.run([sys.executable, str(PROGRAMS / "runs" / "thrice.py")], cwd=self.folder, env={**self.loaded(self.live), "PYTEST_ADDOPTS": "-p livefail"},
                       stdout=subprocess.DEVNULL, check=True, timeout=DEADLINE)
        self.assertEqual(len(self.rows()), 3)


class TestTheRunStaysAsItIs(LivefailCase):
    def seen(self, *args: str, env: dict[str, str]) -> tuple[int, str, str]:
        run = self.run_made(*args, env=env)
        return run.returncode, SECONDS.sub("s", run.stdout), SECONDS.sub("s", run.stderr)

    def test_the_output_is_the_same_without_the_variable_and_with_it(self):
        self.made("runs/kinds.py")
        without = self.seen(env=self.plain)
        self.assertEqual(without[0], 1)
        self.assertEqual(self.seen("-p", "livefail", env=self.loaded(None)), without)
        self.assertEqual(set(self.folder.parent.iterdir()), {self.folder, self.state})
        self.assertEqual(self.seen("-p", "livefail", env=self.loaded(self.live)), without)
        self.assertEqual(named(self.rows()), FAILURES)

    def test_a_file_that_cannot_be_written_gives_one_warning_and_the_same_end(self):
        self.made("runs/kinds.py")
        end = self.seen("-W", "error", env=self.plain)
        os.mkfifo(self.folder.parent / "pipe")
        for path in ("/dev/full", self.folder.parent / "pipe", self.folder.parent / "missing" / "live.jsonl", self.folder):
            with self.subTest(path=str(path)):
                code, out, err = self.seen("-W", "error", "-p", "livefail", env=self.loaded(path))
                warnings = [line for line in out.splitlines() if line.startswith("livefail: ")]
                self.assertEqual(len(warnings), 1, out)
                self.assertIn(str(path), warnings[0])
                self.assertEqual((code, out.splitlines()[-1], err), (end[0], end[1].splitlines()[-1], end[2]))

    def test_without_a_terminal_reporter_a_file_that_cannot_be_written_ends_the_same(self):
        self.made("runs/kinds.py")
        run = self.run_made("-p", "livefail", "-p", "no:terminal", env=self.loaded(self.folder))
        self.assertEqual((run.returncode, run.stderr), (1, ""))

    def test_a_relative_file_stays_the_same_for_a_test_that_changes_the_folder(self):
        self.made("runs/moves.py")
        self.run_made("-p", "livefail", env=self.loaded(Path("..", self.live.name)))
        self.assertEqual(len(self.rows()), 1)

    def test_a_file_that_breaks_while_the_run_goes_on_gives_one_warning(self):
        self.made("runs/kinds.py", "runs/unlinks.py")
        run = self.run_made("-p", "livefail", env=self.loaded(self.live))
        self.assertEqual(run.stdout.count("livefail: cannot write to "), 1)
        self.assertIn(" 4 failed, ", run.stdout.splitlines()[-1])

    def test_a_file_that_is_there_becomes_private_and_a_link_is_left_alone(self):
        self.made("runs/kinds.py")
        self.live.touch(0o644)
        link = self.folder.parent / "link.jsonl"
        link.symlink_to(self.folder / "test_made.py")
        self.run_made("-p", "livefail", env=self.loaded(self.live))
        self.assertEqual((self.live.stat().st_mode & 0o777, named(self.rows())), (0o600, FAILURES))
        before = (self.folder / "test_made.py").read_bytes()
        self.assertIn("livefail: cannot write to ", self.run_made("-p", "livefail", env=self.loaded(link)).stdout)
        self.assertEqual((self.folder / "test_made.py").read_bytes(), before)

    def test_a_pipe_and_a_file_with_a_second_name_are_refused(self):
        pipe, file, second = (self.folder.parent / name for name in ("pipe", "file", "second"))
        os.mkfifo(pipe)
        reader = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close, reader)
        file.touch()
        file.chmod(0o644)
        second.hardlink_to(file)
        for path in (pipe, second):
            with self.subTest(path=path.name):
                self.assertRaises(PermissionError, load(LIVEFAIL).Recorder({"KVB_LIVEFAIL": str(path)}).append, b"line\n")
        self.assertEqual((os.read(reader, 9), file.read_bytes(), file.stat().st_mode & 0o777), (b"", b"", 0o644))

    def test_a_line_the_file_does_not_take_whole_or_another_user_could_read_is_refused(self):
        for name, wrong in (("write", lambda _, line: len(line) - 1), ("geteuid", lambda: os.geteuid() + 1)):
            module = load(LIVEFAIL)
            self.live.unlink(missing_ok=True)
            with self.subTest(name=name), unittest.mock.patch.object(module, name, wrong):
                self.assertRaises(OSError, module.Recorder({"KVB_LIVEFAIL": str(self.live)}).append, b"line\n")
                self.assertEqual(self.live.read_bytes(), b"")

    def test_a_line_behind_one_the_file_took_a_part_of_is_whole(self):
        module = load(LIVEFAIL)
        append = module.Recorder({"KVB_LIVEFAIL": str(self.live)}).append
        with unittest.mock.patch.object(module, "write", lambda file, line: os.write(file, line[:3])):
            self.assertRaises(OSError, append, b"first\n")
        append(b"second\n")
        append(b"third\n")
        self.assertEqual(self.live.read_bytes(), b"fir\nsecond\nthird\n")

    def meet(self, fault: BaseException) -> unittest.mock.MagicMock:
        """Returns:
            What pytest's terminal reporter was told when fault came while a
            line was written.
        """
        recorder = load(LIVEFAIL).Recorder({"KVB_LIVEFAIL": str(self.live)})
        recorder.pytest_sessionstart(session := unittest.mock.MagicMock())
        with unittest.mock.patch.object(recorder, "row", side_effect=fault):
            recorder.pytest_runtest_logreport(unittest.mock.MagicMock(failed=True))
        return session.config.pluginmanager.get_plugin.return_value.write_line

    def test_whatever_goes_wrong_with_a_line_is_told_and_never_raised(self):
        class Own(Exception):
            pass

        class Mute(Exception):
            def __str__(self):
                raise ValueError

        pytest = importlib.import_module("pytest")
        for fault in (OSError, KeyError, RecursionError, MemoryError, DeprecationWarning, Own, Mute, pytest.fail.Exception, pytest.skip.Exception):
            with self.subTest(fault=fault.__name__):
                told = self.meet(fault("broken"))
                told.assert_called_once()
                self.assertIn("str() failed" if fault is Mute else "broken", told.call_args[0][0])

    def test_the_warning_is_made_as_python_3_9_can_make_it(self):
        with unittest.mock.patch("traceback.format_exception_only", lambda kind, error, /: [f"{kind.__name__}: {error}"]):
            self.assertIn("OSError: broken", self.meet(OSError("broken")).call_args[0][0])

    def test_the_warning_names_the_error_and_not_a_note_or_a_place_of_it(self):
        for fault, line in ((OSError("broken"), "OSError: broken"), (SyntaxError("broken", ("a.py", 1, 1, "a b")), "SyntaxError: broken")):
            fault.add_note("see the manual")
            with self.subTest(line=line):
                self.assertIn(f": {line}; ", self.meet(fault).call_args[0][0])

    def test_what_is_meant_to_end_the_run_ends_it_while_a_line_is_written(self):
        for fault in (KeyboardInterrupt, SystemExit, importlib.import_module("pytest").exit.Exception):
            with self.subTest(fault=fault.__name__), self.assertRaises(fault):
                self.meet(fault("stop"))

    def test_a_test_that_patches_what_masks_the_line_does_not_end_the_run(self):
        self.made("runs/stubs.py")
        run = self.run_made("-p", "livefail", env=self.loaded(self.live))
        self.assertEqual(run.returncode, 1, run.stdout)
        self.assertIn("2 failed, 1 passed", run.stdout.splitlines()[-1])
        self.assertEqual(run.stdout.count("livefail: cannot write to "), 1)

    def test_a_pytest_a_test_starts_writes_nothing_and_finds_the_standard_library(self):
        self.made("jobs/starts_pytest.py", "runs/fails.py")
        self.also_made("jobs/inner.py", "inner.py")
        self.run_made(env={**self.loaded(self.live), "PYTEST_ADDOPTS": "-q -p livefail"})
        self.assertEqual([row["test"] for row in self.rows()], ["test_made.py::test_fails"])


class TestShow(LivefailCase):
    def show(self, path: Path, **env: str) -> tuple[int, str, str]:
        run = subprocess.run([sys.executable, str(LIVEFAIL), "show", str(path)], env={**self.plain, **env}, capture_output=True, text=True, check=False, timeout=DEADLINE)
        return run.returncode, run.stdout, run.stderr

    def test_it_prints_percent_test_and_first_line_and_names_a_cut_line(self):
        rows = [
            {"at": "", "done": 3, "all": 20, "test": "test_a.py::test_b", "phase": "call", "error": "assert 1 == 2\nmore"},
            {"at": "", "done": 20, "all": 20, "test": "test_a.py::test_c", "phase": "setup", "error": "\x1b[31mred\udcff"},
        ]
        broken = ['{"at": "20', "[" * 100_000, '{"done": 1' + "0" * 400 + ', "all": 1.5, "test": "", "error": ""}']
        self.live.write_text("\n".join([*map(json.dumps, rows), *broken]), encoding="utf-8")
        code, out, err = self.show(self.live)
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [" 15 %  test_a.py::test_b  assert 1 == 2", "100 %  test_a.py::test_c  ?[31mred?"])
        self.assertEqual([line.split(" of ")[0] for line in err.splitlines()], ["livefail: line 3", "livefail: line 4", "livefail: line 5"])

    def test_a_character_the_output_lacks_hides_no_failure(self):
        self.live.write_text(json.dumps({"done": 1, "all": 2, "test": "test_a.py::test_caf\xe9", "error": "x"}), encoding="utf-8")
        self.assertEqual(self.show(self.live, PYTHONIOENCODING="ascii"), (0, " 50 %  test_a.py::test_caf?  x\n", ""))

    def test_a_file_it_cannot_read_exits_2(self):
        code, out, err = self.show(self.live)
        self.assertEqual((code, out), (2, ""))
        self.assertIn(str(self.live), err)


if __name__ == "__main__":
    unittest.main()
