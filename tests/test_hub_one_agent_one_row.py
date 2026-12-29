from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

from hub_case import HubCase
from hub_support import REPO_ROOT, iso
from kvb_orchestrator import hub, names, skill_scripts
from kvb_orchestrator.graph import Scene, graph
from kvb_orchestrator.names import PSEUDO, Directory
from kvb_orchestrator.register import (
    AGENT_ORDER,
    agent_order,
    current_order,
    migration,
    order_pins,
    renamed,
)

RASCI = REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py"


def entry(session: str, name: str, ts: float) -> dict:
    return {"session": session, "name": name, "first_seen": ts, "source": "title"}


RENAMED = [entry("s1", "WALL-E", 10.0), entry("s1", "Walle Integrator", 20.0)]
TAKEN = [*RENAMED, entry("s2", "WALL-E", 30.0)]


class TestAliases(unittest.TestCase):
    def test_an_old_name_and_the_new_name_resolve_to_the_same_session(self):
        directory = Directory(RENAMED)
        self.assertEqual((directory.key("WALL-E", 25.0), directory.key("Walle Integrator", 25.0)), ("s1", "s1"))
        self.assertEqual(directory.current("WALL-E", 25.0), "Walle Integrator")

    def test_the_newest_holder_takes_the_old_name_and_the_first_keeps_its_new_one(self):
        directory = Directory(TAKEN)
        self.assertEqual((directory.key("WALL-E", 40.0), directory.key("Walle Integrator", 40.0)), ("s2", "s1"))
        self.assertEqual(directory.key("WALL-E", 25.0), "s1")

    def test_an_unknown_name_resolves_to_no_session(self):
        directory = Directory(RENAMED)
        self.assertEqual((directory.key("Ghost", 25.0), directory.current("Ghost", 25.0)), (f"{PSEUDO}Ghost", ""))

    def test_a_pinned_session_wins_over_the_name(self):
        directory = Directory(TAKEN)
        self.assertEqual(directory.key("WALL-E", 40.0, "s1"), "s1")
        self.assertEqual(directory.current("WALL-E", 40.0, "s1"), "Walle Integrator")

    def test_the_session_that_still_goes_by_a_name_wins_over_a_later_taker_that_left_it(self):
        directory = Directory([entry("s1", "X", 10.0), entry("s2", "X", 20.0), entry("s2", "Z", 30.0)])
        self.assertEqual((directory.key("X", 40.0), directory.key("Z", 40.0)), ("s1", "s2"))


class TestPinning(unittest.TestCase):
    def test_a_failed_pass_does_not_end_the_pinning_thread(self):
        passes, again = [], threading.Event()

        class Hub:
            def pin_names(self, now: float) -> None:
                passes.append(now)
                if len(passes) == 1:
                    raise RuntimeError("register unreadable")
                again.set()

        stop = threading.Event()
        self.addCleanup(stop.set)
        with mock.patch.object(hub, "PIN_SCAN", 0.01), mock.patch("sys.stderr"):
            hub.pinning(Hub(), stop)
            self.assertTrue(again.wait(5))


class TestStores(unittest.TestCase):
    REGISTER: ClassVar[dict] = {
        "work/w": {"worker": "WALL-E", "status": "running", "roles": {"WALL-E": "RA", "Ghost": "C"}},
        "work/old": {"worker": "Retired", "status": "done"},
    }

    def setUp(self):
        self.council = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.council)], check=False))

    def order(self, data: dict) -> None:
        (self.council / AGENT_ORDER).write_text(json.dumps(data), encoding="utf-8")

    def test_the_migration_resolves_every_name_it_can_and_lists_the_rest(self):
        self.order({"agents": ["WALL-E", "Nobody"]})
        pins, unresolved = migration(self.REGISTER, self.council, Directory(RENAMED), 25.0)
        self.assertEqual((pins, unresolved), ({"WALL-E": "s1"}, ["Ghost", "Nobody"]))
        self.order({"agents": ["WALL-E"], "sessions": {"WALL-E": "s1"}})
        pinned = {"work/w": {**self.REGISTER["work/w"], "sessions": {"WALL-E": "s1"}}}
        self.assertEqual(migration(pinned, self.council, Directory(RENAMED), 25.0), ({}, ["Ghost"]))

    def test_a_renamed_agent_keeps_its_place_and_is_one_entry(self):
        self.order({"agents": ["Beta", "WALL-E"]})
        tasks = {**self.REGISTER, "work/b": {"worker": "Beta", "status": "running"}}
        claims = [{"office": "work/w", "agent": "Walle Integrator", "address": "Walle Integrator", "session": "s1"}]
        self.assertEqual(agent_order(tasks, claims, ["Beta", "WALL-E"]), ["Beta", "WALL-E", "Walle Integrator"])
        directory = Directory(RENAMED)
        self.assertEqual(current_order(renamed(tasks, directory, 25.0), claims, self.council, directory, 25.0), ["Beta", "Walle Integrator"])

    def test_the_pinned_session_keeps_the_place_after_another_session_takes_the_old_name(self):
        self.order({"agents": ["WALL-E", "Beta"], "sessions": {"WALL-E": "s1"}})
        tasks = {"work/w": {"worker": "WALL-E", "status": "running", "sessions": {"WALL-E": "s1"}}, "work/b": {"worker": "Beta", "status": "running"}}
        directory = Directory(TAKEN)
        self.assertEqual(current_order(renamed(tasks, directory, 40.0), [], self.council, directory, 40.0), ["Walle Integrator", "Beta"])

    def test_tasks_and_parties_show_under_the_new_name(self):
        shown = renamed(self.REGISTER, Directory(RENAMED), 25.0)
        self.assertEqual((shown["work/w"]["worker"], shown["work/w"]["roles"]), ("Walle Integrator", {"Walle Integrator": "RA", "Ghost": "C"}))
        self.assertEqual(self.REGISTER["work/w"]["worker"], "WALL-E")
        pinned = {"work/w": {"worker": "WALL-E", "status": "running", "roles": {}, "sessions": {"WALL-E": "s1"}}}
        self.assertEqual(renamed(pinned, Directory(TAKEN), 40.0)["work/w"]["worker"], "Walle Integrator")

    def test_no_graph_node_keeps_a_pseudo_key_for_a_held_name(self):
        directory = Directory(RENAMED)
        drawn = graph(Scene([], [], renamed(self.REGISTER, directory, 25.0), [], (0.0, 25.0), directory))
        ids = [node["id"] for node in drawn["nodes"]]
        self.assertIn("s1", ids)
        self.assertFalse([key for key in ids if key in (f"{PSEUDO}WALL-E", f"{PSEUDO}Walle Integrator")])

    def test_an_order_naming_an_old_name_another_session_took_lands_on_that_session(self):
        self.order({"agents": ["WALL-E", "Beta"], "sessions": {"WALL-E": "s1"}})
        tasks = {"work/b": {"worker": "Beta", "status": "running"}, "work/w": {"worker": "WALL-E", "status": "running"}}
        taken = Directory(TAKEN)
        pins = order_pins(["Walle Integrator", "WALL-E", "Beta"], tasks, [], self.council, lambda name: taken.find(name, 40.0))
        self.assertEqual(pins, ["--pins", json.dumps({"WALL-E": "s2", "Walle Integrator": "s1"}, sort_keys=True)])
        self.assertEqual(order_pins(["Beta"], tasks, [], self.council, lambda name: taken.find(name, 40.0)), [])


class TestRasciPin(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.root)], check=False))
        (self.root / "rasci.json").write_text(json.dumps({"work/w": {"worker": "WALL-E", "status": "running", "roles": {"WALL-E": "RA", "Ghost": "C"}}}), encoding="utf-8")
        (self.root / "agent-order.json").write_text(json.dumps({"agents": ["WALL-E"], "set": "x"}), encoding="utf-8")

    def rasci(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(RASCI), *args], capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "AGENTS_COUNCIL_ROOT": str(self.root)})

    def test_pin_writes_the_session_beside_each_name_once(self):
        done = self.rasci("agents", "pin", json.dumps({"WALL-E": "s1"}))
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "pinned 2"), done.stderr)
        row = json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))["work/w"]
        self.assertEqual((row["sessions"], row["worker"], "updated" in row), ({"WALL-E": "s1"}, "WALL-E", False))
        self.assertEqual(json.loads((self.root / "agent-order.json").read_text(encoding="utf-8"))["sessions"], {"WALL-E": "s1"})
        again = self.rasci("agents", "pin", json.dumps({"WALL-E": "s9"}))
        self.assertEqual(again.stdout.strip(), "pinned 0")
        self.assertEqual(self.rasci("agents", "pin", "[1]").returncode, 2)

    def test_a_new_order_keeps_the_pinned_sessions(self):
        self.rasci("agents", "pin", json.dumps({"WALL-E": "s1"}))
        done = self.rasci("agents", "order", "WALL-E")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads((self.root / "agent-order.json").read_text(encoding="utf-8"))["sessions"], {"WALL-E": "s1"})

    def row(self, task: str) -> dict:
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))[task]

    def test_an_assignment_drops_the_pin_of_the_name_it_sets(self):
        self.rasci("agents", "pin", json.dumps({"WALL-E": "s1"}))
        self.assertEqual(self.rasci("set", "work/w", "--worker", "WALL-E").returncode, 0)
        self.assertNotIn("sessions", self.row("work/w"))
        self.rasci("agents", "pin", json.dumps({"WALL-E": "s2"}))
        self.assertEqual(self.row("work/w")["sessions"], {"WALL-E": "s2"})
        self.assertEqual(self.rasci("role", "work/w", "WALL-E", "R").returncode, 0)
        self.assertNotIn("sessions", self.row("work/w"))

    def test_pin_leaves_an_ended_row_with_its_holder_then(self):
        rows = json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))
        rows["work/old"] = {"worker": "WALL-E", "status": "done", "end": "2026-12-14T00:00:00+00:00", "roles": {"WALL-E": "RA"}}
        (self.root / "rasci.json").write_text(json.dumps(rows), encoding="utf-8")
        self.rasci("agents", "pin", json.dumps({"WALL-E": "s2"}))
        self.assertNotIn("sessions", self.row("work/old"))
        self.assertEqual(self.row("work/w")["sessions"], {"WALL-E": "s2"})

    def test_pin_refuses_names_that_are_no_agent(self):
        for name in ("Operator", "Unassigned", "-", "subagent general-purpose (opus)"):
            with self.subTest(name=name):
                self.assertEqual(self.rasci("agents", "pin", json.dumps({name: "s1"})).returncode, 2)

    def test_a_stored_session_id_of_the_wrong_shape_is_dropped(self):
        (self.root / "agent-order.json").write_text(json.dumps({"agents": ["WALL-E"], "sessions": {"WALL-E": "../s1"}}), encoding="utf-8")
        self.assertEqual(self.rasci("agents", "order", "WALL-E").returncode, 0)
        self.assertNotIn("sessions", json.loads((self.root / "agent-order.json").read_text(encoding="utf-8")))

    def test_an_order_with_pins_moves_an_old_name_to_the_session_that_took_it(self):
        (self.root / "agent-order.json").write_text(json.dumps({"agents": ["WALL-E"], "sessions": {"WALL-E": "s1"}}), encoding="utf-8")
        done = self.rasci("agents", "order", "Walle Integrator,WALL-E", "--pins", json.dumps({"Walle Integrator": "s1", "WALL-E": "s2"}))
        self.assertEqual(done.returncode, 0, done.stderr)
        stored = json.loads((self.root / "agent-order.json").read_text(encoding="utf-8"))
        self.assertEqual((stored["agents"], stored["sessions"]), (["Walle Integrator", "WALL-E"], {"Walle Integrator": "s1", "WALL-E": "s2"}))


class TestHubRename(HubCase):
    def test_a_running_hub_serves_one_node_and_one_order_entry_for_a_renamed_session(self):
        now = time.time()
        claim = {"office": "work/w", "session": "s1", "runtime": "claude", "name": "WALL-E", "since": iso(now - 200), "beat": now, "work": "x"}
        register = {"work/w": {"worker": "WALL-E", "status": "running", "roles": {"WALL-E": "RA"}}}
        self.write_council({"work/w/claim.json": claim, "rasci.json": register, AGENT_ORDER: {"agents": ["WALL-E"]}})
        self.snapshot()
        self.assertEqual(self.scripts.calls, [])
        self.httpd.hub.pin_names(time.time())
        self.assertEqual([args for _, args in self.scripts.calls], [["agents", "pin", json.dumps({"WALL-E": "s1"}, sort_keys=True)]])
        folder = self.projects / "-repo" / "s1"
        folder.mkdir(parents=True)
        title = folder / "custom-title.json"
        title.write_text(json.dumps({"customTitle": "Walle Integrator"}), encoding="utf-8")
        os.utime(title, (now - 50, now - 50))
        self.write_council({"work/w/claim.json": {**claim, "name": "Walle Integrator"}})
        with mock.patch.object(names, "TITLE_SCAN", 0):
            snapshot = self.snapshot()
        sessions = [node for node in snapshot["graph"]["nodes"] if node["kind"] in ("session", "chair")]
        self.assertEqual([(node["id"], node["label"]) for node in sessions], [("s1", "Walle Integrator")])
        self.assertEqual(snapshot["agent_order"], ["Walle Integrator"])
        self.assertEqual([row["worker"] for row in snapshot["tasks"] if row["task"] == "work/w"], ["Walle Integrator"])

    def test_the_hubs_pass_writes_the_session_beside_every_name_it_can_and_lists_the_rest_unchanged(self):
        now = time.time()
        claim = {"office": "work/w", "session": "s1", "runtime": "claude", "name": "WALL-E", "since": iso(now - 200), "beat": now, "work": "x"}
        register = {
            "work/w": {"worker": "WALL-E", "status": "running", "roles": {"WALL-E": "RA", "Ghost": "C"}},
            "work/g": {"worker": "Ghost", "status": "running", "roles": {"Ghost": "RA"}},
        }
        self.write_council({"work/w/claim.json": claim, "rasci.json": register, AGENT_ORDER: {"agents": ["WALL-E", "Nobody"]}})
        self.snapshot()
        with tempfile.TemporaryDirectory() as home, contextlib.redirect_stderr(io.StringIO()) as told:
            self.scripts.run = skill_scripts.Scripts(skills=REPO_ROOT / "skills", council=self.council, home=Path(home)).run
            self.httpd.hub.pin_names(now)
            self.httpd.hub.pin_names(now)
        stored = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        self.assertEqual(stored, {**register, "work/w": {**register["work/w"], "sessions": {"WALL-E": "s1"}}})
        order = json.loads((self.council / AGENT_ORDER).read_text(encoding="utf-8"))
        self.assertEqual((order["agents"], order["sessions"]), (["WALL-E", "Nobody"], {"WALL-E": "s1"}))
        self.assertEqual(told.getvalue().splitlines(), ["names without a session, left unchanged: Ghost, Nobody"])


if __name__ == "__main__":
    unittest.main()
