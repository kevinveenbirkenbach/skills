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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-192-shots")))
SAMPLE = {"version": 1, "t": 1, "checked": 1, "viewer": "operator-login", "owners": [], "error": "", "skipped": "", "rate": {}, "prs": [{"kind": "pr", "author": "bob"}], "issues": []}
FLOW = """(async () => {@HELPERS@
  const bob = () => document.querySelector('[data-pick="participant:github:bob"]');
  if (!(await until(bob, 8000))) {
    return {error: "no participant node for bob"};
  }
  const before = all("[data-pick]").map((node) => node.dataset.pick).filter((id) => id.startsWith("person:") || id.startsWith("participant:"));
  bob().dispatchEvent(new MouseEvent("click", {bubbles: true}));
  const form = await until(() => document.querySelector("#popup .identity-form"), 5000);
  if (!form) {
    return {error: "no mapping form", before};
  }
  form.elements.person.value = "@PERSON@";
  form.requestSubmit();
  const mapped = Boolean(await until(() => all(".toast").some((node) => text(node).includes("Map GitHub bob: done")), 15000));
  const gone = Boolean(await until(() => !bob(), 8000));
  const alice = await until(() => document.querySelector('[data-pick="person:@PERSON@"]'), 5000);
  alice.dispatchEvent(new MouseEvent("click", {bubbles: true}));
  const rows = await until(() => all("#popup .person-identities [data-identity]").map((node) => node.dataset.identity).filter(Boolean).length > 1 && all("#popup .person-identities [data-identity]").map((node) => node.dataset.identity), 5000);
  return {before, mapped, gone, rows};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHumanOrbitMapping(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        (self.kept / "github").mkdir()
        (self.kept / "github" / "github.json").write_text(json.dumps(SAMPLE), encoding="utf-8")
        self.person = self.httpd.hub.humans.add({"name": "Alice", "github": "alice", "openproject": "", "matrix": "", "proof": None, "created_ts": time.time()})["id"]

    def test_chromium_maps_an_orbit_participant_to_its_person(self):
        probe = FLOW.replace("@HELPERS@", base.HELPERS).replace("@PERSON@", self.person)
        step = {"width": 1920, "height": 1080, "url": f"http://localhost:{self.port}/#agents/orbit", "wait": 1500, "probe": probe, "shot": str(OUT / "chromium-orbit-mapping.png")}
        data = self.drive([step], self.authenticator())
        (OUT / "chromium-orbit-mapping.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertIn("participant:github:bob", found["before"], found)
        self.assertIn(f"person:{self.person}", found["before"], found)
        self.assertTrue(found["mapped"], found)
        self.assertTrue(found["gone"], found)
        self.assertEqual(found["rows"], ["github:alice", "github:bob"], found)
        self.assertEqual(self.httpd.hub.humans.holder("github", "bob"), self.person)


if __name__ == "__main__":
    unittest.main()
