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
import test_home_dashboard_e2e as dash
from hub_case import HubCase
from kvb_orchestrator import belts as rules
from kvb_orchestrator.presence import BUSY

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-311-belts-shots")))
AGENT = "Skills session"
OPERATOR = rules.human_key("operator-login", True)
SEED = """(async () => {
  await ViewStore.update("home.pins", () => @PINS@.map(([kind, id]) => ({kind, id, w: 4, h: 3})));
  return true;
})()"""
BELTS = """(async () => {@HELPERS@@HOME@
  await go("home");
  const keys = @PINS@.map(([kind, id]) => `${kind}:${id}`);
  await until(() => keys.every((key) => tile(key) && tile(key).querySelector(".avatar-rings")), 8000);
  await until(() => [...keys.slice(0, 2).map((key) => tile(key).querySelector(".avatar-rings")), document.querySelector("#operator-avatar .avatar-rings")].every((rings) => rings && rings.dataset.belt), 8000);
  const look = (rings) => ({belt: rings.dataset.belt || null, tip: rings.dataset.tip || "", colour: getComputedStyle(rings).getPropertyValue("--ring-belt").trim()});
  return {tiles: Object.fromEntries(keys.map((key) => [key, look(tile(key).querySelector(".avatar-rings"))])), operator: look(document.querySelector("#operator-avatar .avatar-rings")), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
SIGN = """(async () => {@HELPERS@@HOME@
  let asked = 0;
  const get = navigator.credentials.get.bind(navigator.credentials);
  navigator.credentials.get = (options) => {
    asked += 1;
    return get(options);
  };
  const node = () => document.querySelector('#main [data-pick="person:@PAUL@"]');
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
  const form = await until(() => document.querySelector("form.principal-belt"), 8000);
  if (!form) {
    return {error: text(sheet)};
  }
  const before = {key: form.dataset.beltKey, mark: Boolean(form.querySelector(".principal-belt-mark"))};
  form.querySelector('select[name="belt"]').value = "Green";
  form.requestSubmit();
  const signed = await until(() => {
    const next = document.querySelector('form.principal-belt[data-belt="Green"]');
    return next && next.querySelector(".principal-belt-mark") ? next : null;
  }, 15000);
  const mark = signed ? signed.querySelector(".principal-belt-mark") : null;
  const found = {before, asked, signed: Boolean(signed), mark: mark ? mark.dataset.override : null, markTip: mark ? mark.getAttribute("title") : ""};
  await go("home");
  await until(() => tile("person:@PAUL@") && tile("person:@PAUL@").querySelector('.avatar-rings[data-belt="green"]'), 15000);
  const rings = tile("person:@PAUL@") ? tile("person:@PAUL@").querySelector(".avatar-rings") : null;
  found.ring = rings ? {belt: rings.dataset.belt || null, tip: rings.dataset.tip || ""} : null;
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestBelts(HubCase):
    seed = base.OrchestratorE2ECase.seed
    subagents = base.OrchestratorE2ECase.subagents
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.seed()
        now = time.time()
        sessions = {session: {"name": name, "status": BUSY, "statusUpdatedAt": int(now * 1000), "running": True} for session, name in (("s1", AGENT), ("s2", rules.human_key("bea", False)))}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": sessions}), encoding="utf-8")
        status, _, body = self.post_json("/api/asks/ran", {"event": "Stop", "session": "s1", "mode": {"mode": "free", "probe": "writable", "isolation": "vm"}}, self.local())
        self.assertEqual(status, 200, body)
        humans = self.httpd.hub.humans
        self.belted = humans.add({"name": "Bea Belted", "github": "bea", "openproject": "", "matrix": "", "proof": None, "created_ts": now})["id"]
        self.plain = humans.add({"name": "Paul Plain", "github": "paul", "openproject": "", "matrix": "", "proof": None, "created_ts": now})["id"]
        for person in (self.belted, self.plain):
            self.assertTrue(humans.keep_principal(person, "internal", []))
        members = [rules.Member(rules.agent_key(AGENT), rules.AGENTS, 5, now), rules.Member("Other", rules.AGENTS, 1, now), rules.Member(OPERATOR, rules.HUMANS, 2, now)]
        self.held = rules.BeltBook(self.state / "belts.json").write(rules.belts(members, {"github:bea": "Blue"}, now), now, "")["belts"]
        self.pins = [["agent", "s1"], ["person", self.belted], ["person", self.plain], ["agent", "s2"]]

    def probe(self, template: str) -> str:
        return template.replace("@HELPERS@", base.HELPERS).replace("@HOME@", dash.HOME).replace("@PINS@", json.dumps(self.pins)).replace("@PAUL@", self.plain)

    def test_chromium_the_cached_belts_colour_the_outer_ring_and_name_an_override_at_two_widths(self):
        steps = [{"width": 1440, "height": 900, "url": f"{self.base}?seed#stream", "wait": 900, "probe": self.probe(SEED), "shot": None}]
        steps += [{"width": width, "height": 900, "url": f"{self.base}?{width}-belts#home", "wait": 1500, "probe": self.probe(BELTS), "shot": str(OUT / f"chromium-{width}-belts.png")} for width in (900, 1440)]
        data = self.drive(steps, None)
        (OUT / "chromium-belts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        computed, operator = self.held[rules.agent_key(AGENT)]["belt"], self.held[OPERATOR]["belt"]
        for width, found in zip((900, 1440), data["results"][1:], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertFalse(found["wide"], found)
                own, belted, plain, namesake = (found["tiles"][f"{kind}:{key}"] for kind, key in self.pins)
                self.assertIsNone(namesake["belt"], namesake)
                self.assertEqual(own["belt"], computed.lower(), own)
                self.assertTrue(own["tip"].endswith(f"Belt: {computed}"), own)
                self.assertEqual(found["operator"]["belt"], operator.lower(), found["operator"])
                self.assertNotEqual(computed, "Blue")
                self.assertEqual(belted["belt"], "blue", belted)
                self.assertTrue(belted["tip"].endswith("Belt: Blue (override)"), belted)
                self.assertIsNone(plain["belt"], plain)
                self.assertNotIn("(override)", plain["tip"], plain)
                self.assertTrue(own["colour"] and belted["colour"], found)
                self.assertNotEqual(own["colour"], belted["colour"], found)

    def test_chromium_a_belt_signed_in_the_principal_sheet_overrides_the_ring_after_one_passkey_prompt(self):
        local = f"http://localhost:{self.port}/"
        steps = [
            {"width": 1440, "height": 900, "url": f"{local}?seed#stream", "wait": 900, "probe": self.probe(SEED), "shot": None},
            {"width": 1440, "height": 900, "url": f"{local}?sign#agents/orbit", "wait": 1500, "probe": self.probe(SIGN), "shot": str(OUT / "chromium-1440-belt-signed.png")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-belt-signed.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][1]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], {"key": rules.human_key("paul", False), "mark": False})
        self.assertEqual((found["signed"], found["asked"], found["mark"]), (True, 1, "signed"), found)
        self.assertIn("Green (override)", found["markTip"])
        self.assertEqual(found["ring"]["belt"], "green", found)
        self.assertTrue(found["ring"]["tip"].endswith("Belt: Green (override)"), found)
        self.assertFalse(found["wide"], found)
        self.assertTrue(self.httpd.hub.belt_book.signed_file.exists())

    def test_chromium_an_agent_belt_computed_while_commits_were_unknown_says_last_known(self):
        key = rules.agent_key(AGENT)
        rules.BeltBook(self.state / "belts.json").write({**self.held, key: {**self.held[key], "partial": True}}, time.time(), "")
        steps = [
            {"width": 1440, "height": 900, "url": f"{self.base}?seed#stream", "wait": 900, "probe": self.probe(SEED), "shot": None},
            {"width": 1440, "height": 900, "url": f"{self.base}?partial#home", "wait": 1500, "probe": self.probe(BELTS), "shot": str(OUT / "chromium-1440-belt-partial.png")},
        ]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][1]
        self.assertNotIn("error", found, found)
        own, belted = found["tiles"][f"agent:{self.pins[0][1]}"], found["tiles"][f"person:{self.belted}"]
        self.assertTrue(own["tip"].endswith(f"Belt: {self.held[key]['belt']} (last known)"), own)
        self.assertNotIn("(last known)", belted["tip"], belted)


if __name__ == "__main__":
    unittest.main()
