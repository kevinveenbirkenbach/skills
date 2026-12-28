from __future__ import annotations

import ast
import collections
import concurrent.futures
import contextlib
import errno
import hashlib
import importlib.util
import io
import os
import queue
import shutil
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

from _livefail_support import (
    COUNCIL,
    DEADLINE,
    FAILURES,
    LEAKS,
    LIVEFAIL,
    LOADER,
    PROGRAMS,
    SAFEPLACE,
    SECONDS,
    SKILLS,
    LivefailCase,
    load,
    named,
)

INFO = "livefail-1+kvb.local.dist-info"


class TestJobEnvironment(LivefailCase):
    def test_every_pytest_of_a_job_writes_and_no_program_of_it_meets_the_queue_script(self):
        self.made("runs/kinds.py")
        env = load(LIVEFAIL).environment(self.plain, self.live)
        named_by_job = subprocess.run([sys.executable, str(PROGRAMS / "jobs" / "names_queue.py")], env=env, capture_output=True, text=True, check=False, timeout=DEADLINE)
        self.assertEqual((named_by_job.stdout, named_by_job.stderr), (f"{queue.__file__}\n", ""))
        for options in ([], ["-k", "test_fails"]):
            subprocess.run([sys.executable, "-m", "pytest", "-q", *options], cwd=self.folder, env=env, stdout=subprocess.DEVNULL, check=False, timeout=DEADLINE)
        self.assertEqual(named(self.rows()), FAILURES + collections.Counter(failure for failure in FAILURES if "test_fails" in failure[0]))

    def test_a_job_with_a_path_of_its_own_runs_as_before(self):
        self.made("runs/fails.py")
        env = load(LIVEFAIL).environment(self.plain, self.live)
        for command in (["env", "PYTHONPATH=.", sys.executable, "-m", "pytest"], [sys.executable, "-I", "-m", "pytest"]):
            with self.subTest(command=" ".join(command)):
                seen = [subprocess.run(command, cwd=self.folder, env=given, capture_output=True, text=True, check=False, timeout=DEADLINE) for given in (self.plain, env)]
                self.assertEqual(*[(run.returncode, SECONDS.sub("s", run.stdout), run.stderr) for run in seen])

    def loader_folder(self) -> Path:
        """Returns:
            The folder with the loader, which environment() makes.
        """
        return self.state / "agents-council" / "livefail" / hashlib.sha256(os.fsencode(LIVEFAIL)).hexdigest()[:16]

    def test_what_the_job_already_sets_stays(self):
        given = {"PYTHONPATH": "/a:/b", "PYTEST_ADDOPTS": "-q", "OTHER": "kept"}
        self.assertEqual(load(LIVEFAIL).environment(given, self.live), {
            **given, "PYTHONPATH": f"/a:/b:{self.loader_folder()}", "KVB_LIVEFAIL": str(self.live),
        })
        self.assertEqual(set(self.live.parent.iterdir()), {self.folder, self.state})

    def test_a_link_and_a_loader_of_another_text_are_made_anew(self):
        loader = self.loader_folder() / "livefail.py"
        load(LIVEFAIL).environment(self.plain, self.live)
        text = LOADER.read_text(encoding="utf-8")
        loader.write_text("an earlier version", encoding="utf-8")
        with loader.open(encoding="utf-8") as read:
            load(LIVEFAIL).environment(self.plain, self.live)
            self.assertEqual((read.read(), loader.read_text(encoding="utf-8")), ("an earlier version", text))
        for name, make in (
            ("link", lambda: loader.symlink_to(LOADER)), ("link to nothing", lambda: loader.symlink_to(self.folder / "gone.py")),
            ("loader", lambda: loader.write_text("half", encoding="utf-8")),
        ):
            with self.subTest(name=name):
                loader.unlink()
                make()
                load(LIVEFAIL).environment(self.plain, self.live)
                self.assertFalse(loader.is_symlink())
                self.assertNotIn(".", [path.name[0] for path in loader.parent.iterdir()])
                self.assertEqual((loader.read_text(encoding="utf-8"), LOADER.read_text(encoding="utf-8")), (text, text))

    def installed(self) -> dict[str, Path]:
        """Returns:
            The scripts the plugin is made of, by their names, in a copy of
            their skills, which a test can take away as scripts/install.sh
            does.
        """
        scripts = LIVEFAIL, LOADER, SAFEPLACE, LEAKS, COUNCIL / "councilroot.py", COUNCIL / "nofollow.py"
        copies = {script.name: self.folder.parent / "skills" / script.relative_to(SKILLS) for script in scripts}
        for script in scripts:
            copies[script.name].parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(script, copies[script.name])
        return copies

    def test_an_install_that_runs_while_a_job_starts_leaves_the_job_as_it_was(self):
        copies = self.installed()
        module = load(copies["livefail.py"])
        for name in ("loader.py", "councilroot.py", "safeplace.py"):
            whole = copies[name].read_text(encoding="utf-8")
            lines = whole.splitlines(keepends=True)
            for kept in (None, *range(0, len(lines) - 1, 50 if name == "councilroot.py" else 1)):
                copies[name].unlink()
                if kept is not None:
                    copies[name].write_text("".join(lines[:kept]), encoding="utf-8")
                told = io.StringIO()
                with self.subTest(name=name, kept=kept), contextlib.redirect_stderr(told):
                    self.assertEqual(module.environment(self.plain, self.live), self.plain)
                    self.assertEqual(len(told.getvalue().splitlines()), 1)
                    self.assertEqual([path for path in self.state.rglob("*") if name != "safeplace.py" or not path.is_dir()], [])
                copies[name].write_text(whole, encoding="utf-8")
        self.assertNotEqual(module.environment(self.plain, self.live), self.plain)

    def test_a_run_during_an_install_runs_every_test_and_the_next_one_writes_again(self):
        self.made("runs/kinds.py")
        source = self.installed()["livefail.py"]
        env = load(source).environment(self.plain, self.live)
        whole = source.read_text(encoding="utf-8")
        cuts = {"in a line": "der:\n", "between two functions": "def pytest_addoption", "in the function pytest calls": "    if taken.get(", "before the last function": "def main("}
        states = {"gone": None, "empty": "", **{state: whole[:whole.index(cut)] for state, cut in cuts.items()}}
        end = self.run_made("-q", env=self.plain)
        self.assertIn("2 failed, 2 passed, 1 error", end.stdout)
        for options, kinds in ((["-q"], states), (["-q", "-n", "2"], ["gone"] if importlib.util.find_spec("xdist") else [])):
            for state in kinds:
                source.unlink(missing_ok=True)
                if states[state] is not None:
                    source.write_text(states[state], encoding="utf-8")
                with self.subTest(state=state, options=options):
                    run = self.run_made(*options, env=env)
                    self.assertEqual((run.returncode, SECONDS.sub("s", run.stdout.splitlines()[-1])), (1, SECONDS.sub("s", end.stdout.splitlines()[-1])), run.stderr)
                    self.assertRegex(run.stderr, r"\Alivefail: failures of this run show at its end only: [^\n]+\n\Z")
                    self.assertFalse(self.live.exists())
        source.write_text(whole, encoding="utf-8")
        shutil.rmtree(source.with_name("__pycache__"), ignore_errors=True)
        self.assertEqual(self.run_made(env=env).stderr, "")
        self.assertEqual(named(self.rows()), FAILURES)
        self.assertEqual(list((self.folder.parent / "skills").rglob("__pycache__")), [])

    def test_a_run_without_the_skill_runs_every_test_also_where_stderr_takes_nothing(self):
        self.made("runs/kinds.py")
        source = self.installed()["livefail.py"]
        env = load(source).environment(self.plain, self.live)
        source.unlink()
        reader, closed = os.pipe()
        os.close(reader)
        self.addCleanup(os.close, closed)
        run = subprocess.run(self.command("-q"), cwd=self.folder, env=env, stdout=subprocess.PIPE, stderr=closed, text=True, check=False, timeout=DEADLINE)
        self.assertIn("2 failed, 2 passed, 1 error", run.stdout)

    def test_the_function_that_tells_that_a_file_is_whole_is_its_last_one(self):
        for file, name in ((LIVEFAIL, "main"), (LEAKS, "main"), (COUNCIL / "councilroot.py", "main"), (SAFEPLACE, "closed")):
            with self.subTest(file=file.name):
                *_, last = (part for part in ast.parse(file.read_text(encoding="utf-8")).body if not isinstance(part, ast.If))
                self.assertEqual((type(last), last.name), (ast.FunctionDef, name))

    def test_a_pytest_started_after_the_install_by_a_test_from_before_it_writes_nothing(self):
        source = self.installed()["livefail.py"]
        env = load(source).environment(self.plain, self.live)
        away = source.rename(source.with_suffix(".away"))
        self.made("jobs/starts_pytest.py")
        self.also_made("jobs/inner.py", "inner.py")
        run = self.run_made(env={**env, "AWAY": str(away), "PLUGIN": str(source)})
        self.assertEqual((run.returncode, self.live.exists()), (0, False), run.stdout)

    def test_a_run_that_finds_no_whole_leaks_ends_the_same_and_writes_no_error(self):
        self.made("runs/kinds.py")
        copies = self.installed()
        patterns = copies["leaks.py"]
        env = load(copies["livefail.py"]).environment(self.plain, self.live)
        whole = patterns.read_text(encoding="utf-8")
        end = self.run_made(env=self.plain)
        for state, text in {"gone": None, "empty": "", "in a line": whole[:whole.index("ASSIGNED =") + 30], "in random_word()": whole[:whole.index("    kinds = ")]}.items():
            patterns.unlink(missing_ok=True)
            if text is not None:
                patterns.write_text(text, encoding="utf-8")
            with self.subTest(state=state):
                run = self.run_made(env=env)
                self.assertEqual((run.returncode, SECONDS.sub("s", run.stdout.splitlines()[-1]), run.stderr), (end.returncode, SECONDS.sub("s", end.stdout.splitlines()[-1]), ""))
                self.assertEqual(run.stdout.count("livefail: cannot write to "), 1)
                self.assertFalse(self.live.exists())

    def test_only_the_user_can_write_the_loader_whatever_the_umask_is(self):
        self.addCleanup(os.umask, os.umask(0))
        load(LIVEFAIL).environment(self.plain, self.live)
        folder = self.loader_folder()
        self.assertEqual({path.name: oct(path.stat().st_mode & 0o777) for path in (*folder.parents[:2], folder, *folder.rglob("*"))}, {
            "agents-council": "0o700", "livefail": "0o700", folder.name: "0o700", INFO: "0o700",
            "livefail.py": "0o600", "source.json": "0o600", "METADATA": "0o600", "entry_points.txt": "0o600",
        })

    def test_a_test_of_the_job_finds_only_the_path_the_job_set(self):
        self.made("jobs/finds_no_plugin.py")
        self.also_made("jobs/finds_no_plugin.py", "conftest.py")
        run = self.run_made(env=load(LIVEFAIL).environment({**self.plain, "PYTHONPATH": "/a"}, self.live))
        self.assertEqual(run.returncode, 0, run.stdout)
        self.assertEqual(self.live.read_bytes(), b"")

    def test_jobs_that_start_at_once_all_get_the_plugin(self):
        module = load(LIVEFAIL)
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            for _ in range(20):
                shutil.rmtree(self.state / "agents-council", ignore_errors=True)
                given = list(pool.map(lambda _: module.environment(self.plain, self.live), range(8)))
                self.assertEqual({env["KVB_LIVEFAIL"] for env in given}, {str(self.live)})
        self.assertEqual(sorted(path.name for path in self.loader_folder().iterdir()), [INFO, "livefail.py", "source.json"])

    def test_a_relative_file_is_the_same_for_a_job_in_another_folder(self):
        with contextlib.chdir(self.live.parent):
            env = load(LIVEFAIL).environment(self.plain, Path(self.live.name))
        self.assertEqual((env["KVB_LIVEFAIL"], env["PYTHONPATH"].split(os.pathsep)[-1]), (str(self.live), str(self.loader_folder())))

    def test_the_file_is_named_by_the_folder_that_was_checked_and_not_by_a_link_to_it(self):
        link = self.folder / "link"
        link.symlink_to(self.live.parent)
        self.assertEqual(load(LIVEFAIL).environment(self.plain, link / self.live.name)["KVB_LIVEFAIL"], str(self.live))

    def test_a_folder_that_refuses_the_loader_or_is_open_to_others_leaves_the_job_as_it_was(self):
        load(LIVEFAIL).environment(self.plain, self.live)
        folder = self.loader_folder()
        other = self.folder / "other"
        other.mkdir(0o700)
        for level in (*folder.parents[:2], folder, folder / INFO):
            for name in ("open to all", "open to the group", "a link", "a file"):
                kept = level.rename(self.folder / "kept")
                if name == "a link":
                    level.symlink_to(other)
                elif name == "a file":
                    level.touch(0o600)
                else:
                    level.mkdir()
                    level.chmod(0o777 if name == "open to all" else 0o770)
                told = io.StringIO()
                with self.subTest(level=level.name, name=name), contextlib.redirect_stderr(told):
                    self.assertEqual(load(LIVEFAIL).environment(self.plain, self.live), self.plain)
                    self.assertEqual(len(told.getvalue().splitlines()), 1)
                    self.assertEqual([*other.iterdir(), *(level.iterdir() if level.is_dir() else ())], [])
                (level.unlink if name in ("a link", "a file") else level.rmdir)()
                kept.rename(level)

    def test_a_sandbox_uses_the_folder_a_job_outside_it_has_made(self):
        self.made("runs/kinds.py")
        module, told = load(LIVEFAIL), io.StringIO()
        for made in (False, True):
            if made:
                module.environment(self.plain, self.live)
            read_only = unittest.mock.patch.object(Path, "touch", side_effect=OSError(errno.EROFS, "read-only"))
            with self.subTest(made=made), read_only, contextlib.redirect_stderr(told):
                env = module.environment(self.plain, self.live)
                self.assertEqual((env != self.plain, len(told.getvalue().splitlines())), (made, 1))
        self.run_made(env=env)
        self.assertEqual(named(self.rows()), FAILURES)

    def test_a_file_of_the_loader_that_cannot_be_written_leaves_nothing_behind(self):
        with unittest.mock.patch.object(Path, "write_text", side_effect=OSError(errno.ENOSPC, "full")), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(load(LIVEFAIL).environment(self.plain, self.live), self.plain)
        self.assertEqual([path.name for path in self.state.rglob("*") if not path.is_dir()], [])

    def test_a_link_to_the_skill_gives_the_folder_of_the_skill(self):
        link = self.folder / "link"
        link.symlink_to(LIVEFAIL.parent)
        self.assertEqual(load(link / LIVEFAIL.name).environment(self.plain, self.live), load(LIVEFAIL).environment(self.plain, self.live))

    def test_a_warning_that_stderr_does_not_take_does_not_keep_the_job_from_starting(self):
        for fault in (BrokenPipeError, ValueError("I/O operation on closed file")):
            taken = unittest.mock.Mock(write=unittest.mock.Mock(side_effect=fault))
            with self.subTest(fault=fault), unittest.mock.patch.object(Path, "write_text", side_effect=OSError), contextlib.redirect_stderr(taken):
                self.assertEqual(load(LIVEFAIL).environment(self.plain, self.live), self.plain)
                taken.write.assert_called_once()

    def test_a_folder_others_could_enter_is_closed(self):
        load(LIVEFAIL).environment(self.plain, self.live)
        self.loader_folder().chmod(0o755)
        self.assertNotEqual(load(LIVEFAIL).environment(self.plain, self.live), self.plain)
        self.assertEqual(self.loader_folder().stat().st_mode & 0o777, 0o700)

    def test_ctrl_c_while_the_plugin_is_made_or_loaded_is_not_swallowed(self):
        module = load(LIVEFAIL)
        with unittest.mock.patch.object(module, "neighbour", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, module.environment, self.plain, self.live)
        with unittest.mock.patch.object(Path, "read_text", side_effect=KeyboardInterrupt):
            self.assertRaises(KeyboardInterrupt, load, LOADER)

    def test_a_state_folder_no_path_can_hold_leaves_the_job_as_it_was(self):
        told = io.StringIO()
        with unittest.mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.folder / "a:b")}), contextlib.redirect_stderr(told):
            self.assertEqual(load(LIVEFAIL).environment(self.plain, self.live), self.plain)
        self.assertEqual(len(told.getvalue().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
