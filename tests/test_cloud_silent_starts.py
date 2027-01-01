"""Starts nobody hears of: their sessions may run, so they keep their places and never start twice."""

from __future__ import annotations

import argparse
import contextlib
import errno
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
import unittest.mock

import test_cloud_waiting_faults as faults
from _cloud_waiting_case import WAITING, ran
from test_cloud_round import DOOR

sys.path.insert(0, str(WAITING.parent))
import cloud_door
import cloud_round
import cloud_waiting
import startlog
import startterminal
import waitingapproval


class TestSilence(faults.FaultCase):
    def test_a_start_whose_session_showed_no_address_keeps_its_place_and_starts_no_second_time(self):
        self.limit = 1
        self.approved(self.quiet("fix-a"), self.task("fix-b"))
        self.assertEqual(self.quick().returncode, 3)
        self.seen("fix-a")
        for minutes, state in ((20, "starting"), (6, "no sign of life"), (23 * 60, "no sign of life")):
            self.later(minutes)
            self.fill()
            self.assertEqual((self.starts(), self.states()), (["fix-a"], {"fix-a": state, "fix-b": "waiting"}))
        self.assertIn("nobody saw the address of a session, and there may be one: no session address within 1 s", self.rows()["fix-a"]["reason"])
        self.later(60)
        self.fill()
        self.assertEqual(self.starts(), ["fix-a", "fix-b"])

    def test_a_claude_that_ends_well_without_a_known_address_may_have_a_session_and_starts_no_second_time(self):
        self.limit = 1
        self.approved({**self.task("fix-a"), **self.said("fix-a", "LEAVES")})
        self.assertEqual(self.fill().returncode, 3)
        for _ in range(3):
            self.later(12)
            self.fill()
        self.assertEqual((self.starts(), self.rows()["fix-a"]["holds"]), (["fix-a"], True))
        self.assertIn("showed no session address this program knows", self.rows()["fix-a"]["reason"])

    def test_a_start_that_was_stopped_half_way_keeps_its_place_and_starts_no_second_time(self):
        self.limit = 1
        self.approved(self.quiet("fix-a"))
        self.sample()
        self.stopped(self.filling(), signal.SIGTERM)
        for minutes, state in ((1, "starting"), (30, "no sign of life")):
            self.later(minutes)
            self.fill()
            self.assertEqual((self.starts(), self.states()["fix-a"]), (["fix-a"], state))

    def test_a_round_keeps_the_place_of_a_start_that_showed_no_address_until_somebody_looked_for_it(self):
        self.keep("cloud-step.json", {"step": "one"})
        self.sample()
        lane = self.lane("fix-a", "SILENT")
        done = self.start_as("account-1", 1, lane)
        self.assertEqual((done.returncode, "keeps its place" in done.stderr), (1, True), done.stderr)
        self.later(26)
        self.fill()
        self.assertEqual((self.states(), self.rows()["fix-a"]["holds"]), ({"fix-a": "no sign of life"}, True))
        self.assertIn("there may be one: no session address within 1 s", self.ask("show").stdout)
        self.assertIn("a start of fix-a has no end yet", self.start_as("account-1", 1, lane).stderr)
        self.assertIn("1 open already", self.start_as("account-1", 1, self.lane("fix-b", "Do it.")).stderr)
        self.assertEqual(self.starts(), ["fix-a"])
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        self.assertEqual((self.start_as("account-1", 20, self.lane("fix-b", "Do it.")).returncode, self.starts()), (0, ["fix-a", "fix-b"]))

    def test_a_round_ended_in_any_way_keeps_the_place_of_its_start_and_starts_it_no_second_time(self):
        self.keep("cloud-step.json", {"step": "one"})
        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP, signal.SIGKILL):
            with self.subTest(signal=number.name):
                topic = f"fix-{number.name.lower()}"
                lane, before = self.lane(topic, "SILENT"), len(self.starts())
                self.sample()
                self.stopped(self.command([lane], "account-1", 30), number)
                self.later(4)
                self.seen(topic)
                self.sample()
                self.assertIn("1 open already", self.start(self.lane("fix-b", "Do it.")).stderr)
                self.assertIn(f"a start of {topic} has no end yet", self.start(lane).stderr)
                self.later(26)
                self.fill()
                self.assertEqual((self.states()[topic], self.ledger()["working"], len(self.starts())), ("no sign of life", [topic], before + 1))
                self.assertEqual(self.ask("withdraw", topic).returncode, 0)
                self.agents.clear()

    def test_the_row_of_a_round_starts_a_silent_lane_no_second_time_after_its_day_either(self):
        self.sample()
        lane = self.lane("fix-a", "SILENT")
        self.start_as("account-1", 1, lane)
        self.seen("fix-a")
        for _ in range(2):
            self.later(24 * 60 + 1)
            self.fill()
            self.assertIn("a start of fix-a has no end yet", self.start_as("account-1", 1, lane).stderr)
            self.assertEqual((self.starts(), self.ledger()["working"], self.rows()["fix-a"]["holds"]), (["fix-a"], [], False))

    def test_a_round_whose_session_nobody_hears_of_gives_its_place_back_after_a_day_or_to_the_operator(self):
        self.keep("cloud-step.json", {"step": "one"})
        self.sample()
        self.start(self.lane("fix-a", "Do it."))
        self.silent("fix-a")
        self.later(26)
        self.fill()
        self.assertEqual((self.states(), self.rows()["fix-a"]["url"]), ({"fix-a": "no sign of life"}, "https://claude.ai/code/session_start0000"))
        self.assertIn("1 open already", self.start(self.lane("fix-b", "Do it.")).stderr)
        self.later(24 * 60)
        self.fill()
        self.assertEqual(self.start(self.lane("fix-b", "Do it.")).returncode, 0)
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        self.fill()
        self.assertEqual(self.states(), {"fix-b": "starting"})

    def test_a_clock_that_jumps_a_day_forward_frees_no_place_of_a_start_whose_session_may_run(self):
        self.limit = 1
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.fill()
        self.silent("fix-a")
        self.jumps(24 * 60 + 1)
        self.fill()
        self.assertEqual((self.starts(), self.states()["fix-a"], self.rows()["fix-a"]["holds"]), (["fix-a"], "no sign of life", True))
        self.later(24 * 60 + 1)
        self.fill()
        self.assertEqual((self.starts(), self.rows()["fix-a"]["holds"]), (["fix-a", "fix-b"], False))

    def test_a_clock_that_jumps_before_the_next_look_frees_no_place_of_a_lane(self):
        for words in ("SILENT", "Do it."):
            with self.subTest(words=words):
                case = faults.FaultCase()
                case.setUp()
                self.addCleanup(case.doCleanups)
                case.keep("cloud-step.json", {"step": "one"})
                case.sample()
                case.start_as("account-1", 1 if words == "SILENT" else 20, case.lane("fix-a", words))
                case.jumps(24 * 60 + 1)
                case.sample()
                self.assertIn("1 open already", case.start(case.lane("fix-b", "Do it.")).stderr)
                self.assertEqual(case.starts(), ["fix-a"])

    def test_a_start_from_a_time_ahead_falls_silent_once_the_clock_is_right_again(self):
        self.approved(self.task("fix-a"))
        self.fill()
        self.jumps(-30 * 24 * 60)
        self.agents.clear()
        self.fill()
        self.later(26)
        self.fill()
        self.assertEqual(self.states(), {"fix-a": "no sign of life"})

    def test_a_place_comes_back_after_its_day_although_no_look_learns_what_became_of_the_start(self):
        self.keep("cloud-step.json", {"step": "one"})
        self.sample()
        self.start_as("account-1", 1, self.lane("fix-a", "SILENT"))
        for _ in range(2):
            self.jumps(8 * 60)
            self.restarts(-1000 * 60)
            self.unheard()
            self.later(16 * 60)
            self.unheard()
        self.sample()
        self.assertEqual((self.start(self.lane("fix-b", "Do it.")).returncode, self.starts()), (0, ["fix-a", "fix-b"]))

    def unheard(self) -> None:
        self.sample()
        self.keep("cloud-store.json", {})
        ran(self.filling())
        self.assertIn("nobody could read the packages", self.ledger()["reason"])

    def test_a_silent_start_gives_its_place_back_on_a_host_that_is_switched_off_every_day(self):
        self.limit = 1
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.fill()
        self.silent("fix-a")
        for day, started in enumerate((["fix-a"], ["fix-a", "fix-b"])):
            with self.subTest(day=day):
                self.jumps(8 * 60)
                self.restarts(-1000 * 60)
                self.fill()
                self.assertEqual(self.starts(), ["fix-a"])
                self.later(16 * 60)
                self.fill()
                self.assertEqual(self.starts(), started)

    def test_a_ledger_of_an_earlier_version_begins_the_day_of_a_silent_start_anew(self):
        self.limit = 1
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.fill()
        self.silent("fix-a")
        ledger = self.ledger()
        for field in ("clock", "aged"):
            ledger["starts"]["fix-a"].pop(field)
        (self.home / DOOR / "cloud-queue.json").write_text(json.dumps(ledger), encoding="utf-8")
        self.jumps(24 * 60 + 1)
        self.fill()
        self.assertEqual((self.starts(), self.rows()["fix-a"]["holds"]), (["fix-a"], True))
        self.later(24 * 60 + 1)
        self.fill()
        self.assertEqual(self.starts(), ["fix-a", "fix-b"])

    def test_a_task_taken_off_the_list_before_it_fell_silent_can_be_withdrawn_later(self):
        self.approved(self.task("fix-a"))
        self.fill()
        self.silent("fix-a")
        self.later(10)
        self.assertEqual(self.ask("withdraw", "fix-a", CLAUDECODE="1").returncode, 0)
        self.later(24 * 60)
        self.fill()
        self.assertEqual((self.states(), self.rows()["fix-a"]["holds"]), ({"fix-a": "no sign of life"}, False))
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        self.fill()
        self.assertEqual(self.states(), {})

    def test_a_round_whose_log_takes_nothing_more_starts_its_lane_once(self):
        self.sample()
        command = self.command([self.lane("fix-a", "Do it.")], "account-1", 20)
        with unittest.mock.patch.dict(os.environ, command["env"], clear=True), unittest.mock.patch.multiple(cloud_round, CONFIG=self.config, CACHE=self.home / ".cache"), unittest.mock.patch.object(startlog, "kept"):
            codes = [cloud_round.main(command["args"][2:]) for _ in range(2)]
        self.assertEqual((codes, self.starts()), ([0, 1], ["fix-a"]))
        self.assertIn("session_start0000", self.ledger()["starts"]["fix-a"]["url"])

    def test_a_claude_somebody_ended_may_have_made_its_session_also_when_it_turns_the_signal_into_an_exit_code(self):
        said = self.home / "wrapper.pid"
        catching = self.home / "bin" / "catching"
        catching.write_text(f'#!/bin/sh\necho $$ >{said}\ntrap "exit 143" TERM\n{self.claude} "$@" &\nwait $!\n', encoding="utf-8")  # nocheck: clean.embedded-code -- a wrapper around the stand-in, which only this test knows
        catching.chmod(0o755)
        for topic, claude, number in (("fix-a", self.claude, signal.SIGKILL), ("fix-b", catching, signal.SIGTERM)):
            with self.subTest(claude=claude):
                self.claude = claude
                self.approved(self.quiet(topic))
                self.sample()
                command, before = self.filling(), self.starts()
                with subprocess.Popen(command["args"], env=command["env"], cwd=command["cwd"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as program:
                    self.next_start(len(before))
                    inner = self.recorded("claude")[-1]["pid"]
                    os.kill(int(said.read_text(encoding="utf-8")) if claude is catching else inner, number)
                    if claude is catching:
                        with contextlib.suppress(ProcessLookupError):
                            os.kill(inner, signal.SIGKILL)
                    self.assertEqual(program.wait(20), 3)
                self.later(11)
                self.fill()
                self.assertEqual((self.starts(), topic in self.ledger()["working"]), ([*before, topic], True))
                self.assertIn("something ended claude", self.rows()[topic]["reason"])

    def test_no_start_is_withdrawn_while_its_run_goes_on_and_a_folder_that_is_gone_keeps_none(self):
        self.sample()
        for topic in ("fix-a", "fix-b"):
            self.start_as("account-1", 1, self.lane(topic, "SILENT"))
        self.later(26)
        with cloud_round.alone(self.folder, fcntl.LOCK_EX):
            refused = self.ask("withdraw", "fix-a")
        self.assertEqual((refused.returncode, "still going" in refused.stderr, "fix-a" in self.ledger()["starts"]), (2, True, True))
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        shutil.rmtree(self.folder)
        self.assertEqual(self.ask("withdraw", "fix-b").returncode, 0)
        self.assertEqual(self.ledger()["starts"], {})

    def test_a_withdrawal_that_cannot_write_the_list_changes_nothing(self):
        self.approved(self.task("fix-a"))
        self.fill()
        self.silent("fix-a")
        self.later(26)
        self.sample()
        write = cloud_door.write

        def full(file, data):
            if file.name == waitingapproval.LIST:
                raise OSError(errno.ENOSPC, "No space left on device")
            write(file, data)

        with unittest.mock.patch.dict(os.environ, self.program(said="")["env"], clear=True), unittest.mock.patch.object(cloud_door, "write", full):
            self.assertEqual(cloud_waiting.main(["withdraw", "fix-a"]), 2)
        self.fill()
        self.assertEqual((self.starts(), self.ledger()["working"]), (["fix-a"], ["fix-a"]))

    def test_a_start_that_waited_for_the_door_counts_from_when_it_got_it(self):
        home, alone, inside = self.home / DOOR, cloud_door.alone, []

        @contextlib.contextmanager
        def waited(folder):
            with alone(folder):
                time.sleep(0.05)
                inside.append(time.time())
                yield

        self.approved(self.task("fix-a"))
        self.keep("cloud-step.json", {"step": "all"})
        with unittest.mock.patch.dict(os.environ, self.program(said="")["env"], clear=True), unittest.mock.patch.object(cloud_door, "alone", waited):
            cloud_door.enter(home, "fix-b", self.folder)
            cloud_waiting.take(home, {"limits": {}, "lanes": {}}, True)
        for topic, since in zip(("fix-b", "fix-a"), inside, strict=True):
            self.assertGreaterEqual(self.ledger()["starts"][topic]["at"], since)

    def test_a_task_a_round_starts_without_an_address_is_not_started_by_the_list_too(self):
        self.approved(self.task("fix-a"))
        self.sample()
        self.start_as("account-1", 1, self.said("fix-a", "SILENT"))
        self.approved(self.task("fix-b"))
        self.fill()
        self.assertEqual((self.starts(), self.states()["fix-a"]), (["fix-a", "fix-b"], "starting"))

    def test_the_list_starts_nothing_a_round_starts_just_now_in_this_folder_or_in_another(self):
        self.keep("cloud-step.json", {"step": "all"})
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.sample()
        slow = self.home / "bin" / "slow"
        slow.write_text(f'#!/bin/sh\nsleep 3\nexec {self.claude} "$@"\n', encoding="utf-8")  # nocheck: clean.embedded-code -- a wrapper around the stand-in, which only this test knows
        slow.chmod(0o755)
        command = self.command([self.said("fix-a", "Do it.")], "account-1", 20)
        command["args"][command["args"].index("--claude") + 1] = str(slow)
        with subprocess.Popen(**command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as program:
            self.wait_for((self.home / DOOR / "cloud-starts.json").exists)
            self.assertEqual(self.fill().returncode, 3)
            self.assertEqual((self.states()["fix-a"], self.ledger()["working"]), ("starting", ["fix-a"]))
            self.assertEqual(program.wait(20), 0)
        first, self.folder = self.folder, self.council / "rows" / "cloud-second"
        self.folder.mkdir()
        self.start(self.lane("fix-b", "Do it."))
        self.folder = first
        self.fill()
        self.assertEqual((sorted(self.starts()), self.ledger()["working"]), (["fix-a", "fix-b"], ["fix-a", "fix-b"]))

    def test_no_task_goes_into_a_session_a_task_off_the_list_still_works_in(self):
        self.approved(self.task("fix-a"))
        self.fill()
        self.works("fix-a")
        self.fill()
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        url = self.ledger()["starts"]["fix-a"]["url"]
        with unittest.mock.patch.object(cloud_waiting, "sessions", lambda _home: [{"session": url, "repository": "o/r"}]), unittest.mock.patch.dict(os.environ, self.program(said="")["env"]):
            cloud_waiting.joined(self.home / DOOR, waitingapproval.planned(self.planned(self.task("fix-b", session=url))), str(self.claude), time.time())
        self.fill()
        self.assertEqual((self.states()["fix-b"], self.rows()["fix-b"]["reason"]), ("waiting", "its session still works on another task"))

    def test_a_ledger_nobody_can_read_starts_nothing_and_says_so(self):
        self.keep("cloud-step.json", {"step": "all"})
        self.approved(self.task("fix-b"))
        whole = {"approved": 1.0, "folder": "", "at": 1.0, "url": "", "silent": False, "failed": 0, "again": 0, "reason": ""}
        for held in ("{", "{}", {"starts": {}}, {"starts": {}, "working": None}, {"starts": {}, "working": 5}, {"starts": {"fix-c": {}}, "working": []}, {"starts": {"fix-c": {**whole, "at": "soon"}}, "working": []}):
            with self.subTest(held=held):
                (self.home / DOOR / "cloud-queue.json").write_text(held if isinstance(held, str) else json.dumps(held), encoding="utf-8")
                self.sample()
                done = self.start(self.lane("fix-a", "Do it."))
                self.assertEqual((done.returncode, "nobody knows which starts hold a place" in done.stderr), (1, True), done.stderr)
                said = self.fill()
                self.assertEqual((said.returncode, "nobody knows which starts hold a place" in said.stderr, self.starts()), (2, True, []), said.stderr)

    def test_a_board_nobody_can_read_starts_nothing_and_still_gives_back_the_places_of_what_ended(self):
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.limit = 1
        self.fill()
        self.hands_in("fix-a")
        self.lanes = None
        self.fill()
        self.assertEqual((self.starts(), self.ledger()["working"], "the board of the hub" in self.ledger()["reason"]), (["fix-a"], [], True))

    def test_a_register_nobody_can_read_starts_nothing_and_loses_no_pin(self):
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.pins({"cloud/fix-b": 1})
        register = self.council / "rasci.json"
        whole = register.read_text(encoding="utf-8")
        for text in (None, whole[:-1]):
            with self.subTest(text=text):
                register.unlink(missing_ok=True)
                if text is not None:
                    register.write_text(text, encoding="utf-8")
                self.fill()
                self.assertEqual((self.starts(), "the register of the tasks" in self.ledger()["reason"]), ([], True))
        register.write_text(whole, encoding="utf-8")
        self.limit = 1
        self.fill()
        self.assertEqual(self.starts(), ["fix-b"])

    def test_a_register_without_tasks_names_none_that_still_counts(self):
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.pins({"cloud/fix-b": 1})
        self.register({})
        self.limit = 1
        self.fill()
        self.assertEqual(self.starts(), ["fix-a"])

    def test_a_silent_start_takes_one_place_back_once(self):
        self.limit = 10
        self.approved(self.task("fix-a"))
        self.fill()
        self.silent("fix-a")
        for _ in range(3):
            self.later(8)
            self.fill()
        self.assertEqual(self.ledger()["places"], 10)
        for _ in range(2):
            self.later(3)
            self.fill()
            self.assertEqual((self.ledger()["places"], self.starts()), (9, ["fix-a"]))

    def test_a_package_the_store_hides_from_before_a_start_hides_no_silence(self):
        self.approved(self.task("fix-a"))
        self.fill()
        self.silent("fix-a")
        self.later(26)
        self.hidden(3600)
        self.assertEqual((self.starts(), self.states()["fix-a"]), (["fix-a"], "no sign of life"))


class TestCleanUp(faults.FaultCase):
    def test_a_configuration_locked_after_a_good_start_costs_neither_the_session_nor_its_place(self):
        self.approved(self.task("fix-a"))
        self.sample()
        lock, start, home = self.home / ".claude.json.lock", cloud_round.start, self.home / DOOR

        def locked(*asked):
            url = start(*asked)
            lock.mkdir()
            return url

        cache = self.home / ".cache"
        with unittest.mock.patch.dict(os.environ, self.program(said="")["env"]), unittest.mock.patch.multiple(cloud_round, CONFIG=self.config, CACHE=cache, LOCK_SECONDS=0.2):
            with unittest.mock.patch.object(cloud_round, "start", locked):
                self.assertEqual(cloud_waiting.filled(home, {"limits": {}, "lanes": {}}, argparse.Namespace(claude_seconds=20, within=1)), 0)
            self.assertEqual((self.ledger()["working"], self.ledger()["starts"]["fix-a"]["reason"]), (["fix-a"], ""))
            self.assertIn("session_start0000", self.ledger()["starts"]["fix-a"]["url"])
            lock.rmdir()
            self.assertIn(str(cache), self.config.read_text(encoding="utf-8"))
            with cloud_round.clones():
                pass
        self.assert_clean()

    def test_a_clone_nobody_can_delete_costs_no_session(self):
        rmdir = os.rmdir

        def left(path, **below):
            if os.path.basename(path).startswith(cloud_round.CLONES):
                raise OSError(errno.ENOTEMPTY, "Directory not empty")
            rmdir(path, **below)

        with unittest.mock.patch.multiple(cloud_round, CONFIG=self.config, CACHE=self.home / ".cache"), unittest.mock.patch.object(os, "rmdir", left), cloud_round.clones() as root:
            url = "started"
        self.assertEqual((url, root.is_dir()), ("started", True))

    def test_a_start_that_breaks_off_while_claude_runs_is_no_failed_one(self):
        lane = {**self.lane("fix-a", "Do it."), "text": "Branch feature/fix-a from main."}
        log = self.folder / "logs" / "fix-a.log"
        startlog.begun(log, "account-1", lane)
        self.assertEqual(log.stat().st_mode & 0o777, 0o600)
        broken = unittest.mock.Mock(side_effect=OSError(errno.ENOMEM, "Cannot allocate memory"))
        for name, kind in (("shown", cloud_round.Unclear), ("spawned", cloud_round.Failed)):
            with self.subTest(name=name), unittest.mock.patch.dict(os.environ, self.program(said="")["env"]), unittest.mock.patch.object(cloud_round, "CONFIG", self.config), unittest.mock.patch.object(startterminal, name, broken):
                with self.assertRaisesRegex(cloud_round.Failed, "Cannot allocate memory") as raised:
                    cloud_round.start(lane, self.council, log, argparse.Namespace(claude=str(self.claude), seconds=20))
                self.assertIs(type(raised.exception), kind)

    def test_a_configuration_of_another_form_takes_no_place(self):
        self.keep("cloud-step.json", {"step": "all"})
        self.approved(self.task("fix-a"))
        for text in ('{"projects": null}', "[]", "null"):
            with self.subTest(text=text):
                self.config.write_text(text, encoding="utf-8")
                self.assertEqual(self.fill().returncode, 3)
                self.assertIn("has no list of projects", self.rows()["fix-a"]["reason"])
                done = self.start(self.lane("fix-b", "Do it."))
                self.assertIn("lane feature/fix-b: not started", done.stderr)
                self.assertEqual((self.starts(), self.ledger()["working"], "fix-b" in self.ledger()["starts"]), ([], [], False))
                self.later(400)


if __name__ == "__main__":
    unittest.main()
