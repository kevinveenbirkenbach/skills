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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-298-filter-sections-shots")))
STREAM_HEADINGS = ["Kinds", "Transcript parts", "Saved views", "Custom time range"]
PROBE = """(async () => {@HELPERS@
  const panelOf = () => document.querySelector("#dock-filter details#task-filter");
  const read = async () => {
    const panel = await until(() => {
      const found = panelOf();
      return found && found.getBoundingClientRect().width > 0 ? found : null;
    }, 8000);
    if (!panel) {
      return null;
    }
    if (!panel.open) {
      panel.querySelector("summary").click();
    }
    await until(() => panel.querySelector(".funnel-cat"), 4000);
    await sleep(300);
    const page = panel.querySelector('.funnel-cat-group[data-group="page"]');
    const view = page ? page.querySelector('.funnel-cat[data-cat="view"]') : null;
    const summary = panel.querySelector(":scope > summary");
    if (view) {
      view.click();
      await until(() => panel.querySelector('.funnel-pane[data-cat="view"]:not([data-idle])'), 4000);
    }
    const pane = panel.querySelector('.funnel-pane[data-cat="view"]');
    const found = {
      title: page ? page.getAttribute("aria-label") : null,
      tip: ["title", "data-tip", "data-full-title"].map((name) => summary.getAttribute(name)).find(Boolean) || null,
      cats: page ? all(".funnel-cat", page).map((tab) => tab.dataset.cat) : [],
      queue: pane ? all('[data-funnel-widget="rules/queue"][data-funnel-item]', pane).map((node) => node.dataset.funnelItem) : [],
      groups: pane ? all(".funnel-group-title", pane).map(text) : [],
      headings: pane ? all(".stream-filters h3", pane).map(text) : [],
      kinds: pane ? all('.stream-filters [aria-label="Kinds"] .chip', pane).length : 0,
      inPage: all('#main svg use[href="#bi-funnel"], #page-tools svg use[href="#bi-funnel"]').length,
      funnels: all("details.funnel").length,
    };
    panel.open = false;
    return found;
  };
  await screenShown(8000);
  if (!(await queuePage())) {
    return {error: "no Tasks › Queue"};
  }
  const queue = await read();
  if (!(await controlsTab("rules/skips"))) {
    return {error: "no Controls › Rules › GitHub skip rules"};
  }
  const skips = await read();
  location.hash = "#stream";
  await screenShown(8000);
  await until(() => document.querySelector('#main [data-panel="stream"]'), 8000);
  const stream = await read();
  return {queue, skips, stream, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFilterSections(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        queue_kit.install(self, time.time())
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_names_the_shown_controls_leaf_and_keeps_the_stream_filters_in_the_one_funnel(self):
        rows = queue_kit.waiting_rows()
        kinds = {f"class:{row['class']}" for row in rows if row.get("class")}
        agents = {f"agent:{row['agent']}" for row in rows if row.get("agent")}
        probe = PROBE.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"{self.page_url}?{width}#rules", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-filter-sections.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-filter-sections.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                queue, skips, stream = found["queue"], found["skips"], found["stream"]
                self.assertEqual((queue["title"], queue["cats"]), ("This page: Queue", ["view"]), queue)
                listed = {prefix: {item for item in queue["queue"] if item.startswith(prefix)} for prefix in ("class:", "agent:")}
                self.assertTrue(listed["class:"] and listed["class:"] <= kinds, queue)
                self.assertTrue(listed["agent:"] and listed["agent:"] <= agents, queue)
                self.assertEqual([group for group in queue["groups"] if group in ("Classes", "Agents")], ["Classes", "Agents"], queue)
                self.assertEqual((skips["title"], skips["cats"], skips["tip"]), (None, [], "Filter: everywhere and on this page: GitHub skip rules"), skips)
                self.assertEqual(skips["queue"], [], skips)
                self.assertEqual((stream["title"], stream["headings"]), ("This page: Stream", STREAM_HEADINGS), stream)
                self.assertGreater(stream["kinds"], 0, stream)
                for page in (queue, skips, stream):
                    self.assertEqual((page["inPage"], page["funnels"]), (0, 1), page)
                self.assertFalse(found["wide"])


if __name__ == "__main__":
    unittest.main()
