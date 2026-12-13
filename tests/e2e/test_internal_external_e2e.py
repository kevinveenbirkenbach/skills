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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-226-shots")))
SAMPLE = {"version": 1, "t": 1, "checked": 1, "viewer": "operator-login", "owners": [], "error": "", "skipped": "", "rate": {}, "prs": [{"kind": "pr", "author": "bob"}], "issues": []}
BOB = "participant:github:bob"
ORBIT = """(async () => {@HELPERS@
  const bob = () => document.querySelector(`#main [data-pick="@BOB@"]`);
  const alma = () => document.querySelector('#main [data-pick="person:@ALMA@"]');
  if (!(await until(() => bob() && alma(), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(1200);
  const distance = (node) => {
    const [x, y] = node.getAttribute("transform").match(/-?[0-9.]+/g).map(Number);
    return Math.hypot(x, y);
  };
  const switchIds = all(".scope-switch [data-scope-filter]").map((node) => node.dataset.scopeFilter);
  const switchWords = all(".scope-switch button").map((node) => `${node.title} ${node.getAttribute("aria-label")}`).join(" ");
  const key = document.querySelector(".legend .scope-key");
  const found = {
    switchIds, split: Boolean(document.querySelector("[data-human]")) || /artificial|human/i.test(switchWords),
    legend: key ? {text: text(key), title: key.title} : null,
    bob: {scope: bob().dataset.scope || null, ring: Boolean(bob().querySelector(".scope-ring")), title: text(bob().querySelector("title")), radius: distance(bob())},
    alma: {scope: alma().dataset.scope || null, ring: Boolean(alma().querySelector(".scope-ring")), title: text(alma().querySelector("title")), radius: distance(alma())},
  };
  const shown = async (mode) => {
    document.querySelector(`.scope-switch [data-scope-filter="${mode}"]`).click();
    await sleep(400);
    return all("#main [data-pick]").map((node) => node.dataset.pick).filter((id) => id === "@BOB@" || id === "person:@ALMA@");
  };
  found.modes = {internal: await shown("internal"), external: await shown("external"), all: await shown("all")};
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""
LANES = """(async () => {@HELPERS@
  const lane = (id) => document.querySelector(`#main .lane-label[data-pick="${id}"]`);
  if (!(await until(() => lane("@BOB@") && lane("person:@ALMA@"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  return {bob: lane("@BOB@").dataset.scope || null, alma: lane("person:@ALMA@").dataset.scope || null, rings: all("#main svg > .scope-ring").length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestInternalExternal(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        (self.kept / "github").mkdir()
        (self.kept / "github" / "github.json").write_text(json.dumps(SAMPLE), encoding="utf-8")
        self.alma = self.httpd.hub.humans.add({"name": "Alma", "github": "alma", "openproject": "", "matrix": "", "proof": None, "created_ts": time.time(), "scope": "internal", "roles": ["guest"]})["id"]

    def probe(self, script: str) -> str:
        return script.replace("@HELPERS@", base.HELPERS).replace("@BOB@", BOB).replace("@ALMA@", self.alma)

    def test_chromium_groups_internal_and_external_with_the_named_mark_and_no_human_switch(self):
        local = f"http://localhost:{self.port}/"
        steps = [
            {"width": 1920, "height": 1080, "url": f"{local}?1920#agents/orbit", "wait": 1500, "probe": self.probe(ORBIT), "shot": str(OUT / "chromium-1920-orbit.png")},
            {"width": 390, "height": 844, "url": f"{local}?390#agents/orbit", "wait": 1500, "probe": self.probe(ORBIT), "shot": str(OUT / "chromium-390-orbit.png")},
            {"width": 1920, "height": 1080, "url": f"{local}?lanes#agents/swimlane", "wait": 1500, "probe": self.probe(LANES), "shot": str(OUT / "chromium-1920-swimlane.png")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-internal-external.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        *orbits, lanes = data["results"]
        for width, found in zip((1920, 390), orbits, strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["switchIds"], ["all", "internal", "external", "principals"])
                self.assertFalse(found["split"], found)
                self.assertEqual(found["legend"]["text"], "External")
                self.assertIn("Dashed ring", found["legend"]["title"])
                self.assertEqual((found["bob"]["scope"], found["bob"]["ring"]), ("external", True))
                self.assertIn("External", found["bob"]["title"])
                self.assertEqual((found["alma"]["scope"], found["alma"]["ring"]), (None, False))
                self.assertNotIn("External", found["alma"]["title"])
                self.assertLess(found["alma"]["radius"], found["bob"]["radius"])
                self.assertEqual(found["modes"], {"internal": [f"person:{self.alma}"], "external": [BOB], "all": [f"person:{self.alma}", BOB]})
                self.assertFalse(found["wide"], found)
        self.assertNotIn("error", lanes, lanes)
        self.assertEqual((lanes["bob"], lanes["alma"], lanes["rings"]), ("external", None, 1))


if __name__ == "__main__":
    unittest.main()
