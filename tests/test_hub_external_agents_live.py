from __future__ import annotations

import dataclasses
import json
import os
import time
import unittest
from unittest import mock

from hub_support import OPTIONS, REPO_ROOT
from kvb_orchestrator import skill_scripts
from kvb_orchestrator.register import REGISTER, read_register
from test_hub_external_agents import ExternalCase

TASK = "work/open"


class TestLiveAgent(ExternalCase):
    def setUp(self):
        super().setUp()
        self.httpd.hub = dataclasses.replace(self.httpd.hub, scripts=skill_scripts.Scripts(skills=REPO_ROOT / "skills", council=self.council, home=self.state))
        self.write_council({REGISTER: {TASK: {"title": "Open work", "status": "queued", "roles": {"Operator": "A"}}}})
        self.auth = self.grant(self.agent, self.agent_key, (["post", "newsletter"], ["post", "newsletter"]), {"rasci": "write", "memory": "read"}, False)

    def news(self) -> list[dict]:
        found = self.council / "news.jsonl"
        return [json.loads(line) for line in found.read_text(encoding="utf-8").splitlines()] if found.exists() else []

    def test_the_agent_posts_and_reads_through_rest_and_mcp(self):
        status, sent = self.rest("radio_post", {"class": "newsletter", "text": "hello via rest"}, self.auth)
        self.assertEqual(status, 200, sent)
        self.assertIsInstance(sent["ts"], float)
        self.sessions({"bbbb2222": {"sessionId": "bbbb2222", "name": "Stage", "running": True}})
        result = self.tool_call("radio_post", {"class": "post", "text": "hello via mcp", "to": ["Stage"]}, self.auth)
        self.assertFalse(result["isError"], result)
        self.assertEqual([(row["from"], row["class"], row["principal"], row["text"]) for row in self.news()],
                         [("Ext Agent", "newsletter", self.agent, "hello via rest"), ("Ext Agent", "post", self.agent, "hello via mcp")])
        status, read = self.rest("radio_read", {}, self.auth)
        self.assertEqual(status, 200, read)
        self.assertEqual([row["text"] for row in read["rows"]], ["hello via rest"])
        self.assertEqual(self.tool_call("radio_read", {}, self.auth)["structuredContent"], read)

    def test_the_agent_claims_a_task_through_mcp_and_rest(self):
        result = self.tool_call("task_claim", {"task": TASK}, self.auth)
        self.assertFalse(result["isError"], result)
        row = read_register(self.council / REGISTER)[TASK]
        self.assertEqual((row["worker"], row["status"]), ("Ext Agent", "running"))
        self.assertEqual(self.rest("task_claim", {"task": TASK}, self.auth), (200, {"task": TASK, "worker": "Ext Agent", "status": "running"}))

    def test_the_agent_asks_a_decision_through_mcp_and_rest(self):
        question = {"question": "Ship the external agents?", "options": OPTIONS, "recommended": "Wait"}
        status, made = self.rest("decision_request", question, self.auth)
        self.assertEqual(status, 200, made)
        mcp = self.tool_call("decision_request", question, self.auth)
        self.assertFalse(mcp["isError"], mcp)
        for decision_id in (made["id"], mcp["structuredContent"]["id"]):
            record = self.httpd.hub.decisions.get(decision_id)
            self.assertEqual((record["agent"], record["principal"]), ("Ext Agent", self.agent))
            self.assertEqual(self.rest("decision_wait", {"id": decision_id, "timeout_seconds": 0}, self.auth)[1]["status"], "pending")

    def test_a_decision_of_the_agent_opens_no_file_of_the_host_and_its_tool_offers_none(self):
        options = [{**OPTIONS[0], "pictures": [{"path": str(self.council / "pages" / "none.png"), "text": "A guess"}]}, *OPTIONS[1:]]
        status, said = self.rest("decision_request", {"question": "Which one?", "options": options, "recommended": ""}, self.auth)
        self.assertEqual(status, 400, said)
        self.assertNotIn("No such file", json.dumps(said))
        offered = {entry["name"]: entry for entry in self.httpd.hub.principal_tools()}["decision_request"]["inputSchema"]["properties"]["options"]["items"]["properties"]
        self.assertNotIn("pictures", offered)
        self.assertIn("label", offered)

    def test_a_mayday_of_a_principal_is_stored_but_never_sets_radio_silence(self):
        silence = self.council / "radio-silence.json"
        quiet = mock.patch.dict(os.environ, {skill_scripts.CONFIG_ENV: str(self.state / "no-notify.json")})
        quiet.start()
        self.addCleanup(quiet.stop)
        self.access(self.agent, self.agent_key, (["post", "newsletter"], ["post", "newsletter", "mayday"]), {}, False)
        self.assertEqual(self.rest("radio_post", {"class": "mayday", "text": "disk full"}, self.auth)[0], 200)
        self.assertEqual([(row["from"], row["class"]) for row in self.news()], [("Ext Agent", "mayday")])
        self.assertFalse(silence.exists())
        plain = self.httpd.hub.scripts.run(skill_scripts.RADIO, ["send", "mayday", "--session", "Stage", "--", "control: a plain mayday silences"])
        self.assertEqual(plain["code"], 0, plain)
        self.assertTrue(silence.exists())

    def test_the_radio_refuses_a_forbidden_post_whoever_sends_it(self):
        self.assertEqual(self.rest("radio_post", {"class": "broadcast", "text": "through the hub"}, self.auth)[0], 403)
        direct = self.httpd.hub.scripts.run(skill_scripts.RADIO, ["send", "broadcast", "--session", self.agent, "--principal", self.agent, "--", "around the hub"])
        self.assertEqual(direct["code"], 2, direct)
        self.access(self.agent, self.agent_key, (["post", "newsletter"], ["post"]), {}, False)
        revoked = self.httpd.hub.scripts.run(skill_scripts.RADIO, ["post", "--session", self.agent, "--principal", self.agent, "--", "newsletter after the revocation"])
        self.assertEqual(revoked["code"], 2, revoked)
        self.assertEqual(self.news(), [])

    def test_the_hub_and_the_radio_hold_the_principals_name_for_the_same_claims(self):
        office = self.council / "work" / "live"
        office.mkdir(parents=True)
        held = []
        acl = self.httpd.hub.radio_acl()
        for name in ("EXT AGENT", "Ext-Agent", "Ext Agent session", "Ext Agent (x)", "Ext Agent (x) session", "Ext Agent 2", "Stage"):
            (office / "claim.json").write_text(json.dumps({"office": "work/live", "session": "live", "runtime": "claude", "name": name, "since": "2026-12-09T08:00:00+00:00", "beat": time.time(), "work": "x"}), encoding="utf-8")
            hub = bool(self.httpd.hub.hold(acl, self.agent, "Ext Agent", self.httpd.hub.live_claims(acl)))
            radio = self.httpd.hub.scripts.run(skill_scripts.RADIO, ["post", "--session", self.agent, "--principal", self.agent, "--", f"under the claim {name}"])
            held.append(hub)
            with self.subTest(name=name):
                self.assertEqual(radio["code"], 2 if hub else 0, radio)
        self.assertEqual(set(held), {True, False})

    def test_a_revoked_token_closes_the_radio_to_the_principal(self):
        allowed = self.httpd.hub.scripts.run(skill_scripts.RADIO, ["post", "--session", self.agent, "--principal", self.agent, "--", "before the revocation"])
        self.assertEqual(allowed["code"], 0, allowed)
        status, body = self.sheet_signed("/api/externals/token", {"principal": self.agent, "token": ""})
        self.assertEqual(status, 200, body)
        revoked = self.httpd.hub.scripts.run(skill_scripts.RADIO, ["post", "--session", self.agent, "--principal", self.agent, "--", "after the revocation"])
        self.assertEqual(revoked["code"], 2, revoked)
        self.assertEqual([row["text"] for row in self.news()], ["before the revocation"])


if __name__ == "__main__":
    unittest.main()
