"""Exercise requirement 114 in Chromium: the Queue tab of Controls opens on Now with job cards in grant order, Start now signs one override, Settings groups its fields with Advanced folded, Learned folds its tables behind summary lines, and a reload keeps the open sub-tab."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-114-shots"))
WALK = """(async () => {@HELPERS@
  await screenShown(8000);
  (await until(() => document.getElementById("controls-tab-queue"), 8000)).click();
  if (!(await until(() => document.querySelector('#main .queue-tab .queue-card [data-start="@JOB@"]'), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const signs = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      signs.push(JSON.parse(init.body).items);
    }
    return send(path, init);
  };
  const panel = () => document.getElementById("queue-sub-panel");
  const selected = () => all("#main .queue-subs [role=tab]").filter((tab) => tab.getAttribute("aria-selected") === "true").map((tab) => tab.dataset.sub);
  const now = {selected: selected(), tables: all("table", panel()).length,
    cards: all(".queue-card", panel()).map((card) => [card.dataset.job, card.dataset.status, text(card.querySelector(".queue-reason"))])};
  document.querySelector('#main .queue-card [data-start="@JOB@"]').click();
  await until(() => signs.length, 20000);
  document.getElementById("queue-sub-settings").click();
  await until(() => document.querySelector("#main .queue-group[data-group=band]"), 4000);
  const settings = {selected: selected(), groups: all(".queue-group", panel()).filter((group) => !group.closest(".queue-advanced")).map((group) => group.dataset.group),
    advanced: document.querySelector("#main .queue-advanced").open, meanings: all(".queue-group > p.muted", panel()).length};
  const low = document.querySelector('#main [data-setting="load_limits.band_low"] input');
  low.value = "61";
  low.dispatchEvent(new Event("change", {bubbles: true}));
  await sleep(300);
  const bar = document.querySelector("#main .queue-tab .apply-bar");
  settings.apply = [bar.hidden, text(bar.querySelector("[data-queue-apply]"))];
  document.getElementById("queue-sub-learned").click();
  await sleep(300);
  const learned = {selected: selected(), folds: all(".queue-fold", panel()).map((fold) => [fold.dataset.fold, fold.open, text(fold.querySelector(".queue-summary"))])};
  return {now, signs, settings, learned, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
RELOAD = """(async () => {@HELPERS@
  await screenShown(8000);
  (await until(() => document.getElementById("controls-tab-queue"), 8000)).click();
  await until(() => document.querySelector("#main .queue-subs"), 8000);
  return {selected: all("#main .queue-subs [role=tab]").filter((tab) => tab.getAttribute("aria-selected") === "true").map((tab) => tab.dataset.sub),
    folds: all("#main .queue-fold").length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueSubTabs(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.script = queue_kit.install(self, time.time())

    def test_chromium_walks_now_settings_and_learned_starts_a_waiting_job_and_keeps_the_sub_tab_on_reload(self):
        local = f"http://localhost:{self.port}/"
        width, height = base.WIDTHS[0]
        steps = [
            {"width": width, "height": height, "url": f"{local}?{width}#stream/rules", "wait": 1500, "probe": WALK.replace("@HELPERS@", base.HELPERS).replace("@JOB@", queue_kit.WAITING), "shot": str(OUT / "chromium-queue-subtabs.png")},
            {"width": width, "height": height, "url": f"{local}?{width}-again#stream/rules", "wait": 1500, "probe": RELOAD.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-queue-reload.png")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-queue-subtabs.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        walk, again = data["results"]
        self.assertNotIn("error", walk, walk)
        self.assertEqual((walk["now"]["selected"], walk["now"]["tables"]), (["now"], 0))
        statuses = [status for _, status, _ in walk["now"]["cards"]]
        self.assertEqual(statuses, sorted(statuses, key=lambda status: status != "active"))
        self.assertTrue(all(reason for _, status, reason in walk["now"]["cards"] if status == "waiting"), walk["now"]["cards"])
        self.assertEqual(walk["signs"], [[{"kind": "queue", "argv": ["override", queue_kit.WAITING]}]])
        self.assertEqual(walk["settings"]["selected"], ["settings"])
        self.assertEqual((walk["settings"]["groups"], walk["settings"]["advanced"], walk["settings"]["meanings"]), (["band", "slots", "disk"], False, 3))
        self.assertEqual(walk["settings"]["apply"], [False, "Apply (1)"])
        self.assertEqual(walk["learned"]["selected"], ["learned"])
        self.assertEqual([(fold, opened) for fold, opened, _ in walk["learned"]["folds"]], [("kinds", False), ("signatures", False), ("history", False)])
        self.assertTrue(all(line for _, _, line in walk["learned"]["folds"]))
        self.assertFalse(walk["wide"])
        self.assertEqual(again, {"selected": ["learned"], "folds": 3})
        self.assertEqual([(job["argv"], job["status"]) for job in queue_kit.queue_jobs(self)], [(["override", queue_kit.WAITING], "queued")])


if __name__ == "__main__":
    unittest.main()
