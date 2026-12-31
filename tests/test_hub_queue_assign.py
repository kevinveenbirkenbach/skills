from __future__ import annotations

import json
import os
import shutil
import time
import unittest
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, REPO_ROOT, runner, signing
from kvb_orchestrator import skill_scripts, tasking
from kvb_org_queue import support as fixtures
from test_hub_kanban import change
from test_hub_queue_controls import QUEUE
from test_hub_queue_priority import node

QUEUE_CONTROLS = HUB / "templates" / "queuecontrols.js"
ASSIGN_PROBE = r"""
const C = require(process.argv[1]);
const claims = [{agent: "Stage"}, {agent: "Docs"}, {agent: ""}];
console.log(JSON.stringify({
  targets: C.assignTargets(claims, ["Docs", "Main 2.0", "-x"], "Stage"),
  refusals: ["", "operator/push", "hotfix/x", "work/a"].map(C.assignRefusal),
  change: C.assignChange("work/a", "Docs"),
}));
"""
REGISTER = {
    "work/a": {"title": "A", "status": "queued", "worker": "Stage"},
    "work/d": {"title": "D", "status": "done", "worker": "Docs"},
    "operator/push": {"title": "git push", "workdir": "/repo", "status": "queued"},
}


class TestWorkerArgv(unittest.TestCase):
    def test_the_signed_contract_takes_a_worker_change(self):
        argv = ["set", "t1", "--worker", "Stage 2.0"]
        self.assertEqual(signing.task_argv("t1", argv), argv)

    def test_a_worker_with_a_semicolon_newline_leading_dash_or_over_64_characters_is_refused(self):
        for worker in ("a;b", "a\nb", "-x", " x", "x" * 65, ""):
            with self.subTest(worker=worker), self.assertRaises(signing.Refused):
                signing.task_argv("t1", ["set", "t1", "--worker", worker])

    def test_a_worker_change_of_an_operator_task_or_with_a_second_flag_is_refused(self):
        for task, argv in (("operator/push", ["set", "operator/push", "--worker", "Stage"]), ("t1", ["set", "t1", "--worker", "Stage", "--prio", "2"])):
            with self.subTest(argv=argv), self.assertRaises(signing.Refused):
                signing.task_argv(task, argv)


class TestAffected(unittest.TestCase):
    def test_a_worker_change_tells_the_previous_and_the_new_worker_once_each(self):
        items = [{"id": "work/a", "argv": ["set", "work/a", "--worker", "Docs"], "previous": "Stage"}]
        found = tasking.affected(items, {"work/a": {"worker": "Docs"}})
        self.assertEqual(found, {"Stage": ["rasci.py set work/a --worker Docs"], "Docs": ["rasci.py set work/a --worker Docs"]})

    def test_a_change_without_a_previous_worker_tells_only_the_row_worker(self):
        items = [{"id": "work/a", "argv": ["set", "work/a", "--prio", "2"], "previous": None}]
        self.assertEqual(tasking.affected(items, {"work/a": {"worker": "Stage"}}), {"Stage": ["rasci.py set work/a --prio 2"]})


class TestAssignModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(ASSIGN_PROBE, str(QUEUE_CONTROLS))

    def test_the_agent_list_leads_with_the_agent_order_and_leaves_out_the_worker_and_bad_names(self):
        self.assertEqual(self.data["targets"], ["Docs", "Main 2.0"])

    def test_a_job_without_a_task_or_with_a_command_or_hotfix_task_names_why(self):
        refusals = self.data["refusals"]
        self.assertTrue(all(refusals[:3]), refusals)
        self.assertIsNone(refusals[3])

    def test_the_sheet_sends_the_same_item_as_the_board_entry(self):
        self.assertEqual(self.data["change"], {"task": "work/a", "argv": ["set", "work/a", "--worker", "Docs"]})


class TestHubAssign(HubCase):
    def setup_agents(self) -> None:
        self.write_council({"rasci.json": REGISTER, "agent-order.json": {"agents": ["Stage", "Docs"]}})
        self.claim("s1", "Stage session")
        self.claim("s2", "Docs")

    def signs(self, items: list[dict]) -> int:
        return self.post_json("/api/sign", {"items": items}, self.guard(self.host))[0]

    def test_a_signed_worker_change_reaches_the_register_and_tells_both_workers_once(self):
        self.setup_agents()
        signer = self.pin()
        items = [change(["set", "work/a", "--worker", "Docs"], "work/a")]
        status, _, body = self.post_json("/api/tasks", {"items": items, "proof": self.signed(items, signer)}, self.guard(self.host))
        self.assertEqual((status, self.scripts.calls), (202, []), body)
        self.run_runner()
        stored = json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["work/a"]["worker"], "Docs")
        told = f"{tasking.TOLD}: rasci.py set work/a --worker Docs"
        self.assertEqual(self.scripts.calls, [
            (skill_scripts.RADIO, ["post", "--to", "Stage session", "--session", "Operator", told]),
            (skill_scripts.RADIO, ["post", "--to", "Docs", "--session", "Operator", told]),
        ])

    def test_a_signed_worker_change_leaves_the_tasks_queue_jobs_under_their_holder_while_a_cancel_would_not(self):
        self.setup_agents()
        me = (os.getpid(), fixtures._load(QUEUE).identity(os.getpid()))
        rows = [fixtures.stored(seq, status, me, (None, None)) for seq, status in ((1, "active"), (2, "waiting"))]
        self.write_council({"queue.json": {"seq": 2, "entries": rows}})
        order = self.httpd.hub.queue_order
        order.script, order.home = QUEUE, self.outside / "home"
        config = order.home / ".claude" / "agents-council" / "config.json"
        config.parent.mkdir(parents=True)
        shutil.copyfile(REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json", config)

        def held() -> list[tuple[str, str, str, str]]:
            return [(job["id"], job["status"], job["session"], job["task"]) for job in order.run()]

        self.assertEqual(held(), [("test-1", "active", "s1", "work/a"), ("test-2", "waiting", "s1", "work/a")])
        items = [change(["set", "work/a", "--worker", "Docs"], "work/a")]
        status, _, body = self.post_json("/api/tasks", {"items": items, "proof": self.signed(items, self.pin())}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        self.run_runner()
        self.assertEqual(json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))["work/a"]["worker"], "Docs")
        self.assertEqual(held(), [("test-1", "active", "s1", "work/a"), ("test-2", "waiting", "s1", "work/a")])
        self.write_council({"queue.json": {"seq": 2, "entries": rows[:1]}})
        self.assertEqual(held(), [("test-1", "active", "s1", "work/a")])

    def test_a_batch_with_a_refused_change_tells_the_worker_of_the_applied_one_once_in_either_order(self):
        self.setup_agents()
        refused, done = {"code": None, "refused": True}, {"code": 0, "refused": False, "checked": True}
        for answers in ((refused, done), (done, refused)):
            with self.subTest(first=answers[0]):
                self.scripts.calls.clear()
                fields = {"kind": "task", "task": "work/a", "command": "x", "directory": "", "sha256": "", "status": "running", "proof": None, "batch": str(len(answers[0])), "code": None, "output": "", "started": None, "finished": None}
                batch = [self.httpd.hub.jobs.add({**fields, "argv": ["set", "work/a", "--prio", str(answer["code"])], "created_ts": time.time()})["id"] for answer in answers]
                for job, answer in zip(batch, answers, strict=True):
                    self.httpd.hub.report(job, json.dumps({"output": "", **answer}).encode())
                self.assertEqual(self.scripts.calls, [(skill_scripts.RADIO, ["post", "--to", "Stage session", "--session", "Operator", f"{tasking.TOLD}: rasci.py set work/a --prio 0"])])

    def test_the_hub_refuses_an_unknown_name_the_current_worker_an_ended_and_an_operator_task(self):
        self.setup_agents()
        for argv, code in (
            (["set", "work/a", "--worker", "Nobody"], 400),
            (["set", "work/a", "--worker", "Stage"], 400),
            (["set", "work/d", "--worker", "Stage"], 409),
            (["set", "operator/push", "--worker", "Stage"], 400),
        ):
            with self.subTest(argv=argv):
                self.assertEqual(self.signs([change(argv, argv[1])]), code)
        self.assertEqual(self.signs([change(["set", "work/a", "--worker", "Docs"], "work/a")]), 200)
        self.assertEqual(self.scripts.calls, [])

    def test_the_hub_refuses_an_external_principal_and_points_to_its_sheet(self):
        self.setup_agents()
        with mock.patch.object(type(self.httpd.hub), "access_records", return_value={"p1": {"access": {"name": "Docs"}}}):
            status, _, body = self.post_json("/api/sign", {"items": [change(["set", "work/a", "--worker", "Docs"], "work/a")]}, self.guard(self.host))
        self.assertEqual(status, 400)
        self.assertIn(tasking.PRINCIPAL_WORKER, body.decode("utf-8"))

    def test_a_forged_worker_argv_is_refused_by_the_runner_and_the_register_stays(self):
        self.setup_agents()
        before = (self.council / "rasci.json").read_bytes()
        signer = self.pin()
        items = [change(["set", "work/a", "--worker", "Docs"], "work/a")]
        proof = self.signed(items, signer)
        fields = {"kind": "task", "task": "work/a", "argv": ["set", "work/a", "--worker", "Docs; rm"], "command": "x", "directory": "", "sha256": "", "status": "queued", "proof": proof}
        forged = self.httpd.hub.jobs.add({**fields, "code": None, "output": "", "created_ts": time.time(), "started": None, "finished": None})
        self.run_runner()
        record = self.httpd.hub.jobs.get(forged["id"])
        self.assertEqual(record["status"], "refused")
        self.assertTrue(record["output"].startswith(runner.REFUSED), record["output"])
        self.assertEqual((self.council / "rasci.json").read_bytes(), before)
