"""Exercise requirement 120 in a browser: no Resources panel overlaps another, and the Usage charts switch type and unit."""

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
import test_resources_usage_e2e as use
import test_resources_view_e2e as res
import test_workbench_w4_e2e as w4
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-120-shots"))
SIZES = ((1366, 768), (390, 844))
KIT = """
  const shownPanels = () => all("#main .res-panel:not([hidden])");
  const boxOf = (node) => {
    const box = node.getBoundingClientRect();
    return {top: box.top + scrollY, bottom: box.bottom + scrollY, left: box.left, right: box.right};
  };
  const overlaps = () => {
    const boxes = shownPanels().map((panel) => [panel.dataset.panel, boxOf(panel)]);
    const found = [];
    boxes.forEach(([one, a], at) => boxes.slice(at + 1).forEach(([other, b]) => {
      if (a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5 && a.left < b.right - 0.5 && b.left < a.right - 0.5) {
        found.push([one, other]);
      }
    }));
    return found;
  };
  const escapes = () => shownPanels().flatMap((panel) => all(".acc-scroll, .use-chart, .use-context", panel).filter((node) => {
    const inner = boxOf(node);
    const outer = boxOf(panel);
    return inner.bottom > outer.bottom + 0.5 || inner.top < outer.top - 0.5 || inner.right > outer.right + 0.5 || inner.left < outer.left - 0.5;
  }).map((node) => `${panel.dataset.panel}: ${node.className}`));
  const press = (selector) => document.querySelector(`#main .res-usage ${selector}`).click();
  const drawnChart = () => {
    const chart = document.querySelector("#main .res-usage [data-use-drawn]");
    return chart ? [chart.dataset.useDrawn, chart.dataset.useUnitDrawn] : null;
  };
  const marks = (selector) => all(`#main .res-usage ${selector}`);
  const pressedOf = (key) => all(`#main .res-usage [data-use-${key}]`).filter((node) => node.getAttribute("aria-pressed") === "true").map((node) => node.getAttribute(`data-use-${key}`));
"""
LAYOUT = """(async () => {@HELPERS@@READ@@USE@@KIT@
  if (!(await until(() => document.querySelector("#main .res-panels-menu") && box(), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  for (const kind of ["hardware", "tokens", "combined", "accounts", "usage"]) {
    await pickPanel(kind, true);
  }
  if (!(await until(() => rows().length === 3, 8000))) {
    return {error: text(box())};
  }
  const fold = document.querySelector("#main .res-usage details.use-context");
  const folded = {present: Boolean(fold), open: fold ? fold.open : null};
  fold.open = true;
  await sleep(300);
  const overview = {panels: shownPanels().length, overlaps: overlaps(), escapes: escapes(), scroll: document.getElementById("main").scrollHeight > document.getElementById("main").clientHeight};
  const single = [];
  document.querySelector("#main .res-overview").click();
  await sleep(300);
  for (let step = 0; step < 5; step += 1) {
    single.push({panel: shownPanels().map((panel) => panel.dataset.panel), overlaps: overlaps(), escapes: escapes()});
    document.querySelector('#main .res-step[data-step="next"]').click();
    await sleep(300);
  }
  document.querySelector("#main .res-overview").click();
  await sleep(300);
  return {folded, overview, single, page: wide(), violations: window.e2eViolations || null};
})()"""
CHARTS = """(async () => {@HELPERS@@READ@@USE@@KIT@
  const seen = {};
  for (const chart of ["bars", "pie", "timeline"]) {
    press(`[data-use-chart="${chart}"]`);
    await until(() => drawnChart() && drawnChart()[0] === chart, 6000);
    seen[chart] = {
      drawn: drawnChart(),
      bars: marks(".use-bar").length, slices: marks(".use-slice").length, bands: marks(".use-band").length,
      shares: marks(".use-key li").map((node) => node.dataset.share), chips: marks(".legend-chip").length,
      overlaps: overlaps(), escapes: escapes(),
    };
  }
  press('[data-use-unit="dollars"]');
  await until(() => drawnChart() && drawnChart()[1] === "dollars", 6000);
  const timelineDollars = {drawn: drawnChart(), axis: marks('text[data-axis="left"]').map((node) => text(node))};
  press('[data-use-chart="bars"]');
  await until(() => drawnChart() && drawnChart()[0] === "bars", 6000);
  const dollars = {drawn: drawnChart(), values: marks(".use-bar .use-value").map((node) => text(node))};
  marks('.use-bar[data-key="kvb-help"]')[0].dispatchEvent(new MouseEvent("click", {bubbles: true}));
  const drilled = Boolean(await until(() => filters().join() === "skill" && keys().join() === "kvb-help", 6000));
  document.querySelector('#main .res-usage [data-filter="skill"]').click();
  await until(() => !filters().length, 6000);
  press('[data-use-chart="pie"]');
  await until(() => drawnChart() && drawnChart()[0] === "pie", 6000);
  marks('.use-slice[data-key="kvb-help"]')[0].dispatchEvent(new MouseEvent("click", {bubbles: true}));
  const sliced = Boolean(await until(() => keys().join() === "kvb-help", 6000));
  document.querySelector('#main .res-usage [data-filter="skill"]').click();
  await until(() => !filters().length, 6000);
  press('[data-use-chart="timeline"]');
  await until(() => drawnChart() && drawnChart()[0] === "timeline", 6000);
  marks('.use-band[data-key="i8-test"]')[0].dispatchEvent(new MouseEvent("click", {bubbles: true}));
  const banded = Boolean(await until(() => keys().join() === "i8-test", 6000));
  document.querySelector('#main .res-usage [data-filter="skill"]').click();
  await until(() => !filters().length, 6000);
  choose(group(), "agent");
  await until(() => keys().join() === "Stage,Skills", 6000);
  const byAgent = {drawn: drawnChart(), bands: marks(".use-band").map((node) => node.dataset.key)};
  choose(group(), "skill");
  await until(() => keys().length === 3, 6000);
  return {seen, timelineDollars, dollars, drilled, sliced, banded, byAgent, page: wide(), violations: window.e2eViolations || null};
})()"""
RELOADED = """(async () => {@HELPERS@@READ@@USE@@KIT@
  if (!(await until(() => box() && drawnChart(), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  const kept = {chart: pressedOf("chart"), unit: pressedOf("unit"), drawn: drawnChart(), folded: !document.querySelector("#main .res-usage details.use-context").open};
  press('[data-use-chart="table"]');
  await until(() => !drawnChart(), 6000);
  press('[data-use-unit="tokens"]');
  await until(() => !drawnChart() && pressedOf("unit").join() === "tokens", 6000);
  return {kept, reset: {chart: pressedOf("chart"), unit: pressedOf("unit"), drawn: drawnChart()}, overlaps: overlaps(), page: wide(), violations: window.e2eViolations || null};
})()"""


def probe(template: str) -> str:
    for key, value in {"@HELPERS@": base.HELPERS, "@READ@": res.READ, "@USE@": use.KIT, "@KIT@": KIT}.items():
        template = template.replace(key, value)
    return template


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestResourcesLayoutCharts(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        use.seed(self)

    def steps(self, browser: str) -> list[dict]:
        steps = []
        for width, height in SIZES:
            shot = OUT / f"{browser}-{width}"
            page = f"{self.base}?{width}-{int(time.time())}"
            steps += [
                {"width": width, "height": height, "url": f"{page}#resources", "wait": 1200, "probe": probe(LAYOUT), "shot": f"{shot}-layout.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(CHARTS), "shot": f"{shot}-charts.png"},
                {"width": width, "height": height, "url": f"{page}-reload#resources", "wait": 1200, "probe": probe(RELOADED), "shot": f"{shot}-reloaded.png"},
            ]
        return steps

    def check(self, data: dict) -> None:
        results = iter(data["results"])
        for width, _ in SIZES:
            layout, charts, reloaded = next(results), next(results), next(results)
            with self.subTest(width=width):
                self.assertNotIn("error", layout, layout)
                self.assertEqual(layout["folded"], {"present": True, "open": False})
                self.assertEqual(layout["overview"]["panels"], 5)
                self.assertEqual((layout["overview"]["overlaps"], layout["overview"]["escapes"]), ([], []), layout["overview"])
                self.assertEqual([entry["panel"] for entry in layout["single"]], [["resources-hardware"], ["resources-tokens"], ["resources-combined"], ["resources-accounts"], ["resources-usage"]])
                self.assertEqual([(entry["overlaps"], entry["escapes"]) for entry in layout["single"]], [([], [])] * 5)
                self.assertEqual(layout["page"], {"wide": False})
                self.assertEqual(w4.quiet(layout["violations"]), [])
                seen = charts["seen"]
                self.assertEqual([seen[chart]["drawn"] for chart in ("bars", "pie", "timeline")], [["bars", "tokens"], ["pie", "tokens"], ["timeline", "tokens"]])
                self.assertEqual((seen["bars"]["bars"], seen["pie"]["slices"], seen["timeline"]["bands"]), (3, 3, 3))
                self.assertAlmostEqual(sum(float(share) for share in seen["pie"]["shares"]), 100, delta=0.6)
                self.assertEqual(seen["timeline"]["chips"], 3)
                self.assertEqual([(seen[chart]["overlaps"], seen[chart]["escapes"]) for chart in seen], [([], [])] * 3)
                self.assertEqual(charts["timelineDollars"]["drawn"], ["timeline", "dollars"])
                self.assertTrue(all(label.startswith("$") for label in charts["timelineDollars"]["axis"]), charts["timelineDollars"])
                self.assertEqual(charts["dollars"]["drawn"], ["bars", "dollars"])
                self.assertTrue(all(value.startswith("$") for value in charts["dollars"]["values"]), charts["dollars"])
                self.assertTrue(charts["drilled"] and charts["sliced"] and charts["banded"], charts)
                self.assertEqual(charts["byAgent"], {"drawn": ["timeline", "dollars"], "bands": ["Skills", "Stage"]})
                self.assertEqual(charts["page"], {"wide": False})
                self.assertEqual(w4.quiet(charts["violations"]), [])
                self.assertNotIn("error", reloaded, reloaded)
                self.assertEqual(reloaded["kept"], {"chart": ["timeline"], "unit": ["dollars"], "drawn": ["timeline", "dollars"], "folded": True})
                self.assertEqual(reloaded["reset"], {"chart": ["table"], "unit": ["tokens"], "drawn": None})
                self.assertEqual(reloaded["overlaps"], [])
                self.assertEqual(w4.quiet(reloaded["violations"]), [])

    def test_chromium_keeps_every_resources_panel_apart_and_switches_the_usage_charts_at_two_sizes(self):
        data = self.drive(self.steps("chromium"), None, init=w4.GUARD)
        (OUT / "chromium-resources-layout-charts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data)

    @unittest.skipUnless(shutil.which(os.environ.get("FIREFOX", "firefox")), "no Firefox")
    def test_firefox_keeps_every_resources_panel_apart_and_switches_the_usage_charts_at_two_sizes(self):
        data = self.drive(self.steps("firefox"), None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"), init=w4.GUARD)
        (OUT / "firefox-resources-layout-charts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data)


if __name__ == "__main__":
    unittest.main()
