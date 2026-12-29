from __future__ import annotations

import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_full_size_e2e as full_size
from hub_case import HubCase
from hub_support import iso

OUT = base.OUT / "match-full-rail-shots"
CHROMIUM = shutil.which("chromium")
ROWS = 24
DECIDE = 20
MANY = 30
EVERY = HERE / "probes" / "full_rail_every.js"
RAIL = """(async () => {@HELPERS@@CARD@@SIDE@
  await screenShown(8000);
  if (!(await until(() => card() && toggle(), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
  await shiftF();
  await until(() => toggle() && toggle().dataset.mode === "wide", 4000);
  await shiftF();
  await until(() => full() === "true" && rail(".match-deck-strip"), 4000);
  await rest();
  let decided = 0;
  for (let step = 0; step < @DECIDE@; step += 1) {
    const id = front();
    await pressKey("d");
    if (!(await until(() => front() && front() !== id, 4000))) {
      break;
    }
    decided += 1;
    await rest();
  }
  const railStrip = rail(".match-deck-strip");
  const railNow = railStrip.querySelector('.match-deck-token[aria-current="true"]');
  const railInside = () => box(railNow).top >= box(railStrip).top - 1 && box(railNow).bottom <= box(railStrip).bottom + 1;
  const measured = {full: full(), decided, done: all(".match-deck-done", railStrip).length, overflow: railStrip.scrollHeight - railStrip.clientHeight, scrolled: railStrip.scrollTop, inside: railInside(), page: [scrollX, scrollY]};
  railStrip.scrollTop = 0;
  const without = railInside();
  railStrip.scrollTop = measured.scrolled;
  return {measured, without};
})()"""


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestMatchFullRail(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = work.name
        now = time.time()
        rows = self.rows(ROWS)
        claim = {
            "office": "work/s1",
            "session": "s1",
            "runtime": "claude",
            "name": "Skills",
            "since": iso(now - 86400),
            "beat": now,
            "work": "match",
        }
        self.write_council({"work/s1/claim.json": claim, "rasci.json": rows})
        self.base = f"http://{self.host}/"

    def rows(self, count: int) -> dict:
        """Args:
            count: how many operator rows wait, one card each.
        """
        return {
            f"operator/row-{index:02d}": {
                "title": f"echo row {index}",
                "workdir": self.work,
                "description": f"row {index}",
                "check": "done",
                "roles": {"Skills": "A", "Operator": "R"},
            }
            for index in range(count)
        }

    def test_chromium_the_full_size_rail_holds_every_avatar_of_a_deck_the_strip_cuts(
        self,
    ):
        self.write_council({"rasci.json": self.rows(MANY)})
        OUT.mkdir(parents=True, exist_ok=True)
        flow = f"(async () => {{{base.HELPERS}return ({EVERY.read_text(encoding='utf-8')})({{all, text, until}});}})()"
        step = {
            "width": 1366,
            "height": 768,
            "url": f"{self.base}?every#tasks/match",
            "probe": flow,
            "shot": str(OUT / "chromium-1366-every.png"),
        }
        (found,) = self.drive([step], None)["results"]
        self.assertEqual(
            found, {"normal": 25, "full": True, "every": MANY, "scrolls": True}
        )

    def test_chromium_the_left_rail_scrolls_the_current_avatar_into_view_on_a_long_deck(
        self,
    ):
        width, height = full_size.SIZES[1]
        OUT.mkdir(parents=True, exist_ok=True)
        step = {
            "width": width,
            "height": height,
            "url": f"{self.base}?{width}-rail#tasks/match",
            "probe": full_size.probe(RAIL, DECIDE=str(DECIDE)),
            "shot": str(OUT / f"chromium-{width}-rail.png"),
        }
        data = self.drive([step], None)
        self.assertEqual(
            [error for error in data["errors"] if "/favicon.ico" not in error], []
        )
        (found,) = data["results"]
        self.assertNotIn("error", found, found)
        measured = found["measured"]
        self.assertEqual(
            {
                key: measured[key]
                for key in ("full", "decided", "done", "inside", "page")
            },
            {
                "full": "true",
                "decided": DECIDE,
                "done": DECIDE,
                "inside": True,
                "page": [0, 0],
            },
            found,
        )
        self.assertGreater(measured["overflow"], 0, found)
        self.assertGreater(measured["scrolled"], 0, found)
        self.assertFalse(found["without"], found)


if __name__ == "__main__":
    unittest.main()
