from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import tempfile

import harbour_kit
import hub_e2e_kit as base
import test_home_dashboard_e2e as dash
from hub_support import PRESENT, REPO_ROOT, b64
from kvb_orchestrator import skill_scripts
from kvb_orchestrator.humans import NODE
from test_hub_external_agents import ExternalCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-318-external-shots")))
ALLOWED = "allowed newsletter of the agent"
FORBIDDEN = "forbidden broadcast of the agent"
PLAIN = "plain newsletter of stage"
PAST_BROWSER = 1000
REGISTER = """(async () => {@HELPERS@
  const node = () => document.querySelector('#main [data-pick="person:@AGENT@"]');
  if (!(await until(node, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  node().dispatchEvent(new MouseEvent("click", {bubbles: true}));
  const sheet = await until(() => document.querySelector(".external-sheet"), 8000);
  if (!sheet) {
    return {error: "no access sheet"};
  }
  sheet.open = true;
  sheet.dispatchEvent(new Event("toggle"));
  const form = await until(() => document.querySelector(".external-access-form"), 8000);
  if (!form) {
    return {error: text(document.querySelector(".external-access"))};
  }
  form.querySelector('input[name="key"]').value = "@KEY@";
  for (const name of ["read:newsletter", "post:newsletter"]) {
    form.querySelector(`input[name="${name}"]`).checked = true;
  }
  form.querySelector('select[name="scope:memory"]').value = "read";
  form.requestSubmit();
  const shown = await until(() => document.querySelector(".external-fingerprint"), 15000);
  const token = document.querySelector(".external-token");
  return {fingerprint: text(shown), issued: token ? token.dataset.issued : null, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
QUIET = {"nodes": [], "presence": {}, "tasks": [], "jobs": [], "badges": {}}
GALLERY = """(async () => {@HELPERS@
  await screenShown(8000);
  const seen = () => window.harbourSeen && window.harbourSeen.entities;
  const guest = await until(() => seen() && seen().find((one) => one.kind === "guest" && (one.principals || []).includes("@NODE@")), 25000);
  const dock = seen() ? seen().find((one) => one.id === "station:guest-pier") : null;
  return {guest: guest ? {box: guest.box, actions: guest.actions || []} : null, dock: dock ? dock.box : null};
})()"""
RADIO = """(async () => {@HELPERS@
  const shown = await until(() => document.body.textContent.includes("@ALLOWED@"), 10000);
  const tab = await until(() => document.querySelector('.radio-tabs [data-tab="all"]'), 8000);
  if (tab) {
    tab.click();
  }
  const row = (words) => [...document.querySelectorAll(".radio-row")].find((item) => item.textContent.includes(words));
  await until(() => row("@ALLOWED@") && row("@PLAIN@"), 8000);
  const mark = (words) => {
    const found = row(words) ? row(words).querySelector(".radio-principal") : null;
    return found ? {label: found.getAttribute("aria-label"), tip: found.getAttribute("title")} : null;
  };
  const popupMark = async (words) => {
    const pick = row(words) ? row(words).querySelector(".radio-pick") : null;
    if (!pick) {
      return null;
    }
    pick.click();
    const box = await until(() => {
      const found = document.querySelector("#popup[open] .popup-box");
      return found && found.textContent.includes(words) ? found : null;
    }, 8000);
    return box ? Boolean(box.querySelector(".radio-principal")) : null;
  };
  const marks = {principal: mark("@ALLOWED@"), plain: mark("@PLAIN@")};
  const popup = {principal: await popupMark("@ALLOWED@"), plain: await popupMark("@PLAIN@")};
  return {allowed: Boolean(shown), forbidden: document.body.textContent.includes("@FORBIDDEN@"), ...marks, popup};
})()"""
PINS = """(async () => {
  await ViewStore.update("home.pins", () => [{kind: "person", id: "@AGENT@", w: 4, h: 3}]);
  return true;
})()"""
RING = """(async () => {@HELPERS@@HOME@
  await go("home");
  const rings = await until(() => tile("person:@AGENT@") && tile("person:@AGENT@").querySelector(".avatar-rings"), 8000);
  return {isolation: rings ? rings.dataset.isolation : null, tip: rings ? rings.dataset.tip || "" : ""};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestExternalAgents(ExternalCase):
    seed = base.OrchestratorE2ECase.seed
    subagents = base.OrchestratorE2ECase.subagents
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.seed()
        self.httpd.hub = dataclasses.replace(self.httpd.hub, scripts=skill_scripts.Scripts(skills=REPO_ROOT / "skills", council=self.council, home=self.state))

    def probe(self, template: str) -> str:
        values = {"@HELPERS@": base.HELPERS, "@HOME@": dash.HOME, "@AGENT@": self.agent, "@NODE@": f"{NODE}{self.agent}", "@KEY@": b64(self.agent_key.spki[-32:]), "@ALLOWED@": ALLOWED, "@FORBIDDEN@": FORBIDDEN, "@PLAIN@": PLAIN}
        for mark, value in values.items():
            template = template.replace(mark, value)
        return template

    def sheet_signed(self, path: str, fields: dict) -> tuple[int, bytes]:
        """Args:
            path: the sheet's endpoint, whose /sign twin returns the payload to sign.
            fields: the sheet's fields.

        Returns:
            (status, body) of the signed post; its proof counts PAST_BROWSER, past the browser's virtual passkey that
            signed the same credential before, which the hub's counter check demands.
        """
        status, _, body = self.post_json(f"{path}/sign", fields, self.guard(self.host))
        if status != 200:
            return status, body
        payload = json.loads(body)["payload"]
        proof = {"payload": payload, "assertion": self.signer.assertion(payload, self.origin, "localhost", PRESENT, PAST_BROWSER)}
        status, _, body = self.post_json(path, {**fields, "proof": proof}, self.guard(self.host))
        return status, body

    def errors(self, data: dict) -> list[str]:
        return [error for error in data["errors"] if "/favicon.ico" not in error]

    def test_chromium_registers_the_agent_with_one_signature_and_the_radio_shows_only_its_allowed_post(self):
        local = f"http://localhost:{self.port}/"
        steps = [{"width": 1366, "height": 768, "url": f"{local}?register#agents/orbit", "wait": 1500, "probe": self.probe(REGISTER), "shot": str(OUT / "chromium-1366-register.png")}]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-register.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(self.errors(data), [])
        [found] = data["results"]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["fingerprint"].replace(" ", ""), hashlib.sha256(self.agent_key.spki[-32:]).hexdigest()[:32])
        self.assertEqual((found["issued"], found["wide"]), ("false", False))
        self.assertEqual(len(self.httpd.hub.audit.item_rows(f"principal.access:{self.agent}")), 1)
        row = self.row(self.agent)
        self.assertEqual((row["radio"], row["read"], row["post"], row["scopes"]["memory"]), ("Ext Agent", ["newsletter"], ["newsletter"], "read"))
        auth = (self.agent, self.issue(self.agent), self.agent_key)
        self.assertEqual(self.rest("radio_post", {"class": "newsletter", "text": ALLOWED}, auth)[0], 200)
        self.assertEqual(self.rest("radio_post", {"class": "broadcast", "text": FORBIDDEN}, auth)[0], 403)
        direct = self.httpd.hub.scripts.run(skill_scripts.RADIO, ["send", "broadcast", "--session", self.agent, "--principal", self.agent, "--", FORBIDDEN])
        self.assertEqual(direct["code"], 2, direct)
        plain = self.httpd.hub.scripts.run(skill_scripts.RADIO, ["post", "--session", "Stage", "--", PLAIN])
        self.assertEqual(plain["code"], 0, plain)
        steps = [
            {"width": 1366, "height": 768, "url": f"{local}?radio#radio", "wait": 1500, "probe": self.probe(RADIO), "shot": str(OUT / "chromium-1366-radio.png")},
            {"width": 1366, "height": 768, "url": f"{local}?pins#stream", "wait": 900, "probe": self.probe(PINS), "shot": None},
            {"width": 1366, "height": 768, "url": f"{local}?ring#home", "wait": 1500, "probe": self.probe(RING), "shot": str(OUT / "chromium-1366-ring.png")},
        ]
        data = self.drive(steps, None)
        (OUT / "chromium-radio-ring.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(self.errors(data), [])
        radio, _, ring = data["results"]
        self.assertEqual((radio["allowed"], radio["forbidden"], radio["plain"]), (True, False, None), radio)
        self.assertTrue(radio["principal"] and radio["principal"]["label"] and radio["principal"]["tip"], radio)
        self.assertEqual(radio["popup"], {"principal": True, "plain": False}, radio)
        self.assertEqual(ring["isolation"], "external", ring)
        step = {"width": 1366, "height": 768, "url": f"{local}?gallery#harbour", "wait": 2000, "probe": self.probe(GALLERY), "shot": str(OUT / "chromium-1366-gallery.png")}
        data = self.drive([step], None, init=harbour_kit.INIT.replace("@LENS@", json.dumps(QUIET)).replace("@EXTRA@", ""))
        (OUT / "chromium-gallery.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(self.errors(data), [])
        [gallery] = data["results"]
        self.assertIsNotNone(gallery["guest"], gallery)
        guest, dock = gallery["guest"]["box"], gallery["dock"]
        self.assertTrue(dock["x"] <= guest["x"] and guest["x"] + guest["w"] <= dock["x"] + dock["w"], gallery)
        self.assertNotIn("assign", gallery["guest"]["actions"])


if __name__ == "__main__":
    unittest.main()
