from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_human_agents_e2e as agents
from kvb_orchestrator.humanpictures import participant_avatar

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-190-participant-shots")))
BOB = "participant:github:bob"
CAROL = "participant:github:carol"
PROBE = """(async () => {@HELPERS@
  const face = (id) => document.querySelector(`#main [data-face="${id}"] .face-art`);
  if (!(await until(() => face("@BOB@") && face("@CAROL@"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const picture = await until(() => face("@BOB@").querySelector("image.human-avatar"), 8000);
  return {
    blob: picture ? picture.getAttribute("href").startsWith("blob:") : false,
    initials: face("@CAROL@").querySelector("text.human-initials") ? text(face("@CAROL@").querySelector("text.human-initials")) : null,
    carolPicture: Boolean(face("@CAROL@").querySelector("image.human-avatar")),
  };
})()"""


def authored(number: int, login: str) -> dict:
    return {**agents.SAMPLE["prs"][0], "number": number, "url": f"https://github.com/infinito-nexus/core/pull/{number}", "author": login}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestParticipantAvatar(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        (self.kept / "github").mkdir()
        (self.kept / "github" / "github.json").write_text(json.dumps({**agents.SAMPLE, "prs": [authored(302, "bob"), authored(303, "carol")]}), encoding="utf-8")
        (self.kept / "people").mkdir()
        (self.kept / "people" / participant_avatar({"kind": "github", "value": "bob", "person": ""})["name"]).write_bytes(agents.PNG)

    def test_chromium_draws_the_kept_picture_of_one_participant_and_initials_for_another(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@BOB@", BOB).replace("@CAROL@", CAROL)
        data = self.drive([{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#agents/orbit", "wait": 1500, "probe": probe, "shot": str(OUT / "chromium-participant-avatar.png")}], None)
        (OUT / "chromium-participant-avatar.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertEqual(found, {"blob": True, "initials": "C", "carolPicture": False}, found)


if __name__ == "__main__":
    unittest.main()
