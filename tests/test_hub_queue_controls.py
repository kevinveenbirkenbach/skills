from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from _learned_support import LEARNED
from hub_case import HubCase
from hub_support import REPO_ROOT, RUNNER_ONCE, runner, signing
from kvb_orchestrator import queue_order
from kvb_orchestrator.queuelist.rows import queue_job
from test_hub_queue_overlay import calls, fake_queue

QUEUE = REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "queue.py"
LEARNED_QUEUE = """import json
import pathlib
import sys

here = pathlib.Path(__file__)
with here.with_suffix(".calls").open("a", encoding="utf-8") as calls:
    calls.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:] != ["learned", "--json"]:
    sys.exit(2)
sys.stdout.write(here.with_name("rows.json").read_text(encoding="utf-8"))
"""


def override(entry_id: str) -> dict:
    return {"kind": "queue", "argv": ["override", entry_id]}


def setting(key: str, value: str) -> dict:
    return {"kind": "queue", "argv": ["config", "set", key, value]}


class TestQueueArgv(unittest.TestCase):
    def test_exactly_override_move_operator_cancel_and_config_set_of_a_known_key_pass(self):
        for argv in (["override", "quality-high-1997"], ["move", "test-4", "--before", "test-2"], ["cancel", "deploy-7", "--operator", "--reason", "frees the slot for a hotfix; rerun after #3169"],
                     ["cancel", "deploy-7", "--operator", "--reason", "x" * 300], ["config", "set", "budget_percent.cpu", "180"], ["config", "set", "slot_limits.gui-dind", "2"],
                     ["config", "set", "ram_cap_percent.test", "35.5"], ["config", "set", "load_limits.sample_seconds", "5"],
                     ["config", "set", "load_limits.band_low", "60"], ["config", "set", "load_limits.band_high", "85"]):
            with self.subTest(argv=argv):
                self.assertEqual(signing.queue_argv(argv), argv)
                self.assertEqual(signing.queue_item(argv), {"kind": "queue", "argv": argv})

    def test_every_other_argv_is_refused(self):
        cases = {
            "not a list": "override x-1", "no texts": ["override", 1], "hold": ["hold", "--kind", "test", "--task", "t", "--", "rm", "-rf", "/"],
            "cancel": ["cancel", "test-1"], "list": ["list", "--json"], "extra": ["override", "test-1", "--session", "x"], "bare id": ["override", "test"],
            "option id": ["override", "--help"], "unknown key": ["config", "set", "cpu_cap_percent.test", "50"], "section only": ["config", "set", "budget_percent", "50"],
            "foreign section": ["config", "set", "thresholds_gb.stop", "1"], "load kinds": ["config", "set", "load_limits.kinds", "1"], "pattern kind": ["config", "set", "slot_limits.*", "1"],
            "exponent": ["config", "set", "budget_percent.cpu", "1e3"], "negative": ["config", "set", "budget_percent.cpu", "-5"], "nan": ["config", "set", "budget_percent.cpu", "NaN"],
            "config get": ["config", "get", "budget_percent.cpu", "1"], "missing value": ["config", "set", "budget_percent.cpu"],
            "cancel without reason": ["cancel", "test-1", "--operator"], "cancel reason flag only": ["cancel", "test-1", "--operator", "--reason"],
            "cancel empty reason": ["cancel", "test-1", "--operator", "--reason", ""], "cancel long reason": ["cancel", "test-1", "--operator", "--reason", "x" * 301],
            "cancel option reason": ["cancel", "test-1", "--operator", "--reason", "--session"], "cancel space reason": ["cancel", "test-1", "--operator", "--reason", " x"],
            "cancel trailing space": ["cancel", "test-1", "--operator", "--reason", "x "], "cancel newline": ["cancel", "test-1", "--operator", "--reason", "a\nb"],
            "cancel bidi": ["cancel", "test-1", "--operator", "--reason", "a\N{RIGHT-TO-LEFT OVERRIDE}b"], "cancel isolate": ["cancel", "test-1", "--operator", "--reason", "a\N{FIRST STRONG ISOLATE}b"],
            "cancel line separator": ["cancel", "test-1", "--operator", "--reason", "a\N{LINE SEPARATOR}b"], "cancel c1": ["cancel", "test-1", "--operator", "--reason", "a\x85b"],
            "cancel flags swapped": ["cancel", "test-1", "--reason", "x", "--operator"], "cancel session": ["cancel", "test-1", "--operator", "--reason", "x", "--session", "s1"],
            "cancel bare id": ["cancel", "test", "--operator", "--reason", "x"], "cancel own session": ["cancel", "test-1", "--session", "s1"],
            "move same id": ["move", "test-1", "--before", "test-1"], "move without before": ["move", "test-1", "test-2"], "move after": ["move", "test-1", "--after", "test-2"],
            "move option id": ["move", "--help", "--before", "test-2"], "move extra": ["move", "test-1", "--before", "test-2", "--session", "x"],
            "no ids": ["jump"], "twice": ["override", "test-1", "test-1"], "lift elsewhere": ["barrier", "--lift", "test-1"], "lift jump": ["jump", "test-1", "--lift"],
            "unknown verb": ["unpin", "test-1"], "too many": ["jump", *(f"test-{n}" for n in range(33))],
            "set no value": ["overrides", "set", "test"], "set bad scope": ["overrides", "set", "Test/e2e", "--ram", "5"], "set twice": ["overrides", "set", "test", "--ram", "5", "--ram", "6"],
            "set unknown option": ["overrides", "set", "test", "--swap", "5"], "set permanent and hours": ["overrides", "set", "test", "--ram", "5", "--hours", "2", "--permanent"],
            "set fraction slots": ["overrides", "set", "test", "--slots", "2.5"], "set missing value": ["overrides", "set", "test", "--ram"],
            "reset nothing": ["overrides", "reset"], "reset queue id": ["overrides", "reset", "test-1"], "reset all and id": ["overrides", "reset", "--all", "o1"],
            "move without target": ["move", "test-3"], "move bare id": ["move", "test", "--before", "test-1"], "move two": ["move", "test-3", "test-4", "--before", "test-1"],
        }
        for name, argv in cases.items():
            with self.subTest(name=name):
                self.assertRaises(signing.Refused, signing.queue_argv, argv)

    def test_the_operator_verbs_take_several_ids_and_the_overrides_their_grammar(self):
        for argv in (["override", "test-1", "deploy-2"], ["jump", "test-3", "test-1"], ["barrier", "test-5"], ["barrier", "test-5", "test-6", "--lift"],
                     ["overrides", "set", "test/e2e", "--slots", "3", "--hours", "2"], ["overrides", "set", "test", "--repo", "skills", "--ram", "30.5", "--permanent"],
                     ["overrides", "set", "test", "--job", "test-6401", "--cpu", "20", "--disk", "4", "--hours", "24"],
                     ["overrides", "reset", "o1", "o12"], ["overrides", "reset", "--all"], ["move", "test-3", "--before", "test-1"]):
            with self.subTest(argv=argv):
                self.assertEqual(signing.queue_argv(argv), argv)


class TestQueueRowLayers(unittest.TestCase):
    def test_a_row_carries_its_pins_needs_and_learning_bounded_and_an_older_row_none_of_them(self):
        ride = {"id": "o1", "scope": "test/e2e", "repository": None, "job": None, "field": "ram", "value": 20, "expires": None, "by": "Operator", "at": 1}
        raw = {"id": "test-1", "status": "waiting", "jump": True, "barrier": False, "needs": {"cpu_percent": 30.0, "ram_bytes": 1024, "disk_bytes": -5},
               "learning": {"source": "branch", "subkind": "test/e2e", "values": {"ram": {"learned": 12.5, "effective": 20, "override": ride}, "cpu": "x"}}}
        job = queue_job(raw)
        self.assertTrue(job["jump"])
        self.assertNotIn("barrier", job)
        self.assertEqual(job["needs"], {"cpu_percent": 30.0, "ram_bytes": 1024.0, "disk_bytes": None})
        self.assertEqual(job["learning"]["source"], "branch")
        self.assertEqual(job["learning"]["values"]["ram"], {"learned": 12.5, "effective": 20.0, "override": {
            "id": "o1", "scope": "test/e2e", "repository": None, "job": None, "field": "ram", "by": "Operator", "value": 20.0, "expires": None}})
        self.assertEqual(job["learning"]["values"]["cpu"], {"learned": None, "effective": None, "override": None})
        self.assertIsNone(queue_job({**raw, "learning": {"source": "nowhere", "values": {}}})["learning"]["source"])
        older = queue_job({"id": "test-2", "status": "waiting"})
        self.assertFalse({"jump", "barrier", "learning", "needs"} & set(older))

    def test_a_row_serves_its_core_span_and_its_granted_of_online_cores_bounded(self):
        ride = {"id": "o2", "scope": "quality-high", "repository": None, "job": "quality-high-7", "field": "cores_max", "value": 18, "expires": None, "by": "Operator", "at": 1}
        values = {"cores_min": {"learned": 12, "effective": 12, "override": None}, "cores_max": {"learned": 16, "effective": 18, "override": ride}}
        learning = queue_job({"id": "quality-high-7", "learning": {"values": values, "cores": {"granted": 14, "online": "x"}}})["learning"]
        self.assertEqual([learning["values"]["cores_min"], learning["values"]["cores_max"]["effective"], learning["values"]["cores_max"]["override"]["field"], learning["cores"]],
                         [{"learned": 12.0, "effective": 12.0, "override": None}, 18.0, "cores_max", {"granted": 14.0, "online": None}])

    def test_learned_keeps_the_table_and_the_overrides_of_a_queue_that_prints_them(self):
        data = {**LEARNED, "table": [{"kind": "test"}], "overrides": [], "unknown": 1}
        self.assertEqual(queue_order.learned_of(json.dumps(data)), {**LEARNED, "table": [{"kind": "test"}], "overrides": []})
        self.assertEqual(queue_order.learned_of(json.dumps({**LEARNED, "table": "x"})), LEARNED)


class TestHubQueue(HubCase):
    def test_two_staged_settings_take_one_signature_and_become_one_runner_job_each(self):
        items = [setting("budget_percent.cpu", "180"), setting("slot_limits.test", "2")]
        payload = self.prepare(items)["payload"]
        self.assertEqual(sorted(payload["items"]), sorted(signing.item_hash(signing.queue_item(item["argv"])) for item in items))
        proof = self.pin().proof(payload, self.origin)
        self.assertEqual(self.post_json("/api/queue", {"items": items, "proof": None}, self.guard(self.host))[0], 400)
        self.assertEqual(self.post_json("/api/queue", {"items": items, "proof": proof}, {"Host": self.host})[0], 403)
        status, _, body = self.post_json("/api/queue", {"items": items, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        self.assertEqual(len(json.loads(body)["jobs"]), 2)
        jobs = self.runner_jobs()
        self.assertEqual(sorted((job["kind"], job["argv"], job["command"]) for job in jobs), sorted(("queue", item["argv"], "queue.py " + " ".join(item["argv"])) for item in items))

    def test_the_hub_refuses_a_malformed_or_forged_queue_change_before_it_queues(self):
        for name, items in (("hold", [{"kind": "queue", "argv": ["hold", "--", "true"]}]), ("unknown key", [setting("cpu_cap_percent.test", "5")]), ("twice", [override("test-1"), override("test-1")]), ("extra key", [{**override("test-1"), "id": "x"}])):
            with self.subTest(name=name):
                status, _, body = self.post_json("/api/sign", {"items": items}, self.guard(self.host))
                self.assertEqual(status, 400, body)
        proof = self.signed([override("test-1")], self.pin())
        status, _, body = self.post_json("/api/queue", {"items": [override("test-2")], "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 400, body)
        self.assertEqual(self.runner_jobs(), [])

    def test_the_queue_route_serves_learned_json_read_only_and_none_without_it(self):
        script = fake_queue(self.state.parent / "fake-skills", LEARNED_QUEUE, LEARNED)
        self.httpd.hub.queue_order.script = script
        status, _, body = self.get("/api/queue")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body), {"learned": LEARNED, "priority": None})
        self.assertEqual(calls(script), ["learned --json", "priority list --json"])
        broken = fake_queue(self.state.parent / "broken-skills", LEARNED_QUEUE, {**LEARNED, "kinds": []})
        self.httpd.hub.queue_order.script = broken
        self.assertEqual(json.loads(self.get("/api/queue")[2]), {"learned": None, "priority": None})

    def test_a_learned_view_over_the_list_limit_still_reaches_the_hub(self):
        big = {**LEARNED, "history": LEARNED["history"] * 12000}
        self.assertGreater(len(json.dumps(big)), queue_order.ORDER_LIMIT)
        script = fake_queue(self.state.parent / "big-skills", LEARNED_QUEUE, big)
        self.httpd.hub.queue_order.script = script
        status, _, body = self.get("/api/queue")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["learned"]["load_limits"], LEARNED["load_limits"])


class TestRunnerQueue(HubCase):
    def setUp(self):
        super().setUp()
        self.home = self.outside / "home"
        self.config = self.home / ".claude" / "agents-council" / "config.json"
        self.config.parent.mkdir(parents=True)
        shipped = json.loads((REPO_ROOT / "skills" / "kvb-org-organize" / "config.default.json").read_text(encoding="utf-8"))
        self.config.write_text(json.dumps(shipped), encoding="utf-8")
        self.council.mkdir(exist_ok=True)
        me = os.getpid()
        entry = {"id": "test-1", "seq": 1, "kind": "test", "task": "work/a", "need_gb": 0, "hotfix": None, "workdir": "/w1", "session": "s1", "name": "s1",
                 "pid": me, "pid_start": None, "child": None, "child_start": None, "status": "waiting", "enqueued": time.time(), "granted": None, "cmd": "true"}
        (self.council / "queue.json").write_text(json.dumps({"seq": 1, "entries": [entry]}), encoding="utf-8")

    def run_queue_runner(self, flags: list[str]) -> None:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "runner.json"), "--state", str(self.state)]
        command = [sys.executable, str(RUNNER_ONCE), str(self.masking), "--port", str(self.port), "--interval", "0.1", *trust, *flags, "--once"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "HOME": str(self.home)})
        self.assertEqual(done.returncode, 0, done.stderr)

    def queue(self, items: list[dict]) -> None:
        proof = self.signed(items, self.pin())
        status, _, body = self.post_json("/api/queue", {"items": items, "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 202, body)

    def finished(self) -> list[tuple[str, int | None]]:
        return [(job["status"], job["code"]) for job in sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"])]

    def flags(self) -> list[str]:
        return ["--queue", str(QUEUE), "--council", str(self.council), "--rasci", str(REPO_ROOT / "skills" / "kvb-org-rasci" / "scripts" / "rasci.py")]

    def test_the_runner_overrides_the_signed_job_and_sets_both_signed_settings_by_argv(self):
        self.queue([override("test-1"), setting("budget_percent.cpu", "180"), setting("load_limits.cpu_percent", "95")])
        self.run_queue_runner(self.flags())
        self.assertEqual(self.finished(), [("done", 0)] * 3)
        entry = json.loads((self.council / "queue.json").read_text(encoding="utf-8"))["entries"][0]
        self.assertIn("ts", entry["override"])
        cfg = json.loads(self.config.read_text(encoding="utf-8"))
        self.assertEqual((cfg["budget_percent"]["cpu"], cfg["load_limits"]["cpu_percent"]), (180, 95))

    def test_the_runner_writes_a_profile_by_one_signed_argv_and_none_when_the_proof_is_gone(self):
        ring = {"colour": "#888888", "style": "dotted", "width": 1}
        saved = {"kind": "queue", "argv": ["priority", "profile", "set", "Quiet", "--order", "keeps_rank", "--admit", "queue", "--others", "beside",
                                           "--colour", ring["colour"], "--style", ring["style"], "--width", str(ring["width"])]}
        self.queue([saved])
        [job] = self.httpd.hub.jobs.listed()
        proof = job["proof"]
        before = self.config.read_bytes()
        self.httpd.hub.jobs.change(job["id"], {"proof": None})
        self.run_queue_runner(self.flags())
        self.assertEqual((self.httpd.hub.jobs.listed()[0]["status"], self.config.read_bytes()), ("refused", before))
        self.httpd.hub.jobs.change(job["id"], {"proof": proof, "status": "queued", "code": None, "finished": None})
        self.run_queue_runner(self.flags())
        self.assertEqual(self.finished(), [("done", 0)])
        profiles = {one["name"]: one for one in json.loads(self.config.read_text(encoding="utf-8"))["priority_profiles"]}
        self.assertEqual({name: profiles["Quiet"][name] for name in ("order", "admit", "others", "ring")}, {"order": "keeps_rank", "admit": "queue", "others": "beside", "ring": ring})

    def test_the_runner_cancels_a_waiting_job_of_any_session_by_the_signed_reason_and_calls_its_agent(self):
        self.queue([{"kind": "queue", "argv": ["cancel", "test-1", "--operator", "--reason", "frees the slot"]}])
        self.run_queue_runner(self.flags())
        self.assertEqual(self.finished(), [("done", 0)])
        self.assertEqual(json.loads((self.council / "queue.json").read_text(encoding="utf-8"))["entries"], [])
        rows = [json.loads(line) for line in (self.council / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(row["class"], row["to"], row["text"]) for row in rows], [("call", ["s1"], "Operator cancelled queue job test-1 (true): frees the slot")])

    def test_a_value_queue_py_refuses_fails_the_job_and_leaves_the_config(self):
        before = self.config.read_bytes()
        self.queue([setting("load_limits.mem_percent", "101")])
        self.run_queue_runner(self.flags())
        self.assertEqual(self.finished(), [("failed", 2)])
        self.assertEqual(self.config.read_bytes(), before)

    def test_without_queue_the_runner_refuses_and_writes_nothing(self):
        before = (self.council / "queue.json").read_bytes()
        self.queue([override("test-1")])
        self.run_queue_runner([])
        self.assertEqual([(job["status"], job["output"]) for job in self.httpd.hub.jobs.listed()], [("refused", runner.UNQUEUED)])
        self.assertEqual((self.council / "queue.json").read_bytes(), before)

    def test_the_runner_refuses_an_argv_that_differs_from_the_signed_one(self):
        self.queue([override("test-1")])
        job = self.httpd.hub.jobs.listed()[0]
        self.httpd.hub.jobs.change(job["id"], {"argv": ["override", "test-2"]})
        self.run_queue_runner(self.flags())
        refused = self.httpd.hub.jobs.listed()[0]
        self.assertEqual(refused["status"], "refused")
        self.assertIn("does not list this item", refused["output"])

    def test_the_runner_pauses_by_the_signed_argv_and_sets_a_signed_pause_setting(self):
        self.queue([{"kind": "queue", "argv": ["pause"]}, setting("pause.who", "2")])
        self.run_queue_runner(self.flags())
        self.assertEqual(self.finished(), [("done", 0)] * 2)
        held = json.loads((self.council / "queue.json").read_text(encoding="utf-8"))["pause"]
        self.assertEqual((held["by"], "until" in held), ("Operator", False))
        self.assertEqual(json.loads(self.config.read_text(encoding="utf-8"))["pause"]["who"], 2)

    def test_the_runner_refuses_a_pause_tampered_into_a_resume_and_the_store_stays(self):
        self.queue([{"kind": "queue", "argv": ["pause"]}])
        job = self.httpd.hub.jobs.listed()[0]
        self.httpd.hub.jobs.change(job["id"], {"argv": ["resume"]})
        before = (self.council / "queue.json").read_bytes()
        self.run_queue_runner(self.flags())
        refused = self.httpd.hub.jobs.listed()[0]
        self.assertEqual(refused["status"], "refused")
        self.assertIn("does not list this item", refused["output"])
        self.assertEqual((self.council / "queue.json").read_bytes(), before)

    def test_an_unsigned_pause_is_refused_before_the_runner_gets_a_job(self):
        status = self.post_json("/api/queue", {"items": [{"kind": "queue", "argv": ["pause"]}], "proof": None}, self.guard(self.host))[0]
        self.assertEqual(status, 400)
        self.assertEqual(self.httpd.hub.jobs.listed(), [])

    def test_queue_refusal_checks_the_argv_shape_before_any_signature(self):
        reason = runner.queue_refusal({"argv": ["hold", "--", "true"], "proof": None}, mock.Mock(), time.time())
        self.assertIn("queue.py override|jump|barrier <id>..., move <id> --before <id>, cancel <id> --operator --reason <text>, overrides set|reset, priority set|rm or config set", reason)
        with self.assertRaises(signing.Refused):
            runner.queue({"argv": ["cancel", "test-1"]}, runner.Scripts(register=None, gates=None, queue=Path("/x/queue.py"), schedules=None, radio=None, notes=None), print)


if __name__ == "__main__":
    unittest.main()
