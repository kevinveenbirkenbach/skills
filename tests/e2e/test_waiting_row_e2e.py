from __future__ import annotations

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
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-170-waiting-shots")))
CARD = "operator:operator/later"
PROBE = """(async () => {@HELPERS@
  const card = await until(() => document.querySelector('#main .match-card[data-card="@CARD@"]'), 10000);
  if (!card) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const stamp = card.querySelector(".match-stamp");
  const wait = card.querySelector(".match-wait");
  return {stamp: stamp ? stamp.dataset.stamp : "", blocked: text(card.querySelector(".match-blocked")) || "", dial: Boolean(wait && wait.querySelector(".wait-dial")),
    time: text(wait && wait.querySelector(".match-wait-time")), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def row(**extra: object) -> dict:
    return {"title": "true", "workdir": tempfile.gettempdir(), "description": "auto-merge after the key stamp", "check": "manual", "status": "queued", "seq": 1,
            "roles": {"Operator": "R", "Main": "A"}, **extra}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestWaitingRow(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.write_tree()

    def look(self, width: int, height: int, name: str) -> dict:
        step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}-{name}#tasks/match", "wait": 1500,
                "probe": PROBE.replace("@HELPERS@", base.HELPERS).replace("@CARD@", CARD), "shot": str(OUT / f"chromium-{width}-{name}.png")}
        return self.drive([step], None)["results"][0]

    def test_a_waiting_card_shows_its_time_and_dial_and_the_released_card_none(self):
        until = int(time.time()) + 600
        for width, height in ((1920, 1080), (390, 844)):
            with self.subTest(width=width):
                self.write_council({"rasci.json": {"operator/later": row(gate={"not_before": until}, waits="Waits until 10:08 UTC")}})
                waiting = self.look(width, height, "waiting")
                self.assertNotIn("error", waiting, waiting)
                self.assertEqual((waiting["stamp"], waiting["blocked"], waiting["dial"], waiting["wide"]), ("waiting", "Waits until 10:08 UTC", True, False), waiting)
                self.assertRegex(waiting["time"], r"^\d\d:\d\d( [AP]M)? · in (9|10) min$")
                self.write_council({"rasci.json": {"operator/later": row(gate={"not_before": until - 1200}, released=until - 1200)}})
                released = self.look(width, height, "released")
                self.assertNotIn("error", released, released)
                self.assertEqual((released["stamp"], released["blocked"], released["dial"]), ("", "", False), released)


if __name__ == "__main__":
    unittest.main()
