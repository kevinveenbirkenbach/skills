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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-154-cli-stamp-shots")))
WIDTHS = [(width, height) for width, height in base.WIDTHS if width in (1920, 390)]
FLOW = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-card.front");
  const tally = () => text(document.querySelector("#page-tools .match-tally"));
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const stamp = card().querySelector(".match-stamp");
  const note = stamp ? stamp.querySelector(".match-stamp-note") : null;
  const looked = {card: card().dataset.card, kind: stamp ? stamp.dataset.stamp : null, stamp: stamp ? text(stamp) : null, note: note ? text(note) : null,
    blocked: text(card().querySelector(".match-blocked")), greyed: card().hasAttribute("data-blocked"), body: getComputedStyle(card().querySelector(".match-body")).filter,
    noteBox: note ? note.getBoundingClientRect().width : 0, stampBox: stamp ? stamp.getBoundingClientRect().width : 0};
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "d", bubbles: true, cancelable: true}));
  await sleep(300);
  const refused = {card: card() ? card().dataset.card : null, tally: tally(), toast: text(document.querySelector("#toasts .toast"))};
  return {looked, refused, wide: document.documentElement.scrollWidth > window.innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchCliStamp(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        started = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() - 600))
        mark = {"state": "running", "pid": 4242, "started": started, "host": "desk"}
        row = {"title": "make deploy", "workdir": work.name, "description": "ship it", "check": "done", "roles": {"Skills": "A", "Operator": "R"}, "cli": mark}
        self.write_council({"rasci.json": {"operator/pasted": row}})

    def test_chromium_stamps_a_row_running_in_cli_and_refuses_its_release(self):
        OUT.mkdir(parents=True, exist_ok=True)
        flow = FLOW.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}#tasks/match", "wait": 1500, "probe": flow, "shot": str(OUT / f"chromium-{width}-cli-stamp.png")} for width, height in WIDTHS]
        data = self.drive(steps, None, "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-cli-stamp.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        self.assertEqual(len(data["results"]), len(WIDTHS), data)
        for (width, _), found in zip(WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                looked = found["looked"]
                self.assertEqual((looked["card"], looked["kind"], looked["note"], looked["greyed"]), ("operator:operator/pasted", "running", "in CLI · 10 min", True), found)
                self.assertTrue(looked["stamp"].startswith("RUNNING"), found)
                self.assertIn("Running in CLI for 10 min", looked["blocked"], found)
                self.assertIn("grayscale", looked["body"], found)
                self.assertLessEqual(looked["noteBox"], looked["stampBox"], found)
                self.assertEqual((found["refused"]["card"], found["refused"]["tally"]), ("operator:operator/pasted", "0"), found)
                self.assertIn("not possible now", found["refused"]["toast"] or "", found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
