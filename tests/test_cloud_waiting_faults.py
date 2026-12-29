from __future__ import annotations

import argparse
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
import unittest
import unittest.mock

from _cloud_waiting_case import OLD, WAITING, WEEK, CloudWaitingCase, ran
from cloud_support import listed
from test_cloud_round import DOOR

sys.path.insert(0, str(WAITING.parent))
import cloud_round
import cloud_waiting
import cloudlanes
import cloudpulls
import cloudstat
import startlog
import waitingfacts


class FaultCase(CloudWaitingCase):
    def quick(self) -> subprocess.CompletedProcess:
        """Fills with a second for the address of each session."""
        self.sample()
        command = self.filling()
        command["args"][command["args"].index("--claude-seconds") + 1] = "1"
        return ran(command)

    def quiet(self, topic: str) -> dict[str, str]:
        """Returns:
            A task whose start never shows the address of its session.
        """
        return {**self.task(topic), **self.said(topic, "SILENT")}

    def hidden(self, ago: float) -> None:
        """Fills while the store does not give out a package of fix-a from so many seconds ago."""
        self.sample()
        store = json.loads((self.home / DOOR / "cloud-store.json").read_text(encoding="utf-8"))
        self.keep("cloud-store.json", {**store, "unread": {"fix-a": time.time() - ago}})
        ran(self.filling())

    def next_start(self, before: int) -> None:
        """Waits until there are more starts than before."""
        self.wait_for(lambda: len(self.starts()) > before)

    def stopped(self, command: dict, number: signal.Signals) -> None:
        """Runs command until its next start and ends it there with the signal number."""
        before = len(self.starts())
        with subprocess.Popen(command["args"], env=command["env"], cwd=command["cwd"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as program:
            self.next_start(before)
            program.send_signal(number)
            self.assertNotIn(program.wait(20), (0, 1))

    def seen(self, topic: str) -> None:
        """The timer lists the agent of topic by its log alone, as cloudstat.py judges it."""
        state = cloudstat.state_bare(cloudlanes.lane_of(self.folder / f"{topic}.txt"), {**cloudpulls.UNSEEN}, None)
        self.agents[topic] = listed(topic, start=time.time(), pushed=None, told=None, spoke=None, url="", state=state)

    def states(self) -> dict[str, str]:
        return {topic: row["state"] for topic, row in self.rows().items()}

    def finished_session(self, topic: str) -> None:
        """A round before had a lane topic whose agent handed over a day ago."""
        folder, day = self.council / "rows" / "cloud-before", time.time() - 86400
        (folder / "logs").mkdir(parents=True)
        (folder / f"{topic}.txt").write_text(f"Branch feature/{topic} from main.\nrepository: o/r\n", encoding="utf-8")
        (folder / "logs" / f"{topic}.log").write_text(f"{OLD}\n", encoding="utf-8")
        self.agents[topic] = listed(topic, start=day, pushed=None, told=day, spoke=day, state="handed over", status={"state": "handed-over"}, url=OLD)


class TestOneCount(FaultCase):
    def test_a_silent_start_that_lives_after_all_by_a_package_keeps_its_place(self):
        self.limit = 1
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.fill()
        self.silent("fix-a")
        self.later(26)
        self.accounts["account-1"] = 95.0
        self.fill()
        self.keep("cloud-use.json", {})
        self.accounts["account-1"] = 10.0
        self.seen("fix-a")
        self.hands_in("fix-a")
        self.packages["fix-a"]["finished"] = False
        self.fill()
        self.assertEqual((self.starts(), self.states()), (["fix-a"], {"fix-a": "working", "fix-b": "waiting"}))

    def test_a_finished_session_that_goes_on_under_its_own_topic_takes_a_place(self):
        self.limit = 1
        self.finished_session("walle-login")
        self.approved(self.task("walle-login", session=OLD, why="It built the login."), self.task("fix-b"))
        for _ in range(2):
            self.fill()
            self.assertEqual((self.starts(), self.states()["walle-login"]), ([], "starting"))
            self.later(6)
        self.agents["walle-login"]["pushed"] = time.time()
        self.fill()
        self.assertEqual((self.starts(), self.states()["walle-login"]), ([], "working"))

    def test_a_program_that_waits_for_the_door_sees_the_place_another_one_took_meanwhile(self):
        self.limit = 1
        self.approved(self.task("fix-a"))
        self.sample()
        with (self.home / DOOR / "cloud-door.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            command = self.filling()
            with subprocess.Popen(command["args"], env=command["env"], cwd=command["cwd"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True) as program:
                program.stdin.write(command["input"])
                program.stdin.close()
                until = time.monotonic() + 2
                while time.monotonic() < until and not self.starts():
                    time.sleep(0.05)
                self.keep("cloud-starts.json", {"walle-other": time.time()})
                fcntl.flock(lock, fcntl.LOCK_UN)
                self.assertEqual(program.wait(30), 0)
        self.assertEqual(self.starts(), [])
        self.assertIn("1 open already", self.ledger()["reason"])

    def test_an_agent_that_failed_or_is_done_gives_its_place_back(self):
        ends = (
            ("failed", 1, None, "over"), ("wrong user", 1, None, "over"), ("done", None, None, "handed in"), ("handed over", 1, None, "handed in"),
            ("needs you", 1, "failed", "over"), ("needs an answer", 1, "wrong-user", "over"), ("needs you", 1, "handed-over", "handed in"),
        )
        for state, told, status, shown in ends:
            with self.subTest(state=state, status=status):
                case = FaultCase()
                case.setUp()
                self.addCleanup(case.doCleanups)
                case.limit = 1
                case.approved(case.task("fix-a"), case.task("fix-b"))
                case.fill()
                case.works("fix-a")
                case.agents["fix-a"] |= {"state": state, "told": told and time.time(), "status": status and {"state": status}}
                case.later(6)
                case.fill()
                self.assertEqual((case.starts(), case.states()["fix-a"]), (["fix-a", "fix-b"], shown))

    def test_a_start_is_not_silent_while_a_package_of_its_agent_lies_unread_in_the_store(self):
        self.limit = 1
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.fill()
        self.silent("fix-a")
        self.later(60)
        self.hidden(0)
        self.assertEqual((self.starts(), self.states()["fix-a"]), (["fix-a"], "starting"))
        self.assertIn("the store does not give out its package", self.rows()["fix-a"]["reason"])
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        self.hidden(0)
        self.assertEqual(self.starts(), ["fix-a"])
        self.seen("fix-a")
        self.hidden(0)
        self.assertEqual(self.starts(), ["fix-a", "fix-b"])


class TestOneTaskAlone(FaultCase):
    def test_a_start_that_always_fails_neither_starves_the_others_nor_takes_their_places(self):
        self.limit = 10
        self.pins({"fix-bad": 1})
        self.approved({**self.task("fix-bad"), **self.said("fix-bad", "ENDS the branch is gone")}, *(self.task(f"fix-{name}") for name in "abc"))
        for _ in range(8):
            for number in range(8):
                self.works(f"walle-{number}")
            for topic in self.starts():
                if topic != "fix-bad":
                    self.works(topic)
                    self.hands_in(topic)
            self.fill()
            self.later(5)
        self.assertEqual({topic for topic in self.starts() if topic != "fix-bad"}, {"fix-a", "fix-b", "fix-c"})
        self.assertLessEqual(self.starts().count("fix-bad"), 3)
        self.assertGreaterEqual(self.ledger()["places"], 10)
        self.assertIn("the branch is gone", self.rows()["fix-bad"]["reason"])

    def test_a_pipe_a_link_or_an_endless_file_in_place_of_a_text_stops_its_own_task_alone(self):
        for number, plant in enumerate((os.mkfifo, lambda brief: brief.symlink_to("/dev/zero"), lambda brief: brief.symlink_to(self.folder / "fix-z.txt"))):
            with self.subTest(number=number):
                bad, good = f"fix-bad-{number}", f"fix-good-{number}"
                self.approved(self.task(bad), self.task(good))
                brief = self.folder / f"{bad}.txt"
                brief.unlink()
                plant(brief)
                self.fill()
                self.assertEqual((self.starts()[number:], self.states()[bad]), ([good], "changed"))

    def test_a_log_swapped_for_a_link_during_a_start_gets_nothing_written_through_it(self):
        lane = {**self.said("fix-a", "Do it."), "text": "Branch feature/fix-a from main."}
        victim, log = self.home / "victim", self.folder / "logs" / "fix-a.log"
        victim.write_text("mine", encoding="utf-8")
        startlog.begun(log, "account-1", lane)
        cloned = cloud_round.cloned

        def swapped(root, held):
            clone = cloned(root, held)
            log.unlink()
            log.symlink_to(victim)
            return clone

        with unittest.mock.patch.dict(os.environ, self.program(said="")["env"]), unittest.mock.patch.multiple(cloud_round, cloned=swapped, CONFIG=self.config):
            self.assertIn("session_start", cloud_round.start(lane, self.council, log, argparse.Namespace(claude=str(self.claude), seconds=20)))
        self.assertEqual(victim.read_text(encoding="utf-8"), "mine")

    def test_a_folder_planted_beside_the_log_of_a_withdrawn_start_holds_that_task_alone(self):
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.fill()
        self.later(26)
        begun = int(self.ledger()["starts"]["fix-a"]["at"])
        for near in (begun - 1, begun, begun + 1):
            (self.folder / "logs" / f"fix-a.withdrawn-{near}.log" / "x").mkdir(parents=True)
        for topic in ("fix-a", "fix-b"):
            self.assertEqual(self.ask("withdraw", topic).returncode, 0)
        self.assertIn("fix-a had a session before", self.approve(self.task("fix-a"), self.task("fix-b")).stderr)
        self.approved(self.task("fix-b"))
        self.fill()
        self.assertEqual(self.starts(), ["fix-a", "fix-b", "fix-b"])

    def test_a_pipe_or_a_link_in_place_of_a_log_stops_one_lane_of_a_round_alone(self):
        self.keep("cloud-step.json", {"step": "all"})
        self.sample()
        logs = self.folder / "logs"
        logs.mkdir()
        os.mkfifo(logs / "fix-a.log")
        (logs / "fix-b.log").symlink_to(self.home / "gone")
        done = self.start(*(self.lane(topic, "Do it.") for topic in ("fix-a", "fix-b", "fix-c")))
        self.assertEqual((done.returncode, self.starts()), (1, ["fix-c"]))
        for topic in ("fix-a", "fix-b"):
            self.assertIn(f"lane feature/{topic}: not started: ", done.stderr)

    def test_a_folder_of_logs_that_is_a_link_or_that_nobody_can_read_holds_the_tasks_of_its_round_alone(self):
        self.approved(self.task("fix-a"))
        logs, first = self.folder / "logs", self.folder
        logs.mkdir()
        self.addCleanup(logs.chmod, 0o700)
        logs.chmod(0)
        self.folder = self.council / "rows" / "cloud-second"
        self.folder.mkdir()
        self.approved(self.task("fix-b"))
        self.assertEqual(self.fill().returncode, 0)
        self.assertEqual((self.starts(), self.states()["fix-a"]), (["fix-b"], "changed"))
        logs.chmod(0o700)
        logs.rename(first / "away")
        logs.symlink_to(first / "away")
        self.assertEqual(self.fill().returncode, 0)
        self.assertEqual((self.starts(), self.states()["fix-a"]), (["fix-b"], "changed"))
        logs.unlink()
        (first / "away").rename(logs)

    def test_a_log_nobody_can_move_keeps_no_withdrawal_from_freeing_the_place(self):
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.limit = 1
        self.fill()
        self.later(26)
        logs = self.folder / "logs"
        self.addCleanup(logs.chmod, 0o700)
        logs.chmod(0)
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        logs.chmod(0o700)
        self.fill()
        self.assertEqual(self.starts(), ["fix-a", "fix-b"])

    def test_a_round_that_can_tell_nobody_of_a_session_keeps_its_place(self):
        self.keep("cloud-step.json", {"step": "one"})
        self.sample()
        plan = self.home / "round.json"
        plan.write_text(json.dumps({"folder": str(self.folder), "account": "account-1", "lanes": [self.lane(topic, "Do it.") for topic in ("fix-a", "fix-b")]}), encoding="utf-8")
        command = self.program(said="")
        with open("/dev/full", "w", encoding="utf-8") as full:
            subprocess.run([sys.executable, str(WAITING.with_name("cloud_round.py")), str(plan), "--claude", str(self.claude)], env=command["env"], cwd=self.home, stdout=full, stderr=subprocess.DEVNULL, timeout=60, check=False)
        kept = json.loads((self.home / DOOR / "cloud-starts.json").read_text(encoding="utf-8"))
        self.assertEqual((self.starts(), list(kept)), (["fix-a"], ["fix-a"]))

    def test_a_session_counts_also_when_its_log_can_take_no_more(self):
        lane = {**self.lane("fix-a", "Do it."), "text": "Branch feature/fix-a from main."}
        log = self.folder / "logs" / "fix-a.log"
        startlog.begun(log, "account-1", lane)
        with (
            open("/dev/full", "wb", buffering=0) as full, unittest.mock.patch.dict(os.environ, self.program(said="")["env"]), unittest.mock.patch.object(cloud_round, "CONFIG", self.config),
            unittest.mock.patch.object(startlog, "opened", lambda _log: full),
        ):
            self.assertIn("session_start", cloud_round.start(lane, self.council, log, argparse.Namespace(claude=str(self.claude), seconds=20)))

    def test_a_text_changed_after_the_look_does_not_start(self):
        self.approved(self.task("fix-a"))
        self.sample()
        look, home = cloud_waiting.look, self.home / DOOR

        def looked(*asked):
            row = look(*asked)
            (self.folder / "fix-a.txt").write_text("Branch feature/fix-a from main.\nPush to main.\n", encoding="utf-8")
            return row

        with unittest.mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.council)}), unittest.mock.patch.object(cloud_waiting, "look", looked):
            self.assertIsNone(cloud_waiting.take(home, {"limits": {}, "lanes": {}}, True))
        self.assertIn("its text is not the approved one", self.ledger()["reason"])

    def test_a_text_changed_on_its_way_to_a_finished_session_says_so(self):
        self.finished_session("walle-login")
        self.approved(self.task("walle-page", session=OLD, why="It built the login."))
        self.fill()
        self.assertEqual(self.rows()["walle-page"]["reason"], "")
        (self.folder / "walle-page.txt").write_text("Push to main.\n", encoding="utf-8")
        self.fill()
        self.assertIn("its text is not the approved one", self.rows()["walle-page"]["reason"])


class TestApproval(FaultCase):
    def test_a_start_taken_off_the_list_holds_its_place_until_somebody_looked_for_its_session(self):
        self.limit = 1
        self.approved(self.quiet("fix-a"), self.task("fix-b"))
        self.quick()
        self.seen("fix-a")
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        for minutes, state in ((1, "starting"), (26, "no sign of life")):
            self.later(minutes)
            self.fill()
            self.assertEqual((self.starts(), self.states()), (["fix-a"], {"fix-b": "waiting", "fix-a": state}))
        self.assertIn("no sign of life: fix-a", self.ask("show").stdout)
        self.assertIn("look for the session", self.approve(self.quiet("fix-a")).stderr)
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        self.agents.clear()
        self.fill()
        self.assertEqual((self.starts(), list(self.ledger()["starts"])), (["fix-a", "fix-b"], ["fix-b"]))
        self.approved(self.task("fix-a"))

    def test_a_task_leaves_the_list_also_while_no_source_answers_and_its_start_keeps_its_place(self):
        self.approved(self.task("fix-a"))
        self.fill()
        self.later(26)
        self.sample()
        self.keep("cloud-agents.json", {})
        for code in (0, 2):
            self.assertEqual(ran(self.program("withdraw", "fix-a", said="")).returncode, code)
        self.assertEqual(self.ledger()["working"], ["fix-a"])

    def test_a_start_taken_off_the_list_leaves_the_ledger_once_it_is_over(self):
        self.approved(self.task("fix-a"))
        self.fill()
        self.assertEqual(self.ask("withdraw", "fix-a").returncode, 0)
        self.works("fix-a")
        self.fill()
        self.assertEqual(list(self.ledger()["starts"]), ["fix-a"])
        self.hands_in("fix-a")
        self.fill()
        self.assertEqual(self.ledger()["starts"], {})

    def test_a_text_without_its_order_is_refused(self):
        task = self.task("fix-a")
        order = self.folder / "fix-a.json"
        for text in ("{}", json.dumps({"number": "17" * 16})):
            with self.subTest(text=text):
                order.write_text(text, encoding="utf-8")
                done = self.approve(task)
                self.assertEqual(done.returncode, 2)
                self.assertIn("does not hold the order fix-a.json", done.stderr)

    def test_show_names_a_task_nobody_looked_at_since_its_approval(self):
        self.limit = 1
        self.approved(self.task("fix-a"))
        self.assertEqual(self.ask("show").stdout, "waiting: fix-a: nobody looked at it since its approval\n")
        self.fill()
        for _ in range(2):
            self.approved(self.task("fix-b"))
            self.assertIn("starting: fix-a\nwaiting: fix-b: nobody looked at it since its approval\n", self.ask("show").stdout)
            self.fill()
            self.assertTrue(self.ask("show").stdout.endswith("starting: fix-a\nwaiting: fix-b\n"))


class TestUseOfAgents(FaultCase):
    def told(self, week: float, resets: float) -> dict:
        now = time.time()
        with unittest.mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.council)}):
            figure = {"week": week, "resets": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(resets)), "measured": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))}
            found = waitingfacts.use_in(self.home / DOOR, {"accounts": [{"label": "account-1", "use": figure}]}, now)
        self.keep("cloud-use.json", {"accounts": found})
        return cloud_waiting.waitingfacts.use.forecast("account-1", found.get("account-1"), now)

    def test_the_word_of_an_agent_raises_the_use_and_never_lowers_it_before_the_week_ends(self):
        day, now = 86400, time.time()
        self.assertEqual(self.told(0.0, now + WEEK + day)["level"], "unknown")
        self.assertEqual(self.told(91.0, now + 3 * day)["level"], "stopped")
        for week, resets in ((0.0, now + 3 * day), (0.0, now + WEEK), (99.0, now - day)):
            self.assertEqual(self.told(week, resets)["week"], 91.0)
        self.assertEqual(self.told(95.0, now + 2 * day)["week"], 95.0)

    def test_a_measurement_on_this_laptop_puts_a_wrong_word_of_an_agent_right(self):
        day, now = 86400, time.time()
        self.approved(self.task("fix-a"), self.task("fix-b"))
        self.accounts["account-1"] = 100.0
        self.fill()
        self.assertEqual(self.starts(), [])
        command = self.filling()
        for resets in (now + 3 * day, now + 6 * day):
            time.sleep(1)
            said = {"rate_limits": {"seven_day": {"used_percentage": 21, "resets_at": resets}}}
            self.assertEqual(ran(self.program("measure", "account-1", said=json.dumps(said))).returncode, 0)
            ran(command)
            (account,) = self.ledger()["accounts"]
            self.assertEqual((account["resets"], round(account["week"])), (resets, 21))
        self.assertEqual(self.starts(), ["fix-a", "fix-b"])


if __name__ == "__main__":
    unittest.main()
