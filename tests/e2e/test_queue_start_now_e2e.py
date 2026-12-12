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

import tempfile

import hub_e2e_kit as base
import queue_kit
import test_home_dashboard_e2e as dash
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-start-now-shots")))
JOB = "q-3"
WATCH = """
  window.e2eSigns = [];
  window.e2eQueued = 0;
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      window.e2eSigns.push(JSON.parse(init.body).items.map((item) => item.argv || null));
    }
    if (String(path) === "/api/queue" && init && init.method === "POST") {
      window.e2eQueued += 1;
    }
    return send(path, init);
  };
  const toastAfter = async (click) => {
    const shown = new Set(all("#toasts .toast"));
    click();
    return until(() => all("#toasts .toast").filter((node) => !shown.has(node)).map(text).find((entry) => entry.startsWith("Start now")), 8000);
  };
"""
CARD = """(async () => {@HELPERS@@WATCH@
  await screenShown(8000);
  await queuePage();
  const card = () => document.querySelector('#main .queue-tab .queue-card[data-job="@JOB@"]');
  const main = () => card() && card().querySelector('[data-start="@JOB@"]');
  const arrow = () => card() && card().querySelector('[data-start-more="@JOB@"]');
  const item = () => card() && card().querySelector('[data-start-absolute="@JOB@"]');
  if (!(await until(() => main() && arrow(), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const look = {main: [...main().classList], arrow: [...arrow().classList], disabled: [main().getAttribute("aria-disabled"), item() ? item().getAttribute("aria-disabled") : "no item"]};
  const way = "@WAY@";
  let toast = null;
  if (way === "main") {
    main().click();
    await until(() => window.e2eSigns.length, 8000);
  } else if (way === "arrow") {
    arrow().click();
    (await until(item, 4000)).click();
    await until(() => window.e2eSigns.length, 8000);
  } else {
    toast = await toastAfter(() => main().click());
    await sleep(800);
  }
  return {look, toast, signs: window.e2eSigns, queued: window.e2eQueued, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
TILE = """(async () => {@HELPERS@@HOME@@WATCH@
  await ViewStore.update("home.pins", () => [{kind: "panel", id: "stream/queue", w: 12, h: 3}]);
  await go("home");
  const start = () => document.querySelector('#main .home-tile[data-pin="panel:stream/queue"] [data-start="@JOB@"]');
  if (!(await until(start, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  start().dataset.e2eOld = "true";
  const toast = await toastAfter(() => start().click());
  await sleep(300);
  const now = start();
  return {toast, fresh: Boolean(now) && now.dataset.e2eOld !== "true", disabled: now ? now.getAttribute("aria-disabled") : null, signs: window.e2eSigns, queued: window.e2eQueued};
})()"""


def probe(source: str, way: str = "") -> str:
    return source.replace("@WATCH@", WATCH).replace("@HELPERS@", base.HELPERS).replace("@HOME@", dash.HOME).replace("@JOB@", JOB).replace("@WAY@", way)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueStartNow(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.script = queue_kit.install(self, time.time())
        self.page_url = f"http://localhost:{self.port}/"

    def signed(self) -> None:
        rows = [{**row, "override": True} if row["id"] == JOB else row for row in queue_kit.waiting_rows()]
        (self.script.parent / "rows.json").write_text(json.dumps(rows), encoding="utf-8")

    def run_probe(self, name: str, source: str, hash_: str) -> dict:
        step = {"width": 1366, "height": 768, "url": f"{self.page_url}?{name}#{hash_}", "wait": 1500, "probe": source, "shot": str(OUT / f"chromium-1366-start-now-{name}.png")}
        data = self.drive([step], self.authenticator())
        (OUT / f"chromium-start-now-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_the_green_main_part_signs_a_flexible_override(self):
        found = self.run_probe("main", probe(CARD, "main"), "rules")
        self.assertIn("primary", found["look"]["main"], found)
        self.assertIn("primary", found["look"]["arrow"], found)
        self.assertEqual(found["look"]["disabled"], [None, None], found)
        self.assertEqual(found["signs"][0], [["override", JOB, "--mode", "flexible"]], found)
        self.assertNotIn([["override", JOB, "--mode", "absolute"]], found["signs"], found)
        self.assertFalse(found["wide"], found)

    def test_the_arrow_signs_an_absolute_override(self):
        found = self.run_probe("arrow", probe(CARD, "arrow"), "rules")
        self.assertEqual(found["signs"][0], [["override", JOB, "--mode", "absolute"]], found)
        self.assertNotIn([["override", JOB, "--mode", "flexible"]], found["signs"], found)

    def test_a_signed_job_looks_disabled_and_a_click_only_toasts_why_nothing_was_sent(self):
        self.signed()
        found = self.run_probe("signed", probe(CARD, "refused"), "rules")
        self.assertEqual(found["look"]["disabled"], ["true", "true"], found)
        self.assertIsNotNone(found["toast"], found)
        self.assertTrue(found["toast"].startswith(f"Start now {JOB}: not sent"), found)
        self.assertIn(f"{JOB} already holds a signed Start now", found["toast"], found)
        self.assertEqual((found["signs"], found["queued"]), ([], 0), found)
        self.assertEqual(queue_kit.queue_jobs(self), [])

    def test_the_pinned_home_queue_widget_repaints_after_a_refused_start(self):
        self.signed()
        found = self.run_probe("home", probe(TILE), "stream")
        self.assertIsNotNone(found["toast"], found)
        self.assertTrue(found["toast"].startswith(f"Start now {JOB}: not sent"), found)
        self.assertTrue(found["fresh"], found)
        self.assertEqual(found["disabled"], "true", found)
        self.assertEqual((found["signs"], found["queued"]), ([], 0), found)


if __name__ == "__main__":
    unittest.main()
