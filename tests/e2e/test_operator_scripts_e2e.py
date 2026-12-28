from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator import batches
from kvb_orchestrator.skill_scripts import Scripts

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-307-operator-scripts-shots")))
WIDTHS = ((1366, 768), (390, 844))
FOLDER = "/usr/local/lib/kvb-operator-scripts"
MANIFEST = json.loads((HERE.parents[1] / "operator-scripts" / "manifest.json").read_text(encoding="utf-8"))
SHA = next(entry["sha256"] for entry in MANIFEST["scripts"] if entry["name"] == "set_epp")
INSTALLED = "operator/epp"
WAITING = "operator/epp-later"
COMMAND = f"sudo -n {FOLDER}/kvb-opscript set_epp {SHA} epp=power"
LATER = f"sudo -n {FOLDER}/kvb-opscript set_epp {'0' * 64} epp=balance_power"
MATCH = """(async () => {@HELPERS@
  await screenShown(8000);
  const front = () => document.querySelector('#main .match-card.front[data-card="operator:@TASK@"]');
  if (!(await until(front, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  return {text: text(front()), blocked: front().hasAttribute("data-blocked"), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
PICK = """(async () => {@HELPERS@
  const signs = [];
  const get = navigator.credentials.get.bind(navigator.credentials);
  navigator.credentials.get = (options) => {
    signs.push(Date.now());
    return get(options);
  };
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    if (["/api/sign", "/api/inbox/approve"].includes(String(path))) {
      posted.push([String(path), JSON.parse(init.body).items.map((item) => [item.kind, item.id, item.verb, item.params || null])]);
    }
    return send(path, init);
  };
  await screenShown(8000);
  const front = () => document.querySelector('#main .match-card.front[data-card="operator:@TASK@"]');
  if (!(await until(front, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const select = () => front() && front().querySelector('select.match-pick-select[aria-label="epp"]');
  if (!select()) {
    return {error: "no dropdown", text: text(front())};
  }
  const command = () => front().querySelector(".match-command").dataset.full;
  const options = [...select().options].map((option) => option.value);
  const before = {chosen: select().value, command: command(), tip: select().closest(".match-pick").dataset.tip || ""};
  select().value = "performance";
  select().dispatchEvent(new Event("change", {bubbles: true}));
  await until(() => front() && command().endsWith("epp=performance"), 4000);
  await rest();
  const after = {chosen: select().value, command: command()};
  const hold = document.querySelector("#main .match-actions .match-accept");
  hold.dispatchEvent(new PointerEvent("pointerdown", {button: 0, bubbles: true}));
  await dwell(1400, "Accept of a sudo card wants the button held for 1 s");
  hold.dispatchEvent(new PointerEvent("pointerup", {button: 0, bubbles: true}));
  const token = await until(() => document.querySelector("#main .match-deck-key"), 6000);
  if (token) {
    token.click();
  }
  const release = await until(() => document.querySelector("#main .match-release-card") && document.querySelector("#main .match-actions .match-release:not([disabled])"), 6000);
  if (!release) {
    return {error: "no release", options, before, after};
  }
  const shown = new Set(all("#toasts .toast"));
  release.click();
  const toast = await until(() => all("#toasts .toast").filter((node) => !shown.has(node)).map(text).find((entry) => entry.startsWith("Release")), 20000);
  await rest();
  return {options, before, after, toast, signs: signs.length, posted, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def row(command: str, params: dict) -> dict:
    return {"title": command, "workdir": "/", "description": "save power while idle", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"},
            "script": "set_epp", "params": params}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestOperatorScripts(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        installed = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (installed / "manifest.json").write_text(json.dumps(MANIFEST), encoding="utf-8")
        self.enterContext(mock.patch.dict(os.environ, {"KVB_OPERATOR_SCRIPTS": str(installed)}))
        self.write_council({"rasci.json": {INSTALLED: row(COMMAND, {"epp": "power"}), WAITING: row(LATER, {"epp": "balance_power"})}})
        self.page_url = f"http://localhost:{self.port}/"

    def cards(self) -> dict[str, dict]:
        status, _, body = self.get("/api/match")
        self.assertEqual(status, 200, body)
        return {card["id"]: card for card in json.loads(body)["cards"]}

    def test_the_installed_script_card_is_releasable_and_shows_its_params(self):
        card = self.cards()[f"operator:{INSTALLED}"]
        self.assertEqual((card["blocked"], card["script"], card["params"], card["command"]), ("", "set_epp", {"epp": "power"}, COMMAND))
        inbox = {item["id"]: item for item in self.snapshot()["inbox"]}
        self.assertTrue(inbox[INSTALLED]["runnable"])
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}-scripts#tasks/match", "probe": MATCH.replace("@HELPERS@", base.HELPERS).replace("@TASK@", INSTALLED),
                  "shot": str(OUT / f"chromium-{width}-scripts.png")} for width, height in WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-scripts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
            self.assertFalse(found["blocked"], found)
            self.assertFalse(found["wide"], found)
            self.assertIn("set_epp", found["text"])
            self.assertIn("epp=power", found["text"])

    def test_the_epp_card_offers_the_schema_values_and_one_passkey_signs_and_queues_the_picked_one(self):
        home = self.state / "home"
        home.mkdir()
        self.scripts.run = Scripts(REPO_ROOT / "skills", self.council, home).run
        enum = next(entry for entry in MANIFEST["scripts"] if entry["name"] == "set_epp")["params"]["properties"]["epp"]["enum"]
        picked = f"sudo -n {FOLDER}/kvb-opscript set_epp {SHA} epp=performance"
        step = {"width": 1366, "height": 900, "url": f"{self.page_url}?pick#tasks/match", "probe": PICK.replace("@HELPERS@", base.HELPERS).replace("@TASK@", INSTALLED), "shot": str(OUT / "chromium-1366-pick.png")}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator())
            self.settle(lambda: any(job["task"] == INSTALLED for job in self.runner_jobs()))
        (OUT / "chromium-pick.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["options"], enum, found)
        self.assertEqual((found["before"]["chosen"], found["before"]["command"]), ("power", COMMAND), found)
        self.assertTrue(found["before"]["tip"], found)
        self.assertEqual((found["after"]["chosen"], found["after"]["command"]), ("performance", picked), found)
        self.assertTrue(found["toast"].startswith("Release"), found)
        self.assertNotIn("not", found["toast"], found)
        self.assertEqual(found["signs"], 1, found)
        entry = ["operator", INSTALLED, "approve", {"epp": "performance"}]
        self.assertEqual(found["posted"], [["/api/sign", [entry]], ["/api/inbox/approve", [entry]]], found)
        self.assertFalse(found["wide"], found)
        self.assertEqual([job["command"] for job in self.runner_jobs() if job["task"] == INSTALLED], [picked])
        self.assertEqual((self.cards()[f"operator:{INSTALLED}"]["command"], self.cards()[f"operator:{INSTALLED}"]["params"]), (picked, {"epp": "performance"}))

    def test_a_not_installed_script_waits_and_cannot_be_released(self):
        card = self.cards()[f"operator:{WAITING}"]
        self.assertIn("not installed yet", card["blocked"])
        self.assertEqual(card["blocked_kind"], "not installed yet")
        inbox = {item["id"]: item for item in self.snapshot()["inbox"]}
        self.assertFalse(inbox[WAITING]["runnable"])
        digest = hashlib.sha256(LATER.encode()).hexdigest()
        self.assertNotEqual(self.approve([self.entry("operator", WAITING, "", digest)], None)[0], 200)


if __name__ == "__main__":
    unittest.main()
