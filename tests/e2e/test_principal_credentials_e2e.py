from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import mcp_proxy
from kvb_orchestrator import people

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-227-shots")))
ROOM = "!alpha:matrix.example"
GRANT = """(async () => {@HELPERS@
  const node = () => document.querySelector('#main [data-pick="person:@ALICE@"]');
  if (!(await until(node, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  node().dispatchEvent(new MouseEvent("click", {bubbles: true}));
  const sheet = await until(() => document.querySelector(".principal-creds-sheet"), 8000);
  if (!sheet) {
    return {error: "no principal sheet"};
  }
  sheet.open = true;
  sheet.dispatchEvent(new Event("toggle"));
  const form = await until(() => document.querySelector(".principal-grant-form"), 8000);
  form.querySelector('select[name="service"]').value = "matrix";
  form.querySelector('input[name="target"]').value = "@ROOM@";
  form.requestSubmit();
  const row = await until(() => document.querySelector('.principal-grants [data-grant="matrix:@ROOM@"]'), 15000);
  const granted = Boolean(row);
  const token = document.querySelector('.principal-credential-form input[name="token"]');
  const found = {granted, tokenType: token ? token.type : null, tokenHistory: token ? token.dataset.noHistory || null : null,
    credential: text(document.querySelector('.principal-credentials [data-service="matrix"]'))};
  if (row) {
    row.querySelector('button[aria-label="Revoke grant"]').click();
    found.revoked = Boolean(await until(() => !document.querySelector('.principal-grants [data-grant="matrix:@ROOM@"]'), 15000));
  }
  found.grantsText = text(document.querySelector(".principal-grants"));
  return found;
})()"""
BANNER = """(async () => {@HELPERS@
  const banner = await until(() => { const node = document.getElementById("signing-off"); return node && !node.hidden ? node : null; }, 8000);
  const found = {shown: Boolean(banner), text: text(banner)};
  if (banner) {
    banner.querySelector("button").click();
    found.cleared = Boolean(await until(() => document.getElementById("signing-off").hidden, 15000));
  }
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestPrincipalCredentials(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        hub = self.httpd.hub
        self.alice = hub.humans.add({"name": "Alice", "github": "alice", "openproject": "", "matrix": "", "proof": None, "created_ts": time.time(), "scope": "internal", "roles": ["agent"]})["id"]
        hub.humans.keep_credential(people.CredentialState(self.alice, "matrix", "https://matrix.example", "stored", "", time.time()))
        self.session = hub.principal_desk.open_session(time.time(), mcp_proxy.public_text(self.mcp_signer("Skills")))
        bind = hub.principal_desk.ask(self.session, "Skills", self.alice, time.time())
        hub.principal_desk.bind(bind["id"], time.time())

    def act(self) -> dict:
        status, _, body = self.post_mcp({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "principal_act", "arguments": {
            "principal": self.alice, "service": "matrix", "action": "send", "target": ROOM, "text": "hello"}}}, {"Mcp-Session-Id": self.session})
        self.assertEqual(status, 200, body)
        return json.loads(body)["result"]

    def probe(self, script: str) -> str:
        return script.replace("@HELPERS@", base.HELPERS).replace("@ALICE@", self.alice).replace("@ROOM@", ROOM)

    def test_chromium_grants_one_room_revokes_it_and_the_next_send_is_refused_with_its_reason(self):
        local = f"http://localhost:{self.port}/"
        steps = [{"width": 1366, "height": 768, "url": f"{local}?grant#agents/orbit", "wait": 1500, "probe": self.probe(GRANT), "shot": str(OUT / "chromium-1366-grant.png")}]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-principal-credentials.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        [found] = data["results"]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["granted"], found)
        self.assertTrue(found["revoked"], found)
        self.assertEqual((found["tokenType"], found["tokenHistory"]), ("password", "password"))
        self.assertIn("Stored in the Secret Service", found["credential"])
        refused = self.act()
        self.assertTrue(refused["isError"])
        self.assertIn(f"holds no grant for Matrix {ROOM}", refused["content"][0]["text"])

    def test_chromium_shows_the_warning_while_passkey_signing_is_off_and_switches_it_on_without_a_signature(self):
        authenticator = self.authenticator()
        status, _, body = self.post_json("/api/signing/sign", {"passkey": "off"}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        proof = self.pin().proof(json.loads(body)["payload"], self.origin)
        self.assertEqual(self.post_json("/api/signing", {"passkey": "off", "proof": proof}, self.guard(self.host))[0], 200)
        local = f"http://localhost:{self.port}/"
        steps = [{"width": 390, "height": 844, "url": f"{local}?banner#home", "wait": 1500, "probe": self.probe(BANNER), "shot": str(OUT / "chromium-390-signing-off.png")}]
        data = self.drive(steps, authenticator)
        [found] = data["results"]
        self.assertTrue(found["shown"], found)
        self.assertIn("Passkey signing is off", found["text"])
        self.assertTrue(found["cleared"], found)
        self.assertEqual(self.snapshot()["signing"]["passkey"], "on")


if __name__ == "__main__":
    unittest.main()
