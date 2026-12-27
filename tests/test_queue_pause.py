from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from kvb_org_queue import support as fixtures
from queue_support import STOPPED, Polls

NOW, HOUR = fixtures.NOW, fixtures.HOUR
PAUSING = fixtures.REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "pausing.py"
HELD = {"since": NOW - 600, "by": "Operator"}


class TestPauseGate(fixtures.Passes, unittest.TestCase):
    def gate(self, **switches: int):
        pausing = fixtures._load(PAUSING)
        cfg = {"pause": switches}
        return lambda entry: None if pausing.passes(entry, cfg, {"lint"}, "row") else pausing.reason(HELD)

    def jobs(self) -> list[dict]:
        return [fixtures.job(1, override={"ts": NOW, "at": 0, "mode": "flexible"}), fixtures.job(2, kind="lint", task="work/b"),
                fixtures.job(3, task="work/c", row=True), fixtures.job(4, task="work/b")]

    def test_negative_control_without_a_pause_every_job_starts(self):
        self.assertEqual(set(self.decide(self.jobs(), light={"lint"}).values()), {None})

    def test_paused_with_every_switch_off_no_waiting_job_starts_and_a_running_one_is_untouched(self):
        running = fixtures.job(9, status="active", workdir="/run")
        verdicts = self.decide([running, *self.jobs()], light={"lint"}, paused=self.gate())
        self.assertNotIn("j9", verdicts)
        self.assertEqual(set(verdicts.values()), {fixtures._load(PAUSING).reason(HELD)})
        self.assertTrue(next(iter(verdicts.values())).startswith("queue paused by Operator since "))

    def test_each_switch_lets_only_its_own_kind_through(self):
        for switch, passing in (("start_now", "j1"), ("light", "j2"), ("card_rows", "j3")):
            with self.subTest(switch=switch):
                verdicts = self.decide(self.jobs(), light={"lint"}, paused=self.gate(**{switch: 1}))
                self.assertEqual({key for key, value in verdicts.items() if value is None}, {passing})

    def test_a_paused_head_drains_nothing(self):
        running = fixtures.job(9, status="active", workdir="/run")
        _, drain, _ = self.run_pass([running, fixtures.job(1)], paused=self.gate(), footprints={"j9": {"ram": 70, "cpu": 0}, "j1": {"ram": 30, "cpu": 0}})
        self.assertIsNone(drain)


class TestPauseRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pausing = fixtures._load(PAUSING)

    def test_a_record_of_the_wrong_shape_reads_as_paused_and_names_itself(self):
        held = self.pausing.record({"pause": "yes"}, NOW)
        self.assertTrue(held["malformed"])
        self.assertIn("malformed pause record", self.pausing.headline(held))

    def test_a_duration_ends_at_its_until_and_none_never_ends(self):
        timed = {"pause": self.pausing.paused(NOW, "Operator", 2)}
        self.assertEqual(timed["pause"]["until"], NOW + 2 * HOUR)
        self.assertIsNotNone(self.pausing.record(timed, NOW + 2 * HOUR - 1))
        self.assertIsNone(self.pausing.record(timed, NOW + 2 * HOUR))
        self.assertTrue(self.pausing.expired(timed, NOW + 2 * HOUR))
        endless = {"pause": self.pausing.paused(NOW, "Operator", None)}
        self.assertNotIn("until", endless["pause"])
        self.assertIsNotNone(self.pausing.record(endless, NOW + 48 * HOUR))

    def test_who_may_pause_defaults_to_the_operator_alone(self):
        self.assertEqual(self.pausing.settings({}), {"who": 1, "start_now": 0, "light": 0, "card_rows": 0})
        self.assertIsNone(self.pausing.allowed({}, None, False))
        self.assertIsNotNone(self.pausing.allowed({}, "s1", True))
        chair = {"pause": {"who": 2}}
        self.assertIsNone(self.pausing.allowed(chair, "s1", True))
        self.assertIsNotNone(self.pausing.allowed(chair, "s2", False))
        self.assertIsNone(self.pausing.allowed({"pause": {"who": 3}}, "s2", False))
        self.assertIsNotNone(self.pausing.problem({"pause": {"who": 4}}))
        self.assertIsNotNone(self.pausing.problem({"pause": {"light": 2}}))
        self.assertIsNotNone(self.pausing.problem({"pause": {"other": 1}}))


class TestPauseCommands(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue
    wait_for = fixtures.Commands.wait_for

    def store(self) -> dict:
        return json.loads((self.root / "queue.json").read_text(encoding="utf-8"))

    def run_as(self, session: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(fixtures.QUEUE), *args], cwd=self.base, env={**self.env, "CLAUDE_CODE_SESSION_ID": session},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)

    def test_pause_writes_since_and_by_twice_keeps_the_first_and_resume_removes_it(self):
        self.write_store([])
        self.assertEqual(self.run_queue("pause").returncode, 0)
        first = self.store()["pause"]
        self.assertEqual((first["by"], "until" in first), ("Operator", False))
        self.assertEqual(self.run_queue("pause").returncode, 0)
        self.assertEqual(self.store()["pause"], first)
        self.assertTrue(self.run_queue("list").stdout.startswith("paused since "))
        self.assertEqual(self.run_queue("resume").returncode, 0)
        self.assertNotIn("pause", self.store())
        again = self.run_queue("resume")
        self.assertEqual((again.returncode, again.stdout.strip()), (0, "not paused"))

    def test_pause_for_stores_until_hours_after_since(self):
        self.write_store([])
        self.assertEqual(self.run_queue("pause", "--for", "2").returncode, 0)
        held = self.store()["pause"]
        self.assertEqual(held["until"] - held["since"], 2 * HOUR)
        self.assertEqual(self.run_queue("pause", "--for", "500").returncode, 2)

    def test_with_who_1_an_agent_session_neither_pauses_nor_resumes(self):
        self.write_store([])
        for verb in ("pause", "resume"):
            with self.subTest(verb=verb):
                done = self.run_as("s1", verb)
                self.assertEqual(done.returncode, 2)
                self.assertNotIn("pause", self.store())

    def test_with_who_3_any_session_pauses(self):
        self.cfg["pause"] = {"who": 3}
        self.write_config()
        self.write_store([])
        self.assertEqual(self.run_as("s1", "pause").returncode, 0)
        self.assertIn("pause", self.store())

    def test_an_agent_session_cannot_change_a_pause_setting(self):
        before = self.config.read_bytes()
        for key in ("pause.who", "pause.light", "pause.start_now", "pause.card_rows"):
            with self.subTest(key=key):
                done = self.run_as("s1", "config", "set", key, "1" if key != "pause.who" else "3")
                self.assertEqual(done.returncode, 2)
                self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(self.run_queue("config", "set", "pause.who", "2").returncode, 0)
        self.assertEqual(json.loads(self.config.read_text(encoding="utf-8"))["pause"]["who"], 2)

    def test_a_malformed_pause_reads_as_paused_and_list_names_it(self):
        queue = fixtures._load(fixtures.QUEUE)
        me = os.getpid()
        (self.root / "queue.json").write_text(json.dumps({"seq": 1, "pause": "yes", "entries": [
            {**fixtures.stored(1, "waiting", (me, queue.identity(me)), (None, None)), "polled": time.time(), "code": queue.CODE}]}), encoding="utf-8")
        listed = self.run_queue("list").stdout.splitlines()
        self.assertIn("malformed pause record", listed[0])
        rows = json.loads(self.run_queue("list", "--json").stdout)
        self.assertTrue(rows[0]["reason"].startswith("queue paused: malformed pause record"))

    def test_two_real_holds_a_pause_keeps_the_second_waiting_and_resume_grants_it(self):
        self.write_store([])
        self.assertEqual(self.run_queue("pause").returncode, 0)
        err = self.base / "held.err"
        stamp = self.base / "ran"
        with open(err, "w", encoding="utf-8") as handle:
            hold = subprocess.Popen([sys.executable, str(fixtures.QUEUE), "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--",
                                     sys.executable, "-c", f"open({str(stamp)!r}, 'w').write('ran')"],
                                    cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle)
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        self.wait_for(lambda: "queue paused by Operator" in err.read_text(encoding="utf-8"))
        self.assertFalse(stamp.exists())
        self.assertEqual(self.run_queue("resume").returncode, 0)
        self.assertEqual(hold.wait(timeout=90), 0)
        self.assertTrue(Path(stamp).exists())

    def hold(self, name: str, *command: str) -> tuple[subprocess.Popen, Path]:
        err = self.base / f"{name}.err"
        with open(err, "w", encoding="utf-8") as handle:
            started = subprocess.Popen([sys.executable, str(fixtures.QUEUE), "hold", "--kind", "test", "--task", "work/a", "--session", "s1", "--", *command],
                                       cwd=self.base, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=handle, start_new_session=True)
        self.addCleanup(started.wait)
        self.addCleanup(started.kill)
        return started, err

    def test_killing_every_hold_leaves_the_queue_paused_and_a_new_hold_waits_on_it(self):
        self.write_store([])
        self.assertEqual(self.run_queue("pause").returncode, 0)
        first, first_err = self.hold("first", sys.executable, "-c", "pass")
        self.wait_for(lambda: "queue paused by Operator" in first_err.read_text(encoding="utf-8"))
        os.killpg(first.pid, signal.SIGKILL)
        first.wait(timeout=30)
        self.assertIn("pause", self.store())
        stamp = self.base / "ran"
        second, second_err = self.hold("second", sys.executable, "-c", f"open({str(stamp)!r}, 'w').write('ran')")
        self.wait_for(lambda: "queue paused by Operator" in second_err.read_text(encoding="utf-8"))
        self.assertFalse(stamp.exists())
        self.assertIn("pause", self.store())
        self.assertEqual(self.run_queue("resume").returncode, 0)
        self.assertEqual(second.wait(timeout=90), 0)
        self.assertTrue(stamp.exists())

    def test_two_real_holds_a_pause_keeps_the_second_waiting_while_the_first_runs_to_its_end_and_a_timed_pause_lifts_itself(self):
        self.write_store([])
        gate = self.base / "go"
        first, _ = self.hold("first", sys.executable, "-c", f"import os, time\nwhile not os.path.exists({str(gate)!r}):\n    time.sleep(0.05)\n")
        self.wait_for(lambda: any(e["status"] == "active" for e in self.entries()))
        self.assertEqual(self.run_queue("pause", "--for", "0.25").returncode, 0)
        stamp = self.base / "ran"
        second, second_err = self.hold("second", sys.executable, "-c", f"open({str(stamp)!r}, 'w').write('ran')")
        self.wait_for(lambda: "queue paused by Operator" in second_err.read_text(encoding="utf-8"))
        gate.write_text("go", encoding="utf-8")
        self.assertEqual(first.wait(timeout=90), 0)
        self.assertFalse(stamp.exists())
        with fixtures._load(fixtures.QUEUE).store() as data:
            data["pause"]["until"] = time.time() - 1
        self.assertEqual(second.wait(timeout=90), 0)
        self.assertTrue(stamp.exists())
        self.assertNotIn("pause", self.store())


class TestPausePolls(Polls, unittest.TestCase):
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.start_polls()

    def paused_store(self, *entries: dict) -> None:
        self.keep({"seq": len(entries), "entries": list(entries), "pause": {"since": time.time() - 60, "by": "Operator"}})

    def test_a_paused_head_never_reaches_the_stall_escalation_and_posts_nothing(self):
        self.paused_store(self.stored(1, "waiting"))
        with fixtures.everywhere(self.queue, "stalled", side_effect=AssertionError("stalled() ran while paused")) as stall:
            self.assertEqual(self.polled("deploy-1", 3), STOPPED)
        stall.assert_not_called()
        self.assertEqual(self.posts(), [False, False, False])
        self.assertTrue(self.entries()[0]["reason"].startswith("queue paused by Operator since "))

    def test_negative_control_without_a_pause_a_blocked_head_reaches_the_stall_escalation(self):
        self.write_store([self.stored(1, "active", workdir="/run"), self.stored(2, "waiting")])
        with fixtures.everywhere(self.queue, "stalled", return_value=([], False, None)) as stall:
            self.polled("deploy-2", 1)
        stall.assert_called()

    def test_a_pause_survives_passes_whose_decide_raises_and_nothing_is_granted(self):
        self.paused_store(self.stored(1, "waiting"), self.stored(2, "waiting"))
        with fixtures.everywhere(self.queue, "decide", side_effect=TypeError("injected defect")):
            codes = [self.polled(entry_id, 3) for entry_id in ("deploy-1", "deploy-2")]
        self.assertEqual(codes, [STOPPED, STOPPED])
        data = self.store()
        self.assertEqual(data["pause"]["by"], "Operator")
        self.assertEqual([e["status"] for e in data["entries"]], ["waiting", "waiting"])
        self.assertEqual(self.polled("deploy-1", 2), STOPPED)
        self.assertEqual(self.entries()[0]["status"], "waiting")

    def run_pause(self, who: int, session: str, chairs: bool, home: Path) -> int:
        self.cfg["pause"] = {"who": who}
        self.write_config()
        env = {"CLAUDE_CODE_SESSION_ID": session, "HOME": str(home)}
        with mock.patch.dict(os.environ, env), mock.patch.object(self.queue.watch, "chairs", return_value=chairs):
            try:
                return self.queue.cmd_pause(argparse.Namespace(hours=None))
            except SystemExit as stop:
                return stop.code

    def security(self) -> list[str]:
        return [words[2] for sends, _ in self.sent for _, words in sends if words[:2] == ["send", "security"]]

    def named_home(self) -> Path:
        home = self.base / "named-home"
        sessions = home / ".claude" / "sessions"
        sessions.mkdir(parents=True)
        (sessions / "s1.json").write_text(json.dumps({"sessionId": "s1", "name": "Main 2.0"}), encoding="utf-8")
        return home

    def test_with_who_2_the_chair_pauses_with_one_security_post_and_another_session_changes_nothing(self):
        self.write_store([])
        home = self.named_home()
        self.assertEqual(self.run_pause(2, "s2", False, home), 2)
        self.assertNotIn("pause", self.store())
        self.assertEqual(self.security(), [])
        self.assertEqual(self.run_pause(2, "s1", True, home), 0)
        self.assertEqual(self.store()["pause"]["by"], "Main 2.0")
        (posted,) = self.security()
        self.assertIn("Main 2.0", posted)

    def test_with_who_3_any_session_pauses_and_the_operator_gets_one_security_post_naming_it(self):
        self.write_store([])
        home = self.named_home()
        self.assertEqual(self.run_pause(3, "s1", False, home), 0)
        self.assertEqual(self.run_pause(3, "s1", False, home), 0)
        (posted,) = self.security()
        self.assertIn("Main 2.0", posted)

    def test_negative_control_the_operators_own_pause_posts_no_security_message(self):
        self.write_store([])
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": ""}):
            self.assertEqual(self.queue.cmd_pause(argparse.Namespace(hours=None)), 0)
        self.assertEqual(self.security(), [])
        self.assertEqual(self.store()["pause"]["by"], "Operator")
