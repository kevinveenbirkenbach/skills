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
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-248-shots")))
LONG = "a reason queue.py names in its own words " * 8
PROBE = """(async () => {@HELPERS@
  await screenShown(8000);
  await queuePage();
  (await until(() => document.getElementById("queue-sub-now"), 8000)).click();
  const cards = await until(() => all("#main .queue-tab .queue-card").length === 4 && all("#main .queue-tab .queue-card"), 8000);
  if (!cards) {
    return {error: text(document.getElementById("main"))};
  }
  const card = (id) => document.querySelector(`#main .queue-tab .queue-card[data-job="${id}"]`);
  const tops = Object.fromEntries(cards.map((node) => [node.dataset.job, all("[data-mini]", node).map((part) => [part.dataset.mini, Math.round(part.getBoundingClientRect().top - node.getBoundingClientRect().top)])]));
  const parts = Object.fromEntries(cards.map((node) => [node.dataset.job, all(".queue-time-part", node).map((part) => part.dataset.part)]));
  const reason = card("q-3").querySelector(".queue-reason");
  const clamp = {cut: reason.scrollWidth > reason.clientWidth + 1, full: reason.getAttribute("title")};
  const sheetOf = async (id) => {
    card(id).click();
    return until(() => document.querySelector(`#sheet .queue-sheet[data-job="${id}"]`), 4000);
  };
  const ring = async (id) => {
    const node = (await sheetOf(id)).querySelector(".queue-ring");
    return node ? {percent: node.dataset.percent || null, over: node.hasAttribute("data-over"), spin: node.hasAttribute("data-spin")} : null;
  };
  const rings = {"q-1": await ring("q-1"), "q-4": await ring("q-4"), "q-2": await ring("q-2")};
  const eta = (await sheetOf("q-3")).querySelector('[data-time="eta"] .queue-eta');
  const sheet = await sheetOf("q-2");
  const terms = sheet ? all("dd[data-time]", sheet).map((node) => node.dataset.time) : [];
  return {tops, parts, rings, clamp, eta: {text: text(eta), tip: eta.title}, terms, sheet: text(sheet),
    wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueCardRows(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.script = queue_kit.install(self, now)
        times = {
            "q-1": {"enqueued": now - 3000, "granted": now - 2400, "start_eta_s": None, "run_s": 600, "eta_source": "own"},
            "q-4": {"status": "active", "position": "run", "enqueued": now - 900, "granted": now - 300, "start_eta_s": None, "run_s": None, "eta_source": None},
            "q-2": {"enqueued": now - 600, "granted": None, "start_eta_s": 300, "run_s": 600, "eta_source": "own"},
            "q-3": {"enqueued": now - 60, "granted": None, "start_eta_s": 900, "run_s": 240, "eta_source": "kind", "reason": LONG},
        }
        rows = [{**row, **times[row["id"]]} for row in queue_kit.waiting_rows()]
        (self.script.parent / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def test_every_mini_card_lines_up_its_parts_and_the_sheet_shows_ring_and_times(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS)
        widths = ((1366, 768), (390, 844))
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}#rules", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-queue-card-rows.png")}
                 for width, height in widths]
        for (width, _), found in zip(widths, self.drive(steps, None)["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                names = {job: [name for name, _ in rows] for job, rows in found["tops"].items()}
                mini = ["face", "title", "dot", "bar", "reason"]
                self.assertEqual(names, {"q-1": mini, "q-4": mini, "q-2": [*mini, "start"], "q-3": [*mini, "start"]})
                first = dict(found["tops"]["q-1"])
                for job, rows in found["tops"].items():
                    self.assertTrue(all(abs(top - first[name]) <= 1 for name, top in rows if name in ("bar", "reason")), (job, rows, first))
                self.assertEqual(found["parts"], {"q-1": ["waited", "ran", "over"], "q-4": ["waited"], "q-2": ["waited", "wait"], "q-3": ["waited", "wait"]})
                self.assertEqual(found["rings"], {"q-1": {"percent": "100", "over": True, "spin": False}, "q-4": {"percent": None, "over": False, "spin": True}, "q-2": None})
                self.assertTrue(found["clamp"]["cut"])
                self.assertIn(LONG.strip()[:40], found["clamp"]["full"])
                self.assertTrue(found["eta"]["text"].startswith("≈ "), found["eta"])
                self.assertIn("kind", found["eta"]["tip"])
                self.assertEqual(found["terms"], ["queued", "since", "eta"])
                self.assertNotIn("null", found["sheet"])
                self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
