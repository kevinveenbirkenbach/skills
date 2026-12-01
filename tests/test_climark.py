from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hub_support import runner

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = REPO_ROOT / "skills" / "kvb-org-operator" / "scripts"
OPERATOR = SCRIPTS / "operator.py"
CLIMARK = SCRIPTS / "climark.py"
HOOK = REPO_ROOT / "skills" / "kvb-org-operator" / "hooks" / "cli-mark.sh"
HOST = os.uname().nodename
WRAPPER = (
    "import importlib.util, sys\n"
    "spec = importlib.util.spec_from_file_location('kvb_operator', sys.argv[1])\n"
    "operator = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(operator)\n"
    "operator.QUEUE = operator.Path(sys.argv[2])\n"
    "sys.argv = [sys.argv[1], 'run']\n"
    "sys.exit(operator.main())\n"
)


def gone_pid() -> int:
    done = subprocess.Popen(["true"])
    done.wait()
    return done.pid


class MarkCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "council"
        self.root.mkdir()
        self.work = self.base / "work"
        self.work.mkdir()
        self.other = self.base / "other"
        self.other.mkdir()
        self.home = self.base / "home"
        self.home.mkdir()
        self.env = {"PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin", "HOME": str(self.home), "AGENTS_COUNCIL_ROOT": str(self.root)}

    def write(self, rows: dict[str, dict]) -> None:
        (self.root / "rasci.json").write_text(json.dumps(rows), encoding="utf-8")

    def register(self) -> dict[str, dict]:
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))

    def row(self, command: str, **fields: object) -> dict:
        return {"title": command, "workdir": str(self.work), "description": "r", "check": "manual", "status": "queued", "roles": {"Operator": "R"}, **fields}

    def marks(self) -> dict[str, dict]:
        return {task: entry["cli"] for task, entry in self.register().items() if "cli" in entry}

    def snapshot(self, name: str) -> dict[str, dict]:
        return {task: entry["cli"] for task, entry in json.loads((self.work / name).read_text(encoding="utf-8")).items() if "cli" in entry}

    def copy(self, name: str) -> str:
        return f"cp {self.root / 'rasci.json'} {name}"

    def climark(self, *args: str, command: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", "-S", str(CLIMARK), *args], input=command, capture_output=True, text=True, env=self.env, check=False)


class TestHookMark(MarkCase):
    def test_mark_takes_exactly_the_rows_command_whitespace_normalized_in_its_directory(self):
        command = f"git push origin {self.work}"
        self.write({
            "operator/push": self.row(command),
            "operator/pick": self.row(command, check="decision"),
            "operator/done": self.row(command, status="done"),
            "work/push": self.row(command),
        })
        for label, typed, directory in (("other command", "git push origin elsewhere", self.work), ("other directory", command, self.other), ("two lines", f"{command}\ntrue", self.work)):
            with self.subTest(label=label):
                self.assertEqual(self.climark("mark", "--directory", str(directory), "--pid", str(os.getpid()), command=typed).returncode, 1)
                self.assertEqual(self.marks(), {})
        done = self.climark("mark", "--directory", str(self.work), "--pid", str(os.getpid()), command=f"  git   push origin\t{self.work} ")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "")
        marks = self.marks()
        self.assertEqual(list(marks), ["operator/push"])
        self.assertEqual({key: marks["operator/push"][key] for key in ("state", "pid", "host")}, {"state": "running", "pid": os.getpid(), "host": HOST})

    def test_mark_keeps_a_live_mark_of_another_process_and_replaces_a_dead_one(self):
        command = "make install"
        live = {"state": "queued", "pid": os.getpid(), "started": "2026-11-30T10:00:00+00:00", "host": HOST}
        self.write({"operator/live": self.row(command, cli=live), "operator/dead": self.row(command, workdir=str(self.other), cli={**live, "pid": gone_pid()})})
        self.assertEqual(self.climark("mark", "--directory", str(self.work), "--pid", "4242", command=command).returncode, 1)
        self.assertEqual(self.marks()["operator/live"], live)
        self.assertEqual(self.climark("mark", "--directory", str(self.other), "--pid", "4242", command=command).returncode, 0)
        self.assertEqual((self.marks()["operator/dead"]["pid"], self.marks()["operator/dead"]["state"]), (4242, "running"))

    def test_unmark_drops_only_the_marks_of_that_process_on_this_host(self):
        mark = {"state": "running", "pid": 4242, "started": "2026-11-30T10:00:00+00:00", "host": HOST}
        self.write({"operator/a": self.row("true", cli=mark), "operator/b": self.row("true", cli={**mark, "pid": 4343}), "operator/c": self.row("true", cli={**mark, "host": "elsewhere"})})
        self.assertEqual(self.climark("unmark", "--pid", "4242").returncode, 0)
        self.assertEqual(sorted(self.marks()), ["operator/b", "operator/c"])

    def test_sweep_drops_the_marks_of_gone_processes_of_this_host_only(self):
        mark = {"state": "running", "pid": os.getpid(), "started": "2026-11-30T10:00:00+00:00", "host": HOST}
        self.write({"operator/live": self.row("true", cli=mark), "operator/gone": self.row("true", cli={**mark, "pid": gone_pid()}), "operator/far": self.row("true", cli={**mark, "pid": gone_pid(), "host": "elsewhere"})})
        done = self.climark("sweep")
        self.assertEqual((done.returncode, done.stdout), (0, "kept 1\n"), done.stderr)
        self.assertEqual(sorted(self.marks()), ["operator/far", "operator/live"])


class TestRunMarks(MarkCase):
    def feed(self, answers: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OPERATOR), "run"], input=answers, capture_output=True, text=True, env={**self.env, "SHELL": "/bin/sh"}, cwd=self.base, check=False)

    def test_run_marks_the_row_running_while_it_runs_and_clears_it_on_every_exit(self):
        for label, tail, status in (("success", "", "done"), ("failure", "; (exit 3)", "stopped"), ("interrupt", "; (exit 130)", "queued")):
            with self.subTest(label=label):
                command = f"{self.copy(f'{label}.json')}{tail}"
                self.write({"operator/step": self.row(command)})
                done = self.feed("y\n")
                self.assertEqual(done.returncode, 0, done.stderr)
                seen = self.snapshot(f"{label}.json")["operator/step"]
                self.assertEqual((seen["state"], seen["host"], isinstance(seen["pid"], int)), ("running", HOST, True))
                self.assertEqual((self.marks(), self.register()["operator/step"]["status"]), ({}, status))

    def test_a_command_that_cannot_start_leaves_no_mark(self):
        gone = self.base / "gone"
        gone.mkdir()
        self.write({"operator/gone": self.row("true", workdir=str(gone))})
        gone.rmdir()
        done = self.feed("y\n")
        self.assertIn("no start (ENOENT)", done.stdout)
        self.assertEqual(self.marks(), {})

    def test_a_skipped_row_is_never_marked(self):
        self.write({"operator/skip": self.row(self.copy("skip.json"))})
        self.assertEqual(self.feed("s\n").returncode, 0)
        self.assertFalse((self.work / "skip.json").exists())
        self.assertEqual(self.marks(), {})

    def queue_config(self) -> None:
        config = self.base / "config.json"
        memory = {"available": -1, "swap_free": -1, "psi_some": 1000, "psi_full": 1000, "swap_out_mb_min": 1e9, "container_swap_gb": 1e9}
        config.write_text(json.dumps({
            "disk": str(self.base), "thresholds_gb": {"warn": 0, "stop": 0, "critical": 0}, "projection_minutes": 30,
            "slot_need_gb": {"operator": 0}, "heavy_commands": [r"\bheavy\b"], "never_block": [],
            "load_limits": {"cpu_percent": 101, "mem_percent": 101, "sample_seconds": 0.1},
            "budget_percent": {"ram": 75, "cpu": 100}, "memory_limits": {"warn": memory, "stop": memory},
        }), encoding="utf-8")
        self.env["AGENTS_COUNCIL_CONFIG"] = str(config)

    def test_a_held_row_is_marked_queued_while_the_queue_waits(self):
        self.queue_config()
        self.write({"operator/heavy": self.row("touch heavy")})
        fake = self.base / "queue.py"
        fake.write_text(
            "import os, shutil, sys\n"
            "if sys.argv[1] == 'hold':\n"
            f"    shutil.copy({str(self.root / 'rasci.json')!r}, {str(self.work / 'held.json')!r})\n"
            "sys.exit(75 if sys.argv[1] == 'hold' else 0)\n",
            encoding="utf-8",
        )
        done = subprocess.run([sys.executable, "-c", WRAPPER, str(OPERATOR), str(fake)], input="h\n", capture_output=True, text=True, env={**self.env, "SHELL": "/bin/sh"}, cwd=self.base, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("not run operator/heavy", done.stdout)
        self.assertEqual(self.snapshot("held.json")["operator/heavy"]["state"], "queued")
        self.assertEqual(self.marks(), {})

    def test_granted_marks_the_row_running_while_its_command_runs(self):
        command = self.copy("granted.json")
        self.write({"operator/heavy": self.row(command)})
        done = subprocess.run(
            [sys.executable, str(OPERATOR), "granted", "operator/heavy", "--dir", str(self.work), "--check", "manual", "--", "/bin/sh", "-ic", command],
            input="y\n", capture_output=True, text=True, env={**self.env, "SHELL": "/bin/sh"}, cwd=self.base, check=False,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.snapshot("granted.json")["operator/heavy"]["state"], "running")
        self.assertEqual(self.marks(), {})


class TestRunnerSweep(MarkCase):
    def host(self) -> runner.Host:
        return runner.Host(shell="/bin/sh", operator=OPERATOR, council=self.root, marker=self.base / "runner-job.json")

    def test_a_killed_shell_loses_its_mark_in_one_runner_cycle_and_an_unchanged_register_spawns_nothing(self):
        shell = subprocess.Popen(["sleep", "30"])
        self.addCleanup(shell.kill)
        mark = {"state": "running", "pid": shell.pid, "started": "2026-11-30T10:00:00+00:00", "host": HOST}
        self.write({"operator/pasted": self.row("make", cli=mark)})
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            kept = runner.sweep_marks(self.host(), None)
            self.assertEqual((kept.kept, list(self.marks())), (1, ["operator/pasted"]))
            shell.kill()
            shell.wait()
            swept = runner.sweep_marks(self.host(), kept)
            self.assertEqual((swept.kept, self.marks()), (0, {}))
            with mock.patch.object(runner.subprocess, "run") as spawned:
                self.assertEqual(runner.sweep_marks(self.host(), swept), swept)
                spawned.assert_not_called()

    def test_no_sweep_without_operator_or_register(self):
        self.assertIsNone(runner.sweep_marks(self.host()._replace(operator=None), None))
        self.assertIsNone(runner.sweep_marks(self.host(), None))


@unittest.skipUnless(shutil.which("bash"), "no bash")
class TestShellHook(MarkCase):
    def shell(self, argv: list[str], lines: list[str]) -> None:
        script = "\n".join([f"source {HOOK}", *lines, ""])
        env = {**self.env, "XDG_RUNTIME_DIR": str(self.base), "HISTFILE": str(self.base / "history"), "HISTCONTROL": "ignorespace"}
        subprocess.run(argv, input=script, capture_output=True, text=True, env=env, cwd=self.base, timeout=60, check=False)

    def lines(self) -> list[str]:
        return [
            f"cd {self.work}",
            self.copy("other.json"),
            "cp  " + self.copy("seen.json").removeprefix("cp ").replace(" ", "   "),
            " " + self.copy("spaced.json"),
            f"cd {self.other}",
            self.copy("seen.json"),
        ]

    def check(self, spaced: bool) -> None:
        self.assertEqual(self.snapshot("other.json"), {})
        self.assertEqual(self.snapshot("seen.json")["operator/pasted"]["state"], "running")
        if spaced:
            self.assertEqual(self.snapshot("spaced.json"), {})
        moved = json.loads((self.other / "seen.json").read_text(encoding="utf-8"))
        self.assertNotIn("cli", moved["operator/pasted"])
        self.assertEqual(self.marks(), {})
        self.assertEqual([path.name for path in self.base.glob("kvb-cli-mark-*")], [])

    def test_bash_marks_a_pasted_row_command_in_its_directory_until_the_next_prompt(self):
        self.write({"operator/pasted": self.row(self.copy("seen.json"))})
        self.shell(["bash", "--norc", "-i"], self.lines())
        self.check(True)

    @unittest.skipUnless(shutil.which("zsh"), "no zsh")
    def test_zsh_marks_a_pasted_row_command_in_its_directory_until_the_next_prompt(self):
        self.write({"operator/pasted": self.row(self.copy("seen.json"))})
        self.shell(["zsh", "-f", "-i"], [line for line in self.lines() if not line.startswith(" ")])
        self.check(False)


if __name__ == "__main__":
    unittest.main()
