"""Exercise requirement 453 in the hub."""

from __future__ import annotations

import json
import unittest

from hub_case import HubCase
from kvb_orchestrator import taskboards
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.settings import SETTINGS, valid_settings

URL = "https://op.example.org/work_packages/501"
LINE = {"agent": "*", "project": 5, "create": "ask", "change": "allow"}
FULL = {"on": True, "size": 13, "boards": {"store": 6, "core": 5}, "rights": [LINE, {**LINE, "agent": "Rocky"}]}


class TestSetting(unittest.TestCase):
    def test_it_is_off_until_somebody_turns_it_on_and_an_older_page_keeps_it(self):
        self.assertEqual(SETTINGS["task_boards"], {"on": False, "size": 8, "boards": {}, "rights": []})
        self.assertEqual(valid_settings({**SETTINGS, "task_boards": FULL})["task_boards"], {**FULL, "boards": {"core": 5, "store": 6}})

    def test_what_means_nothing_is_refused(self):
        wrong = [None, {**FULL, "on": 1}, {**FULL, "size": 4}, {**FULL, "size": True}, {**FULL, "token": "x"}, {**FULL, "boards": {"No Id": 5}}, {**FULL, "boards": {"core": "5"}}, {**FULL, "boards": {"core": 0}},
                 {**FULL, "rights": [LINE, LINE]}, {**FULL, "rights": [{**LINE, "create": "yes"}]}, {**FULL, "rights": [{**LINE, "agent": "--all"}]}, {**FULL, "rights": [{**LINE, "agent": 3}]}, {**FULL, "rights": [{"agent": "*"}]}]
        for raw in wrong:
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                taskboards.task_boards_setting(raw)


class TestState(HubCase):
    def written(self, tasks: dict, error: str = "") -> None:
        folder = self.kept / "openproject"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "tasks.json").write_text(json.dumps({"version": 1, "error": error, "tasks": tasks}), encoding="utf-8")

    def test_a_task_shows_its_work_package_what_a_person_changed_there_and_why_none_stands(self):
        self.write_council({"rasci.json": {task: {"title": task, "worker": "Rocky", "status": "running", "roles": {"Rocky": "RA"}} for task in ("big", "held", "small")}})
        self.written({"big": {"id": 501, "url": URL, "project": 5, "reason": "", "person": {"due": "2027-01-10", "priority": "High", "start": "soon"}, "sent": {}}, "held": {"reason": "Rocky belongs to no circle", "url": "javascript:alert(1)"}}, "no token")
        state = self.snapshot()
        packages = {row["task"]: row["package"] for row in state["tasks"] if "package" in row}
        self.assertEqual(packages["big"], {"id": 501, "url": URL, "project": 5, "reason": "", "person": {"due": "2027-01-10", "priority": "High"}})
        self.assertEqual((packages["held"]["url"], packages["held"]["reason"], len(packages)), ("", "Rocky belongs to no circle", 2))
        self.assertEqual(state["task_boards"]["problem"], "no token")

    def test_who_writes_into_openproject_changes_only_with_the_passkey(self):
        signer, base = self.pin(), self.httpd.hub.settings.get()
        changed = {**base, "task_boards": {**base["task_boards"], "on": True, "rights": [{"agent": "*", "project": 5, "create": "allow", "change": "allow"}]}, "base": base}
        self.assertEqual(self.post_json("/api/settings", changed, self.guard(self.host))[0], 400)
        self.assertEqual(self.httpd.hub.settings.get()["task_boards"], base["task_boards"])
        payload = json.loads(self.post_json("/api/settings/sign", changed, self.guard(self.host))[2])["payload"]
        self.assertEqual(self.post_json("/api/settings", {**changed, "proof": signer.proof(payload, self.origin)}, self.guard(self.host))[0], 200)
        self.assertEqual(self.httpd.hub.settings.get()["task_boards"]["on"], True)

    def test_the_open_tasks_with_a_gap_are_counted_for_each_agent(self):
        whole = {"key_results": [{"text": "x", "met": False}]}
        self.write_council({"rasci.json": {
            "a": {"worker": "Rocky", "roles": {"Rocky": "RA"}, "status": "running", **whole}, "b": {"worker": "Rocky (session 1)", "roles": {"Rocky": "R"}, "status": "running", **whole},
            "c": {"worker": "Rocky", "roles": {}, "status": "queued"}, "d": {"worker": "Vera", "roles": {"Vera": "RA"}}, "e": {"worker": "Vera", "roles": {}, "status": "done"}, "operator/x": {"worker": "Vera", "roles": {}, "status": "queued"},
        }})
        self.assertEqual(self.snapshot()["task_boards"]["gaps"], [{"agent": "Rocky", "tasks": 2}, {"agent": "Vera", "tasks": 1}])


if __name__ == "__main__":
    unittest.main()
