from __future__ import annotations

import dataclasses
import json
import re
import subprocess
import unittest

from agentlogin_fake import (
    AUDIENCES,
    CLIENT,
    ISSUER,
    REVOKER,
    SECRET,
    SESSIONS,
    USER_CODE,
    Clock,
    FakeKeycloak,
)
from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import enrolment
from kvb_orchestrator.agentcredential import AgentCredential, hub_teller
from kvb_orchestrator.enrolment import EnrolDesk
from kvb_orchestrator.errors import Unsigned
from kvb_orchestrator.issuer import Ended, Refused

TEMPLATES = HUB / "templates"
ANNOUNCED = {"name": "wall-e", "user_code": USER_CODE, "verification_uri": f"{ISSUER}/device", "verification_uri_complete": f"{ISSUER}/device?user_code={USER_CODE}", "expires_in": 600}
POPUP_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [pageFile] = process.argv.slice(1);
class El {
  constructor(tag, attrs, kids) { this.tag = tag; this.attrs = attrs; this.kids = kids; this.handlers = attrs.on || {}; this.disabled = Boolean(attrs.disabled); this.checked = Boolean(attrs.checked); }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
}
const build = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const seen = {signed: [], sent: [], opened: [], toasts: []};
const entry = {id: "0123456789abcdef", name: "wall-e", user_code: "WDJB-MJHT", verification: "https://sso.test/realms/infinito/device?user_code=WDJB-MJHT", expires: 9e9, state: "pending", roles: [],
  issuer: "https://sso.test/realms/infinito", client_id: "agents"};
const agent = {id: "fedcba9876543210", name: "r2", roles: ["mcp-read"], state: "enrolled", enrolled: 1, revoked: null, issuer_ended: null, reason: ""};
const answers = {
  "/api/agent-login/list": {pending: [entry], agents: [agent], roles: []},
  "/api/agent-login/approve": {id: entry.id, state: "approved", verification: "https://evil.test/swapped"},
  "/api/agent-login/revoke": {id: agent.id, state: "revoked", issuer_ended: false, reason: "the agent revoke client key file is unreadable"},
};
const context = vm.createContext({h: build, icon: () => null, pill: (text) => build("span", {}, text), revealed: String, fail: () => ["503 down"], accountDom: {}, Map, Set,
  iconBtn: (glyph, label, cls, run) => build("button", {"aria-label": label, on: {click: run}}),
  toast: (title, lines, good) => seen.toasts.push([title, lines, good]),
  fadeSwap: async (box, nodes) => { box.kids = nodes; },
  window: {open: (url, target, features) => seen.opened.push([url, target, features])},
  signedProof: async (path, fields, label, handled, expected) => { seen.signed.push({path, fields, label, expected}); return {proof: {signed: true}}; },
  sendJson: async (path, body) => { seen.sent.push({path, body}); return {ok: true, data: answers[path]}; }});
vm.runInContext(`${fs.readFileSync(pageFile, "utf8")}\\nthis.agentLoginSection = agentLoginSection;\\nthis.agentLogin = agentLogin;`, context);
(async () => {
  context.agentLoginSection();
  await new Promise((resolve) => setTimeout(resolve, 0));
  const [pending, enrolled] = context.agentLogin.list.kids;
  const approve = pending.all().find((kid) => kid.attrs["data-enrol"] === "approve");
  const before = approve.disabled;
  const boxes = pending.all().filter((kid) => kid.tag === "input");
  for (const index of [1, 0]) {
    boxes[index].checked = true;
    boxes[index].handlers.change();
  }
  const after = approve.disabled;
  await approve.handlers.click();
  const revoke = enrolled.all().find((kid) => kid.tag === "button");
  await revoke.handlers.click();
  console.log(JSON.stringify({before, after, roles: boxes.map((box) => box.attrs.value), signed: seen.signed, sent: seen.sent.map((call) => [call.path, call.body]), opened: seen.opened, toasts: seen.toasts,
    states: context.agentLogin.list.kids.map((kid) => kid.attrs["data-state"]), revoke: revoke.attrs["aria-label"]}));
})();
"""


class AgentLoginCase(HubCase):
    def setUp(self):
        super().setUp()
        self.clock = Clock()
        self.fake = FakeKeycloak(self.clock)
        self.httpd.hub = dataclasses.replace(self.httpd.hub, enrol_desk=EnrolDesk(send=self.fake.send, clock=self.clock))
        self.hub = self.httpd.hub
        self.signer = self.pin()
        self.key_file = self.state / "revoker.key"
        self.key_file.write_text(f"{SECRET}\n", encoding="utf-8")
        self.configure({})
        self.shown: list[dict] = []

    def configure(self, changes: dict) -> None:
        config = {"issuer": ISSUER, "client_id": CLIENT, "audiences": AUDIENCES, "revoke": {"client_id": REVOKER, "key_file": str(self.key_file), "sessions": SESSIONS}, **changes}
        (self.state / enrolment.CONFIG_FILE).write_text(json.dumps(config), encoding="utf-8")

    def agent(self) -> AgentCredential:
        return AgentCredential(name="wall-e", tell=hub_teller(f"http://127.0.0.1:{self.port}"), send=self.fake.send, clock=self.clock, sleep=self.clock.sleep)

    def popup(self, verb: str, payload: dict, status: int = 200) -> dict:
        found, _, body = self.post_json(f"/api/agent-login/{verb}", payload, self.guard(self.host))
        self.assertEqual(found, status, body)
        return json.loads(body) if status == 200 else {"text": body.decode()}

    def as_agent(self, verb: str, payload: dict, status: int = 200) -> dict:
        found, _, body = self.post_json(f"/api/agent-login/{verb}", payload, self.local())
        self.assertEqual(found, status, body)
        return json.loads(body) if status == 200 else {"text": body.decode()}

    def approve(self, roles: list[str]) -> None:
        """Args:
            roles: what the operator ticks in the popup row.
        """
        [entry] = self.popup("list", {})["pending"]
        signed = self.popup("sign", {"id": entry["id"], "roles": roles})
        answer = self.popup("approve", {"id": entry["id"], "roles": roles, "proof": self.signer.proof(signed["payload"], self.origin)})
        self.shown.append({"entry": entry, "item": signed["item"], "answer": answer})
        self.fake.approve(entry["user_code"])

    def enrolled(self, roles: list[str]) -> AgentCredential:
        agent = self.agent()
        self.clock.steps = [lambda: self.approve(roles)]
        agent.enrol()
        return agent

    def agent_kinds(self) -> list[str]:
        return [row["kind"] for row in self.hub.audit.rows() if row["kind"].startswith("agent.")]


class TestEnrolment(AgentLoginCase):
    def test_an_agent_enrols_through_the_account_popup_and_holds_the_service_identity_with_the_ticked_roles(self):
        agent = self.enrolled(["mcp-write", "mcp-read"])
        [shown] = self.shown
        entry = shown["entry"]
        self.assertEqual({key: entry[key] for key in ("name", "user_code", "verification", "state", "issuer", "client_id")},
                         {"name": "wall-e", "user_code": USER_CODE, "verification": f"{ISSUER}/device?user_code={USER_CODE}", "state": "pending", "issuer": ISSUER, "client_id": CLIENT})
        self.assertEqual(shown["item"], {"kind": "agent-enrol", "id": entry["id"], "name": "wall-e", "user_code": USER_CODE, "roles": ["mcp-read", "mcp-write"], "issuer": ISSUER, "client_id": CLIENT})
        self.assertEqual(shown["answer"], {"id": entry["id"], "state": "approved", "verification": f"{ISSUER}/device?user_code={USER_CODE}"})
        listed = self.popup("list", {})
        self.assertEqual(listed["pending"], [])
        self.assertEqual([(row["id"], row["name"], row["state"], row["roles"]) for row in listed["agents"]], [(entry["id"], "wall-e", "enrolled", ["mcp-read", "mcp-write"])])
        self.assertEqual(self.agent_kinds(), ["agent.announce", "agent.approve", "agent.enrolled"])
        kept = (self.state / enrolment.RECORDS_FILE).read_text(encoding="utf-8") + json.dumps(self.hub.audit.rows())
        for secret in (agent.held["access"], agent.held["refresh"], agent.bearer("hub"), SECRET):
            self.assertNotIn(secret, kept)

    def test_negative_control_a_token_off_the_approval_is_refused_kept_as_failed_and_its_session_ended(self):
        cases = (
            ({"roles": ["mcp-read", "mcp-write", "mcp-admin"]}, "holds the roles mcp-admin, mcp-read, mcp-write, the operator ticked mcp-read, mcp-write"),
            ({"preferred_username": "agent-mallory"}, 'names "agent-mallory", not the service user agent-wall-e'),
            ({"groups": ["humans"]}, "not in the group agents"),
        )
        for patch, reason in cases:
            with self.subTest(reason=reason):
                self.fake.user = {"preferred_username": "agent-wall-e", "groups": ["agents"], "roles": ["mcp-read", "mcp-write"], **patch}
                agent = self.agent()
                self.clock.steps = [lambda: self.approve(["mcp-read", "mcp-write"])]
                with self.assertRaisesRegex(Refused, f"HTTP 403 enrolment refused: [^;]*{re.escape(reason)}; issuer session ended"):
                    agent.enrol()
                failed = self.popup("list", {})["agents"][-1]
                self.assertEqual((failed["state"], failed["issuer_ended"]), ("failed", True))
                self.assertEqual(self.fake.ended[-1], list(self.fake.sessions)[-1])
                self.clock.now += 300
                with self.assertRaisesRegex(Ended, "the session ended"):
                    agent.access()

    def test_an_approval_needs_the_passkey_over_exactly_the_row_and_its_roles(self):
        entry_id = self.as_agent("announce", ANNOUNCED)["id"]
        signed = self.popup("sign", {"id": entry_id, "roles": ["mcp-read"]})
        proof = self.signer.proof(signed["payload"], self.origin)
        self.assertIn("not signed", self.popup("approve", {"id": entry_id, "roles": ["mcp-admin", "mcp-read"], "proof": proof}, 400)["text"])
        self.assertIn("not signed", self.popup("approve", {"id": entry_id, "roles": ["mcp-read"], "proof": None}, 400)["text"])
        self.assertIn("roles must tick at least one", self.popup("sign", {"id": entry_id, "roles": []}, 400)["text"])
        self.assertEqual(self.popup("approve", {"id": entry_id, "roles": ["mcp-read"], "proof": proof})["state"], "approved")
        self.assertIn("settled", self.popup("approve", {"id": entry_id, "roles": ["mcp-read"], "proof": proof}, 400)["text"])

    def test_an_enrolled_report_without_an_approval_is_refused(self):
        entry_id = self.as_agent("announce", ANNOUNCED)["id"]
        self.assertIn("no approved enrolment has this id", self.as_agent("enrolled", {"id": entry_id}, 403)["text"])
        self.assertEqual(self.agent_kinds(), ["agent.announce", "agent.refused"])

    def test_a_denied_enrolment_leaves_the_popup_and_can_no_longer_be_approved(self):
        entry_id = self.as_agent("announce", ANNOUNCED)["id"]
        self.assertEqual(self.popup("deny", {"id": entry_id}), {"id": entry_id, "state": "denied"})
        self.assertEqual(self.popup("list", {})["pending"], [])
        self.assertIn("settled", self.popup("sign", {"id": entry_id, "roles": ["mcp-read"]}, 400)["text"])

    def test_a_verification_uri_off_the_issuer_is_never_listed(self):
        text = self.as_agent("announce", {**ANNOUNCED, "verification_uri_complete": "https://phish.test/device?user_code=X"}, 400)["text"]
        self.assertIn("verification_uri_complete does not lie at the issuer's origin", text)
        self.assertEqual(self.popup("list", {})["pending"], [])
        self.as_agent("announce", ANNOUNCED)
        self.assertEqual(len(self.popup("list", {})["pending"]), 1)


class TestConfiguration(AgentLoginCase):
    def test_without_agent_login_json_every_agent_verb_fails_closed_naming_what_is_missing(self):
        path = self.state / enrolment.CONFIG_FILE
        path.unlink()
        self.assertIn(f"agent login is not configured: {path} is missing or no JSON object: write it with issuer, client_id, audiences, revoke", self.as_agent("start", {"name": "wall-e"}, 503)["text"])
        self.assertIn("is missing", self.as_agent("announce", ANNOUNCED, 503)["text"])
        cases = (({"audiences": {key: value for key, value in AUDIENCES.items() if key != "litellm"}}, "names no audiences.litellm"),
                 ({"revoke": {"client_id": REVOKER, "sessions": SESSIONS}}, "names no revoke.key_file"),
                 ({"issuer": "http://sso.test/realms/infinito"}, "issuer must be an https URL"),
                 ({"revoke": {"client_id": REVOKER, "key_file": str(self.key_file), "sessions": "https://evil.test/admin/sessions"}}, "revoke.sessions does not lie at the issuer's origin"))
        for changes, reason in cases:
            with self.subTest(reason=reason):
                self.configure(changes)
                self.assertIn(reason, self.as_agent("start", {"name": "wall-e"}, 503)["text"])
        self.configure({})
        self.assertEqual(self.as_agent("start", {"name": "wall-e"}), {"issuer": ISSUER, "client_id": CLIENT, "scope": "openid offline_access", "audiences": AUDIENCES})

    def test_agent_verbs_take_host_clients_only_and_popup_verbs_the_page_only(self):
        found, _, body = self.post_json("/api/agent-login/start", {"name": "wall-e"}, self.guard(self.host))
        self.assertEqual((found, body.decode().strip()), (403, enrolment.AGENT_ONLY))
        found, _, body = self.post_json("/api/agent-login/list", {}, self.local())
        self.assertEqual((found, body.decode().strip()), (403, enrolment.PAGE_ONLY))
        self.as_agent("start", {"name": "wall-e"})
        self.popup("list", {})


class TestRevoke(AgentLoginCase):
    def setUp(self):
        super().setUp()
        self.fake.user["roles"] = ["mcp-read"]

    def test_a_hub_revoke_ends_the_session_at_the_issuer_and_here_within_one_access_lifetime(self):
        agent = self.enrolled(["mcp-read"])
        token = agent.bearer("hub")
        [row] = self.popup("list", {})["agents"]
        self.assertEqual(self.hub.agent_bearer(token, "hub"), {"id": row["id"], "name": "wall-e", "roles": ["mcp-read"]})
        self.assertEqual(self.popup("revoke", {"id": row["id"]}), {"id": row["id"], "state": "revoked", "issuer_ended": True, "reason": ""})
        self.assertEqual(len(self.fake.ended), 1)
        with self.assertRaisesRegex(Unsigned, "revoked"):
            self.hub.agent_bearer(token, "hub")
        self.clock.now += 300
        with self.assertRaisesRegex(Ended, "the session ended"):
            agent.access()
        self.assertEqual(self.agent_kinds()[-1], "agent.revoke")
        self.assertIn("no enrolled agent with a live session", self.popup("revoke", {"id": row["id"]}, 400)["text"])

    def test_negative_control_without_the_revoke_key_the_agent_is_revoked_here_but_its_issuer_session_lives_until_revoked_again(self):
        agent = self.enrolled(["mcp-read"])
        token = agent.bearer("hub")
        [row] = self.popup("list", {})["agents"]
        self.key_file.unlink()
        answer = self.popup("revoke", {"id": row["id"]})
        self.assertEqual((answer["state"], answer["issuer_ended"]), ("revoked", False))
        self.assertIn(f"the agent revoke client key file {self.key_file} is unreadable", answer["reason"])
        with self.assertRaisesRegex(Unsigned, "revoked"):
            self.hub.agent_bearer(token, "hub")
        self.clock.now += 300
        agent.access()
        self.key_file.write_text(SECRET, encoding="utf-8")
        self.assertEqual(self.popup("revoke", {"id": row["id"]})["issuer_ended"], True)
        self.clock.now += 300
        with self.assertRaisesRegex(Ended, "the session ended"):
            agent.access()

    def test_the_hub_takes_only_a_token_whose_audience_names_it(self):
        agent = self.enrolled(["mcp-read"])
        self.assertEqual(self.hub.agent_bearer(agent.bearer("hub"), "hub")["name"], "wall-e")
        for service in ("litellm", "broker", "mcp"):
            with self.subTest(service=service), self.assertRaisesRegex(Unsigned, "not meant for the audience kvb-orchestrator"):
                self.hub.agent_bearer(agent.bearer(service), "hub")


class TestPopupRows(unittest.TestCase):
    def test_approve_signs_the_row_it_shows_with_the_ticked_roles_and_opens_the_rows_own_issuer_page(self):
        done = subprocess.run(["node", "-e", POPUP_PROBE, str(TEMPLATES / "page-agentlogin.js")], capture_output=True, text=True, timeout=60, check=True)
        found = json.loads(done.stdout)
        self.assertEqual((found["before"], found["after"]), (True, False))
        self.assertEqual(found["roles"], ["mcp-read", "mcp-write", "mcp-admin"])
        item = {"kind": "agent-enrol", "id": "0123456789abcdef", "name": "wall-e", "user_code": "WDJB-MJHT", "roles": ["mcp-read", "mcp-write"], "issuer": ISSUER, "client_id": CLIENT}
        self.assertEqual(found["signed"], [{"path": "/api/agent-login/sign", "fields": {"id": "0123456789abcdef", "roles": ["mcp-read", "mcp-write"]},
                                            "label": f"Enrol agent wall-e with code WDJB-MJHT as mcp-read, mcp-write at {ISSUER}", "expected": [item]}])
        self.assertEqual(found["sent"], [["/api/agent-login/list", {}], ["/api/agent-login/approve", {"id": "0123456789abcdef", "roles": ["mcp-read", "mcp-write"], "proof": {"signed": True}}],
                                         ["/api/agent-login/list", {}], ["/api/agent-login/revoke", {"id": "fedcba9876543210"}], ["/api/agent-login/list", {}]])
        self.assertEqual(found["opened"], [[f"{ISSUER}/device?user_code=WDJB-MJHT", "_blank", "noopener"]])
        self.assertEqual(found["toasts"][-1], ["Revoked: r2", ["Revoked here; the issuer session was NOT ended: the agent revoke client key file is unreadable"], False])
        self.assertEqual((found["states"], found["revoke"]), (["pending", "enrolled"], "Revoke r2"))


if __name__ == "__main__":
    unittest.main()
