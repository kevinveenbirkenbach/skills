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
from kvb_orchestrator import humanpictures

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-190-shots")))
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
FLOW = """(async () => {@HELPERS@
  const header = await until(() => document.querySelector("#operator-avatar .face-art image.human-avatar"), 8000);
  location.hash = "#agents/orbit";
  const person = await until(() => document.querySelector('[data-face="person:@PERSON@"] .human-initials'), 8000);
  return {
    header: Boolean(header), blob: header ? header.getAttribute("href").startsWith("blob:") : false,
    beside: document.querySelector("header.top").lastElementChild.id === "operator-avatar" &&!document.querySelector("header.top h1, header.top .logo"),
    initials: person ? text(person) : null,
  };
})()"""
PARTICIPANT_FLOW = """(async () => {@HELPERS@
  location.hash = "#agents/orbit";
  const picture = await until(() => document.querySelector('[data-face="participant:github:bob"] .face-art image.human-avatar'), 8000);
  return {picture: Boolean(picture), blob: picture ? picture.getAttribute("href").startsWith("blob:") : false,
    initials: Boolean(document.querySelector('[data-face="participant:github:bob"] .human-initials'))};
})()"""
SAMPLE = {"version": 1, "t": 1, "checked": 1, "viewer": "", "owners": [], "error": "", "skipped": "", "rate": {}, "prs": [], "issues": [{"kind": "issue", "author": "bob"}]}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHumanAvatars(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        hub = self.httpd.hub
        hub.humans.keep_profile("gravatar_email", "me@example.org", {}, time.time())
        (self.kept / "people").mkdir(exist_ok=True)
        (self.kept / "people" / hub.operator_avatar()["name"]).write_bytes(PNG)
        self.person = hub.humans.add({"name": "Alice Example", "github": "", "openproject": "", "matrix": "@alice:hs.test", "proof": None, "created_ts": time.time()})["id"]

    def test_chromium_shows_the_operator_picture_in_the_header_and_initials_for_a_person_without_one(self):
        probe = FLOW.replace("@HELPERS@", base.HELPERS).replace("@PERSON@", self.person)
        data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": probe, "shot": str(OUT / "chromium-avatars.png")}], None)
        (OUT / "chromium-avatars.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertEqual(found, {"header": True, "blob": True, "beside": True, "initials": "AE"}, found)

    def test_chromium_shows_the_cached_picture_of_an_unmapped_participant(self):
        (self.kept / "github").mkdir(exist_ok=True)
        (self.kept / "github" / "github.json").write_text(json.dumps(SAMPLE), encoding="utf-8")
        bob = humanpictures.participant_avatar({"kind": "github", "value": "bob", "person": ""})
        (self.kept / "people" / bob["name"]).write_bytes(PNG)
        probe = PARTICIPANT_FLOW.replace("@HELPERS@", base.HELPERS)
        data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#home", "wait": 1500, "probe": probe, "shot": str(OUT / "chromium-participant-avatar.png")}], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.assertEqual(data["results"][0], {"picture": True, "blob": True, "initials": False}, data["results"][0])


if __name__ == "__main__":
    unittest.main()
