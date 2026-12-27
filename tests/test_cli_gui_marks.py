from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from hub_support import HUB, runner
from kvb_orchestrator.jobs import cli_fields, cli_marks
from test_climark import HOOK, HOST, OPERATOR, MarkCase, gone_pid

STARTED = "2026-11-30T10:00:00+00:00"
RASCI = OPERATOR.parents[2] / "kvb-org-rasci" / "scripts" / "rasci.py"


def gui(pid: int, host: str = HOST) -> dict:
    return {"state": "running", "pid": pid, "started": STARTED, "host": host, "source": "gui"}


def cli(pid: int, host: str = HOST) -> dict:
    return {"state": "running", "pid": pid, "started": STARTED, "host": host, "source": "cli"}


class TestMarkSources(MarkCase):
    def hub_mark(self, task: str, pid: int) -> subprocess.CompletedProcess:
        return self.climark("hub-mark", "--task", task, "--pid", str(pid))

    def rasci(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-I", str(RASCI), *args], capture_output=True, text=True, env=self.env, check=False)

    def test_hub_mark_writes_a_gui_mark_and_hub_drop_takes_only_its_own(self):
        self.write({"operator/a": self.row("true")})
        done = self.hub_mark("operator/a", os.getpid())
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)
        mark = self.marks()["operator/a"]
        self.assertEqual({key: mark[key] for key in ("state", "pid", "host", "source")}, {"state": "running", "pid": os.getpid(), "host": HOST, "source": "gui"})
        self.assertEqual(self.climark("hub-drop", "--task", "operator/a", "--pid", "4242").returncode, 0)
        self.assertIn("operator/a", self.marks())
        self.assertEqual(self.climark("hub-drop", "--task", "operator/a", "--pid", str(os.getpid())).returncode, 0)
        self.assertEqual(self.marks(), {})

    def test_hub_mark_refuses_a_row_a_live_cli_mark_holds_and_takes_one_whose_shell_is_gone(self):
        self.write({"operator/live": self.row("true", cli=cli(os.getpid())), "operator/dead": self.row("true", cli=cli(gone_pid())), "operator/far": self.row("true", cli=cli(gone_pid(), "elsewhere"))})
        for task in ("operator/live", "operator/far"):
            with self.subTest(task=task):
                held = self.hub_mark(task, 4242)
                self.assertEqual(held.returncode, 1)
                self.assertIn(f"{task} is running in CLI since", held.stdout)
                self.assertEqual(self.marks()[task]["source"], "cli")
        self.assertEqual(self.hub_mark("operator/dead", 4242).returncode, 0)
        self.assertEqual((self.marks()["operator/dead"]["source"], self.marks()["operator/dead"]["pid"]), ("gui", 4242))

    def test_hub_mark_leaves_a_closed_row_and_an_unknown_task_alone(self):
        self.write({"operator/done": self.row("true", status="done")})
        for task in ("operator/done", "operator/missing", "work/x"):
            with self.subTest(task=task):
                self.assertEqual(self.hub_mark(task, os.getpid()).returncode, 0)
        self.assertEqual(self.marks(), {})

    def test_a_row_stopped_after_its_release_never_starts_and_a_failed_one_may_run_again(self):
        self.write({"operator/withdrawn": self.row("true", status="stopped"), "operator/failed": self.row("true", status="stopped", failed={"why": "exit 1", "where": "-"})})
        held = self.hub_mark("operator/withdrawn", os.getpid())
        self.assertEqual((held.returncode, held.stdout), (1, "operator/withdrawn was stopped before it started\n"), held.stderr)
        self.assertEqual(self.hub_mark("operator/failed", os.getpid()).returncode, 0)
        self.assertEqual(self.marks(), {})

    def test_a_running_row_says_since_when_and_no_status_stops_it(self):
        self.write({"operator/a": self.row("true", cli=gui(os.getpid())), "operator/b": self.row("true")})
        for task, code in (("operator/a", 2), ("operator/b", 0)):
            with self.subTest(task=task):
                self.assertEqual(self.rasci("set", task, "--status", "stopped").returncode, code)
        self.assertEqual({task: entry["status"] for task, entry in self.register().items()}, {"operator/a": "queued", "operator/b": "stopped"})
        told = subprocess.run([sys.executable, "-I", str(OPERATOR), "show", "a"], capture_output=True, text=True, env=self.env, check=False)
        self.assertIn(f"status: queued, runs in the hub since {STARTED}\n", told.stdout, told.stderr)
        self.assertIn("runs in the hub since", self.rasci("show").stdout)

    def test_sweep_drops_a_dead_local_gui_mark_and_keeps_a_live_one_and_a_foreign_hosts(self):
        self.write({"operator/live": self.row("true", cli=gui(os.getpid())), "operator/gone": self.row("true", cli=gui(gone_pid())), "operator/far": self.row("true", cli=gui(gone_pid(), "elsewhere"))})
        done = self.climark("sweep")
        self.assertEqual((done.returncode, done.stdout), (0, "kept 1\n"), done.stderr)
        self.assertEqual(sorted(self.marks()), ["operator/far", "operator/live"])

    def test_hub_reset_drops_every_gui_mark_of_this_host_and_nothing_else(self):
        self.write({"operator/gui": self.row("true", cli=gui(os.getpid())), "operator/cli": self.row("true", cli=cli(os.getpid())), "operator/far": self.row("true", cli=gui(os.getpid(), "elsewhere"))})
        done = self.climark("hub-reset")
        self.assertEqual((done.returncode, done.stdout), (0, "dropped 1\n"), done.stderr)
        self.assertEqual(sorted(self.marks()), ["operator/cli", "operator/far"])

    def test_a_pasted_command_of_a_hub_running_row_is_warned_about_and_left_unmarked(self):
        command = "make deploy"
        self.write({"operator/deploy": self.row(command, cli=gui(os.getpid()))})
        done = self.climark("mark", "--directory", str(self.work), "--pid", "4242", command=command)
        self.assertEqual(done.returncode, 1)
        self.assertIn("climark: operator/deploy is running in the hub since", done.stdout)
        self.assertEqual(self.marks()["operator/deploy"]["source"], "gui")

    def test_a_pasted_command_of_a_row_whose_hub_job_is_gone_is_marked_silently(self):
        command = "make deploy"
        self.write({"operator/deploy": self.row(command, cli=gui(gone_pid()))})
        done = self.climark("mark", "--directory", str(self.work), "--pid", str(os.getpid()), command=command)
        self.assertEqual((done.returncode, done.stdout), (0, ""))
        self.assertEqual((self.marks()["operator/deploy"]["source"], self.marks()["operator/deploy"]["pid"]), ("cli", os.getpid()))

    def test_a_mark_without_source_reads_as_cli(self):
        legacy = {"state": "running", "pid": os.getpid(), "started": STARTED, "host": HOST}
        self.write({"operator/old": self.row("true", cli=legacy)})
        self.assertEqual(self.hub_mark("operator/old", 4242).returncode, 1)


class TestOperatorSkipsHubRows(MarkCase):
    def feed(self, answers: str, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(OPERATOR), *(argv or ("run",))], input=answers, capture_output=True, text=True, env={**self.env, "SHELL": "/bin/sh"}, cwd=self.base, check=False)

    def test_run_skips_a_hub_running_row_with_its_age_and_runs_the_next(self):
        self.write({"operator/hub": self.row(self.copy("hub.json"), cli=gui(os.getpid())), "operator/next": self.row(self.copy("next.json"))})
        done = self.feed("y\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertRegex(done.stdout, r"skipped operator/hub: running in the hub since \d+ min")
        self.assertFalse((self.work / "hub.json").exists())
        self.assertTrue((self.work / "next.json").exists())
        self.assertEqual(self.marks()["operator/hub"]["source"], "gui")

    def test_run_runs_the_same_row_once_its_hub_job_is_gone(self):
        self.write({"operator/hub": self.row(self.copy("hub.json"), cli=gui(gone_pid()))})
        done = self.feed("y\n")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("running in the hub", done.stdout)
        self.assertTrue((self.work / "hub.json").exists())

    def test_granted_runs_nothing_for_a_hub_running_row(self):
        command = self.copy("granted.json")
        self.write({"operator/hub": self.row(command, cli=gui(os.getpid()))})
        done = self.feed("y\n", "granted", "operator/hub", "--dir", str(self.work), "--check", "manual", "--", "/bin/sh", "-ic", command)
        self.assertEqual(done.returncode, 75, done.stderr)
        self.assertIn("operator/hub is running in the hub since", done.stderr)
        self.assertFalse((self.work / "granted.json").exists())

    def test_list_prints_no_block_for_a_hub_running_row_and_names_it_in_the_table(self):
        self.write({"operator/hub": self.row("make hub", cli=gui(os.getpid())), "operator/free": self.row("make free")})
        done = self.feed("", "list")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("running in the hub since", done.stdout)
        self.assertNotIn("\nmake hub\n", done.stdout)
        self.assertIn("\nmake free\n", done.stdout)
        listed = {row["task"]: row["hub"] for row in json.loads(self.feed("", "list", "--json").stdout)}
        self.assertEqual(listed["operator/free"], None)
        self.assertIsInstance(listed["operator/hub"], int)


class TestRunnerHubMark(MarkCase):
    def host(self) -> runner.Host:
        return runner.Host("/bin/sh", operator=OPERATOR, council=self.root, markers=self.base / runner.MARKERS, session=dict)

    def job(self, command: str) -> dict:
        return {"id": "a" * 16, "task": "operator/step", "command": command, "directory": str(self.work)}

    def test_the_runner_marks_its_row_gui_while_a_real_job_runs_and_drops_the_mark_after(self):
        job = self.job(self.copy("during.json"))
        self.write({"operator/step": self.row(job["command"])})
        reports: list[dict] = []
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            self.assertIsNone(runner.hub_mark(self.host(), job))
            runner.finish(job, None, self.host(), None, reports.append)
        seen = self.snapshot("during.json")["operator/step"]
        self.assertEqual((seen["source"], seen["state"], seen["host"], seen["pid"]), ("gui", "running", HOST, os.getpid()))
        self.assertEqual(reports[-1]["code"], 0)
        self.assertEqual(self.marks(), {})

    def test_the_runner_refuses_a_row_a_terminal_runs_and_leaves_its_mark(self):
        job = self.job("true")
        self.write({"operator/step": self.row("true", cli=cli(os.getpid()))})
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            why = runner.hub_mark(self.host(), job)
        self.assertTrue(why.startswith("refused: operator/step is running in CLI since"), why)
        self.assertEqual(self.marks()["operator/step"]["source"], "cli")

    def test_the_runner_refuses_a_row_stopped_between_its_release_and_its_start(self):
        job = self.job("true")
        self.write({"operator/step": self.row("true", status="stopped")})
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            self.assertEqual(runner.hub_mark(self.host(), job), "refused: operator/step was stopped before it started")

    def test_a_runner_restart_drops_the_gui_marks_its_dead_jobs_left(self):
        self.write({"operator/step": self.row("true", cli=gui(os.getpid())), "operator/far": self.row("true", cli=gui(os.getpid(), "elsewhere"))})
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            runner.hub_reset(self.host())
        self.assertEqual(sorted(self.marks()), ["operator/far"])

    def test_without_operator_or_council_the_runner_marks_nothing(self):
        self.write({"operator/step": self.row("true")})
        with mock.patch.object(runner.subprocess, "run") as spawned:
            self.assertIsNone(runner.hub_mark(self.host()._replace(operator=None), self.job("true")))
            runner.hub_unmark(self.host()._replace(council=None), self.job("true"))
            runner.hub_reset(self.host()._replace(operator=None))
            self.assertIsNone(runner.hub_mark(self.host(), {**self.job("true"), "task": "review/x"}))
            spawned.assert_not_called()


class TestHubReadsOnlyCliMarks(unittest.TestCase):
    def row(self, mark: dict) -> dict:
        return {"title": "true", "workdir": "/r", "description": "r", "check": "manual", "status": "queued", "roles": {"Operator": "R"}, "cli": mark}

    def test_a_gui_mark_is_the_hubs_own_job_and_a_cli_mark_stamps_the_row_with_its_age(self):
        marks = cli_marks({"operator/gui": self.row(gui(1)), "operator/cli": self.row(cli(1)), "operator/old": self.row({"state": "queued", "pid": 1, "started": STARTED, "host": HOST})})
        self.assertEqual(sorted(marks), ["operator/cli", "operator/old"])
        fields = cli_fields("operator/cli", marks, set())
        self.assertEqual((fields["blocked_by"], fields["cli_state"]), ("cli", "running"))
        self.assertIsInstance(fields["cli_since"], float)
        self.assertEqual(cli_fields("operator/cli", marks, {"operator/cli"}), {})
        self.assertEqual(cli_fields("operator/gui", marks, set()), {})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestCliStampModel(unittest.TestCase):
    def test_the_stamp_names_state_and_age_only_for_a_cli_mark(self):
        probe = (
            "const S = require(process.argv[1]);"
            "const card = (extra) => ({blocked_by: 'cli', cli_state: 'running', cli_since: 1000, ...extra});"
            "console.log(JSON.stringify([S.of(card({}), 1000 + 7 * 60 + 30), S.of(card({cli_state: 'queued', cli_since: null}), 5000),"
            " S.of(card({blocked_by: ''}), 5000), S.of(card({cli_state: 'done'}), 5000), S.of(null, 5000), S.minutes(2000, 1000)]));"
        )
        done = subprocess.run(["node", "-e", probe, str(HUB / "templates" / "clistamp.js")], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        running, queued, hub, ended, none, ahead = json.loads(done.stdout)
        self.assertEqual((running["word"], running["note"], running["state"]), ("RUNNING", "in CLI · 7 min", "running"))
        self.assertIn("refuses its release", running["label"])
        self.assertEqual((queued["word"], queued["note"]), ("QUEUED", "in CLI"))
        self.assertEqual((hub, ended, none, ahead), (None, None, None, 0))


@unittest.skipUnless(shutil.which("bash"), "no bash")
class TestShellHookWarns(MarkCase):
    def test_bash_warns_when_a_pasted_command_matches_a_hub_running_row(self):
        command = f"cp {self.root / 'rasci.json'} pasted.json"
        self.write({"operator/pasted": self.row(command, cli=gui(os.getpid()))})
        script = "\n".join([f"source {HOOK}", f"cd {self.work}", command, ""])
        env = {**self.env, "XDG_RUNTIME_DIR": str(self.base), "HISTFILE": str(self.base / "history")}
        done = subprocess.run(["bash", "--norc", "-i"], input=script, capture_output=True, text=True, env=env, cwd=self.base, timeout=60, check=False)
        self.assertIn("climark: operator/pasted is running in the hub since", done.stderr)
        self.assertTrue((self.work / "pasted.json").exists())
        self.assertEqual(self.marks()["operator/pasted"]["source"], "gui")


if __name__ == "__main__":
    unittest.main()
