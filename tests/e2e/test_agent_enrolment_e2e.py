from __future__ import annotations

import dataclasses
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from agentlogin_fake import (
    AUDIENCES,
    CLIENT,
    ISSUER,
    REVOKER,
    SECRET,
    SESSIONS,
    USER_CODE,
    FakeKeycloak,
)
from kvb_orchestrator import enrolment
from kvb_orchestrator.agentcredential import AgentCredential, hub_teller
from kvb_orchestrator.enrolment import EnrolDesk

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-315-shots")))
APPROVE = """(async () => {@HELPERS@
  const probe = {polls: [], opened: []};
  window.enrolProbe = probe;
  const realInterval = window.setInterval;
  window.setInterval = (callback, delay, ...rest) => {
    if (delay === Connections.POLL) {
      probe.polls.push(callback);
    }
    return realInterval(callback, delay, ...rest);
  };
  window.open = (url, target, features) => {
    probe.opened.push([url, target, features]);
    return null;
  };
  document.getElementById("operator-avatar").click();
  const row = await until(() => document.querySelector('#popup .agent-logins [data-state="pending"]'), 8000);
  if (!row) {
    return {error: "no pending agent in the account popup"};
  }
  const shown = {name: text(row.querySelector("strong")), code: text(row.querySelector(".agent-code"))};
  const approve = row.querySelector('[data-enrol="approve"]');
  const before = approve.disabled;
  for (const role of ["mcp-read", "mcp-write"]) {
    row.querySelector(`[data-role="${role}"] input`).click();
  }
  const after = approve.disabled;
  approve.click();
  let enrolled = null;
  const end = Date.now() + 20000;
  while (!enrolled && Date.now() < end) {
    await sleep(500);
    if (probe.polls.length) {
      await probe.polls[probe.polls.length - 1]();
    }
    enrolled = await until(() => document.querySelector('#popup .agent-logins [data-state="enrolled"]'), 400);
  }
  const roles = enrolled ? all("[data-role]", enrolled).map((node) => node.dataset.role) : [];
  return {shown, before, after, opened: probe.opened, enrolled: Boolean(enrolled), roles};
})()"""
REVOKE = """(async () => {@HELPERS@
  const row = document.querySelector('#popup .agent-logins [data-state="enrolled"]');
  if (!row) {
    return {error: "no enrolled agent"};
  }
  row.querySelector('button[aria-label^="Revoke"]').click();
  const revoked = await until(() => document.querySelector('#popup .agent-logins [data-state="revoked"][data-issuer-ended="true"]'), 8000);
  return {revoked: Boolean(revoked), button: Boolean(revoked && revoked.querySelector("button"))};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentEnrolment(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.fake = FakeKeycloak(time.time)
        self.httpd.hub = dataclasses.replace(self.httpd.hub, enrol_desk=EnrolDesk(send=self.fake.send, clock=time.time))
        key_file = self.state / "revoker.key"
        key_file.write_text(SECRET, encoding="utf-8")
        config = {"issuer": ISSUER, "client_id": CLIENT, "audiences": AUDIENCES, "revoke": {"client_id": REVOKER, "key_file": str(key_file), "sessions": SESSIONS}}
        (self.state / enrolment.CONFIG_FILE).write_text(json.dumps(config), encoding="utf-8")
        self.outcome: dict = {}
        self.agent = AgentCredential(name="wall-e", tell=hub_teller(f"http://127.0.0.1:{self.port}"), send=self.fake.send, clock=time.time, sleep=lambda _seconds: time.sleep(0.2))
        self.worker = threading.Thread(target=self.enrol, daemon=True)
        self.worker.start()
        self.addCleanup(self.worker.join, 30)
        self.beside(self.issuer_tab)

    def enrol(self) -> None:
        try:
            self.outcome["answer"] = self.agent.enrol()
        except Exception as error:  # noqa: BLE001
            self.outcome["error"] = str(error)

    def issuer_tab(self) -> None:
        if any(entry["state"] == "approved" for entry in self.httpd.hub.enrol_desk.live().values()):
            self.fake.approve(USER_CODE)

    def test_chromium_approves_a_pending_agent_with_the_passkey_and_revokes_it(self):
        steps = [
            {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": APPROVE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-agent-enrolled.png")},
            {"width": 1366, "height": 768, "wait": 100, "probe": REVOKE.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-agent-revoked.png")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-agent-enrolment.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        approved, revoked = data["results"]
        self.assertNotIn("error", approved, approved)
        self.assertEqual(approved["shown"], {"name": "wall-e", "code": USER_CODE})
        self.assertEqual((approved["before"], approved["after"], approved["enrolled"]), (True, False, True), approved)
        self.assertEqual(approved["opened"], [[f"{ISSUER}/device?user_code={USER_CODE}", "_blank", "noopener"]])
        self.assertEqual(approved["roles"], ["mcp-read", "mcp-write"])
        self.worker.join(30)
        self.assertEqual(self.outcome.get("answer", {}).get("state"), "enrolled", self.outcome)
        self.assertEqual(revoked, {"revoked": True, "button": False}, revoked)
        self.assertEqual(len(self.fake.ended), 1)


if __name__ == "__main__":
    unittest.main()
