from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator.listenbeat import deaf_agents
from kvb_orchestrator.presence import BUSY, IDLE

SKILLS = REPO_ROOT / "skills"
SPEC = importlib.util.spec_from_file_location("listeners_for_281", SKILLS / "kvb-org-organize" / "scripts" / "listeners.py")
listeners = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(listeners)
NOW = 1_800_000_000.0
LONG_AGO = NOW - 6 * 3600


def record(name: str, status: str = IDLE, changed: float = LONG_AGO, running: bool = True) -> dict:
    return {"name": name, "status": status, "statusUpdatedAt": int(changed * 1000), "running": running}


class Council(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.council = Path(tmp.name)
        (self.council / listeners.FOLDER).mkdir()

    def beat(self, sid: str, at: float) -> Path:
        pidfile = self.council / listeners.FOLDER / f"{sid}.pid"
        pidfile.write_text("4242", encoding="utf-8")
        os.utime(pidfile, (at, at))
        return pidfile


class TestBeatAge(Council):
    def test_a_beat_older_than_three_minutes_or_none_is_deaf_and_a_polling_listener_never_is(self):
        pidfile = self.beat("s1", NOW)
        for age, deaf in ((0, False), (listeners.POLL_SECONDS, False), (listeners.DEAF_SECONDS, False), (listeners.DEAF_SECONDS + 1, True)):
            with self.subTest(age=age):
                self.assertEqual(listeners.deaf(pidfile, NOW + age), deaf)
        self.assertTrue(listeners.deaf(self.council / listeners.FOLDER / "none.pid", NOW))

    def test_a_link_or_folder_in_place_of_the_pid_file_counts_as_no_beat(self):
        target = self.beat("real", NOW)
        (self.council / listeners.FOLDER / "linked.pid").symlink_to(target)
        (self.council / listeners.FOLDER / "folder.pid").mkdir()
        for name in ("linked.pid", "folder.pid"):
            with self.subTest(name=name):
                self.assertIsNone(listeners.beat_age(self.council / listeners.FOLDER / name, NOW))
                self.assertTrue(listeners.deaf(self.council / listeners.FOLDER / name, NOW))
                self.assertFalse(listeners.fresh(self.council / listeners.FOLDER / name, NOW))

    def test_fresh_keeps_its_own_threshold_below_the_deaf_one(self):
        pidfile = self.beat("s1", NOW)
        self.assertTrue(listeners.fresh(pidfile, NOW + listeners.STALE_SECONDS - 1))
        self.assertFalse(listeners.fresh(pidfile, NOW + listeners.STALE_SECONDS))
        self.assertFalse(listeners.deaf(pidfile, NOW + listeners.STALE_SECONDS))


class TestDeafAgents(Council):
    def test_only_long_idle_running_sessions_with_a_stale_or_missing_beat_are_deaf(self):
        self.beat("s1", NOW - listeners.DEAF_SECONDS - 5)
        self.beat("s2", NOW - 20)
        self.beat("s3", NOW - listeners.DEAF_SECONDS - 5)
        self.beat("s4", NOW - listeners.DEAF_SECONDS - 5)
        sessions = {
            "s1": record("Store session"),
            "s2": record("Stage 2.0"),
            "s3": record("Busy one", status=BUSY),
            "s4": record("Just idle", changed=NOW - 60),
            "s5": record("Never listened"),
            "s6": record("Gone", running=False),
            "s7": {**record("Rank (Codex)"), "runtime": "codex"},
            "../s1": record("Escape"),
        }
        self.assertEqual(deaf_agents(SKILLS, self.council, sessions, NOW), [
            {"agent": "Never listened", "session": "s5"}, {"agent": "Store", "session": "s1"},
        ])

    def test_without_the_installed_rule_nobody_is_marked(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(deaf_agents(Path(empty), self.council, {"s1": record("Store")}, NOW), [])


class TestDeafInTheState(HubCase):
    def test_a_listener_that_stops_beating_marks_its_agent_deaf_and_a_new_listener_clears_it(self):
        now = time.time()
        stamp = int((now - 3600) * 1000)
        sessions = {"s1": {"name": "Store session", "status": IDLE, "statusUpdatedAt": stamp, "running": True}}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": sessions}), encoding="utf-8")
        folder = self.council / listeners.FOLDER
        folder.mkdir(parents=True)
        pidfile = folder / "s1.pid"
        pidfile.write_text("4242", encoding="utf-8")
        self.assertEqual(self.snapshot()["deaf"], [])
        stopped = now - listeners.DEAF_SECONDS - 30
        os.utime(pidfile, (stopped, stopped))
        self.assertEqual(self.snapshot()["deaf"], [{"agent": "Store", "session": "s1"}])
        pidfile.unlink()
        pidfile.write_text("4343", encoding="utf-8")
        self.assertEqual(self.snapshot()["deaf"], [])


if __name__ == "__main__":
    unittest.main()
