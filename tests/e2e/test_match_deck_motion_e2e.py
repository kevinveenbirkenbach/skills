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
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-139-deck-motion-shots")))
CALM = [{"name": "prefers-reduced-motion", "value": "reduce"}]
TASKS = ("operator/runs", "operator/waits", "operator/queued")
CLOCK = """() => {
  window.e2eArmed = [];
  const arm = window.setTimeout.bind(window);
  window.setTimeout = (task, ms, ...given) => {
    if (["shuffleStep", "shuffleLand"].includes(task.name)) {
      window.e2eArmed.push([task.name, ms]);
    }
    return arm(task, ms, ...given);
  };
}"""
TURN = [["shuffleLand", 1000], ["shuffleStep", 2000]]
TURNS = "await e2eWaits.until(() => fronts.length > 2, 20000)"
STILL = 'await dwell(7000, "a deck in motion changes its front twice in this time")'
MOTION = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-deck > .match-card.front");
  const top = () => (card() ? card().dataset.card : null);
  if (!(await until(top, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const fronts = [[window.e2eArmed.splice(0), top()]];
  const durations = new Set();
  let empty = 0;
  const watching = new MutationObserver(() => {
    const now = top();
    if (!now) {
      empty += 1;
    } else if (now !== fronts[fronts.length - 1][1]) {
      fronts.push([window.e2eArmed.splice(0), now]);
    }
    const deck = document.querySelector("#main .match-deck");
    if (deck && deck.dataset.shuffle === "glide" && card()) {
      durations.add(getComputedStyle(card()).transitionDuration);
    }
  });
  watching.observe(document.getElementById("main"), {subtree: true, childList: true, attributes: true, attributeFilter: ["data-shuffle"]});
  @WATCH@;
  watching.disconnect();
  return {fronts, durations: [...durations], empty, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchDeckMotion(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        now = time.time()
        job = {"command": "true", "directory": work.name, "sha256": "0" * 64, "proof": None, "output": "", "finished": None, "dismissed": False, "code": None}
        self.httpd.hub.jobs.add({**job, "task": "operator/runs", "status": "running", "created_ts": now - 900, "started": now - 900})
        self.httpd.hub.jobs.add({**job, "task": "operator/waits", "status": "queued", "created_ts": now - 120, "started": None})
        self.httpd.hub.jobs.add({**job, "task": "operator/queued", "status": "queued", "created_ts": now - 60, "started": None})
        row = {"title": "true", "workdir": work.name, "description": "ship it", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": dict.fromkeys(TASKS, row)})

    def run_step(self, name: str, media: list[dict], watch: str) -> dict:
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{name}#tasks/match", "probe": MOTION.replace("@HELPERS@", base.HELPERS).replace("@WATCH@", watch), "shot": str(OUT / f"chromium-{name}.png"), "media": media}
        data = self.drive([step], None, "cdp.mjs", os.environ.get("CHROMIUM", "chromium"), init=CLOCK)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_changes_the_front_of_an_idle_deck_every_three_seconds_with_a_one_second_glide(self):
        found = self.run_step("motion", [], TURNS)
        self.assertGreaterEqual(len(found["fronts"]) - 1, 2, found)
        self.assertTrue(all(armed == TURN for armed, _ in found["fronts"][2:]), found)
        self.assertIn("1s, 1s, 1s", found["durations"], found)
        self.assertEqual((found["empty"], found["wide"]), (0, False), found)

    def test_chromium_keeps_the_deck_still_under_reduced_motion(self):
        found = self.run_step("motion-calm", CALM, STILL)
        self.assertEqual(len(found["fronts"]), 1, found)


if __name__ == "__main__":
    unittest.main()
