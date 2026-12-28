from __future__ import annotations

import dataclasses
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
from kvb_orchestrator import oidc
from oidc_fake import CLIENT_ID, FakeIssuer

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-228-shots")))
SIGNED_IN = """(async () => {@HELPERS@
  const chip = await until(() => { const node = document.getElementById("sso-user"); return node && !node.hidden ? node : null; }, 15000);
  return {path: window.location.pathname, host: window.location.host, chip: text(chip), signOut: Boolean(chip && chip.querySelector('button[aria-label="Sign out"]'))};
})()"""
BADGE = """(async () => {@HELPERS@
  const badge = await until(() => { const node = document.getElementById("signing-badge"); return node && !node.hidden ? node : null; }, 15000);
  const found = {shown: Boolean(badge), text: text(badge), inHeader: Boolean(badge && badge.closest("header.top"))};
  if (badge) {
    badge.querySelector("button").click();
    found.cleared = Boolean(await until(() => document.getElementById("signing-badge").hidden, 15000));
  }
  return found;
})()"""


def enforce_sso(case: base.OrchestratorE2ECase) -> None:
    """Args:
        case: a started hub case; its hub binds browsers to SSO against a
            fake provider afterwards, the operator mapped as Kevin, and
            case.local names the hub at localhost, where the login starts.
    """
    case.fake = FakeIssuer().start()
    case.addCleanup(case.fake.stop)
    case.httpd.hub = dataclasses.replace(case.httpd.hub, sso_loopback=True)
    hub = case.httpd.hub
    case.signer = case.pin()
    wanted = {**hub.settings.get(), "sso": {"issuer": case.fake.issuer, "client_id": CLIENT_ID, "scopes": ["openid"]}, "base": hub.settings.get()}
    proof = case.signer.proof(hub.sign_settings(json.dumps(wanted).encode())["payload"], case.origin)
    hub.save_settings(json.dumps({**wanted, "proof": proof}).encode())
    record = hub.humans.add({"name": "Kevin", "github": "kevin", "openproject": "", "matrix": "", "proof": None, "created_ts": time.time(), "scope": "internal", "roles": ["operator"]})
    mapping = {"action": "assign", "identity": "sso", "value": oidc.identity_of(case.fake.issuer, case.fake.subject), "person": record["id"]}
    proof = case.signer.proof(hub.sign_identity(json.dumps(mapping).encode())["payload"], case.origin)
    hub.confirm_identity(json.dumps({**mapping, "proof": proof}).encode())
    case.local = f"http://localhost:{case.port}/"


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestSsoLogin(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        enforce_sso(self)

    def probe(self, script: str) -> str:
        return script.replace("@HELPERS@", base.HELPERS)

    def switch_off(self) -> None:
        hub = self.httpd.hub
        payload = hub.sign_signing(json.dumps({"passkey": "off"}).encode())["payload"]
        proof = self.signer.proof(payload, self.origin)
        self.assertEqual(hub.change_signing(json.dumps({"passkey": "off", "proof": proof}).encode())["passkey"], "off")

    def test_chromium_signs_in_through_the_fake_provider_and_lands_on_the_hub(self):
        steps = [{"width": 1366, "height": 768, "url": self.local, "until": ["the header of the hub with the signed-in operator", "document.getElementById('sso-user') && !document.getElementById('sso-user').hidden"], "probe": self.probe(SIGNED_IN), "shot": str(OUT / "chromium-1366-signed-in.png")}]
        data = self.drive(steps, None)
        (OUT / "chromium-sso-login.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        [found] = data["results"]
        self.assertEqual((found["host"], found["path"]), (f"localhost:{self.port}", "/"), found)
        self.assertIn("Kevin", found["chip"])
        self.assertTrue(found["signOut"], found)
        self.assertTrue(any(row["kind"] == "sso.login" for row in self.httpd.hub.audit.rows()))

    def test_chromium_shows_the_header_badge_after_a_signed_switch_off_and_clears_it_on_click(self):
        self.switch_off()
        steps = [{"width": 390, "height": 844, "url": self.local, "until": ["the badge of the switched-off passkey", "document.getElementById('signing-badge') && !document.getElementById('signing-badge').hidden"], "probe": self.probe(BADGE), "shot": str(OUT / "chromium-390-badge.png")}]
        data = self.drive(steps, None)
        (OUT / "chromium-sso-badge.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        [found] = data["results"]
        self.assertTrue(found["shown"], found)
        self.assertTrue(found["inHeader"], found)
        self.assertIn("Passkey off", found["text"])
        self.assertNotIn("no effect", found["text"])
        self.assertTrue(found["cleared"], found)
        self.assertEqual(self.httpd.hub.signing_state()["passkey"], "on")


if __name__ == "__main__":
    unittest.main()
