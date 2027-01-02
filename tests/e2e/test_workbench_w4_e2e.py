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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "workbench-w4-shots")))
GPU = "0000:01:00.0"
ROWS = 360
WAITED = (120, 180)
ASLEEP = 180
UNREAD = (300, 320)
PANELS = {"resources-hardware": "Hardware: disks, CPU, RAM, swap, GPU, VRAM, CPU temperature, clock and throughput", "resources-tokens": "Tokens per agent", "resources-accounts": "Accounts"}
GUARD = """() => {
  window.e2eViolations = [];
  document.addEventListener("securitypolicyviolation", (event) => window.e2eViolations.push(`${event.violatedDirective} ${event.blockedURI}`));
}"""
CHARTS = """(async () => {@HELPERS@@UNLABELLED@
  const counted = () => text(document.querySelector('#page-tools [aria-label="Samples"]'));
  if (!(await until(() => all("#main svg.res-chart").length === 2 && counted() === "@ROWS@", 15000))) {
    return {error: text(document.getElementById("main")), count: counted()};
  }
  await rest();
  const charts = all("#main svg.res-chart");
  const number = (node, key) => Number(node.dataset[key]);
  const attr = (node, key) => Number(node.getAttribute(key));
  const stacks = {};
  for (const rect of all("#main rect.res-bar")) {
    (stacks[rect.dataset.t] = stacks[rect.dataset.t] || []).push({agent: rect.dataset.agent, y: attr(rect, "y"), height: attr(rect, "height")});
  }
  const piles = Object.values(stacks).map((parts) => parts.sort((a, b) => b.y - a.y));
  const labelled = (node) => (node ? [node.getAttribute("title") || node.getAttribute("data-tip"), node.getAttribute("aria-label")] : null);
  return {
    panels: all("#main .res-panel[data-panel]:not([hidden])").map((panel) => panel.dataset.panel),
    axes: [...new Set(charts.map((chart) => `${chart.dataset.from}|${chart.dataset.to}`))],
    since: number(charts[0], "from"),
    bands: charts.filter((chart) => chart.dataset.chart === "hardware").map((chart) => {
      const [idle, saturated] = [chart.querySelector("rect.band.idle"), chart.querySelector("rect.band.saturated")];
      return [chart.dataset.chart, attr(idle, "height") / attr(saturated, "height"), attr(idle, "y") > attr(saturated, "y")];
    }),
    series: charts.map((chart) => [chart.dataset.chart, [...new Set(all("path.res-line", chart).map((path) => `${path.dataset.series}|${path.dataset.kind}`))]]),
    waits: all("#main rect.res-mark.wait").map((rect) => [number(rect, "from"), number(rect, "to"), number(rect, "peak")]),
    asleep: all("#main rect.res-mark.asleep").map((rect) => [number(rect, "from"), number(rect, "to")]),
    unknown: all("#main rect.res-mark.unknown").map((rect) => [number(rect, "from"), number(rect, "to")]),
    agents: [...new Set(all("#main rect.res-bar").map((rect) => rect.dataset.agent))].sort(),
    bottoms: [...new Set(piles.map((parts) => parts[0].agent))],
    stacked: piles.every((parts) => parts.every((part, index) => !index || Math.abs(part.y + part.height - parts[index - 1].y) < 0.2)),
    legend: all("#main .res-hardware .legend-chip.k-host").map(text),
    labels: {tab: labelled(document.getElementById("tab-resources")), reload: labelled(document.querySelector('#page-tools [aria-label="Reload"]')), titles: all("#main .res-panel:not([hidden]) .res-title").map(labelled)},
    unlabelled: unlabelled(document.getElementById("main")),
    plots: all("#main .res-panel:not([hidden]) .res-plot").map((plot) => plot.getBoundingClientRect().height > 20),
    tall: document.documentElement.scrollHeight > innerHeight,
    wide: document.documentElement.scrollWidth > innerWidth + 1,
    violations: window.e2eViolations || null,
  };
})()"""
KEY = """(async () => {@HELPERS@
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "6", bubbles: true}));
  const opened = Boolean(await until(() => location.hash === "#resources/overview" && document.querySelector("#main svg.res-chart"), 8000));
  return {opened, current: document.getElementById("tab-resources").getAttribute("aria-current")};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@UNLABELLED@", base.UNLABELLED).replace("@ROWS@", str(ROWS))


def quiet(found: list[str] | None) -> list[str] | None:
    return None if found is None else [seen for seen in found if not seen.endswith("/favicon.ico")]


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestWorkbenchResources(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        folder = self.sampled(ROWS)
        hour = self.start - self.start % 3600
        tokens = [{"t": hour + step * 3600, "agent": "Skills", "model": "claude-opus-5-5", "input": 1000 * (step + 1), "output": 500, "cache_read": 20000, "cache_write": 1000} for step in range(7)]
        tokens += [{"t": hour + step * 3600, "agent": "Stage", "model": "claude-haiku-4-5", "input": 200, "output": 100, "cache_read": 3000, "cache_write": 0} for step in range(0, 7, 2)]
        (folder / "tokens.jsonl").write_text(self.jsonl([row for row in tokens if row["t"] <= time.time()]), encoding="utf-8")
        self.base = f"http://{self.host}/"

    def sampled(self, rows: int) -> Path:
        """Writes one sample for each of the last minutes, as many as rows.

        Returns:
            The folder the hub reads them from.
        """
        now = int(time.time())
        self.start = now - now % 60 - rows * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(index) for index in range(rows)]), encoding="utf-8")
        return folder

    def sample(self, index: int) -> dict:
        waited, saturated = WAITED[0] <= index < WAITED[1], WAITED[1] <= index < WAITED[1] + 60
        cpu, ram, waiting = (25, 35, 2) if waited else (95, 60, 1) if saturated else (10, 20, 0) if index < WAITED[0] else (60, 55, 0)
        gpu = {"name": GPU, "asleep": True} if index < ASLEEP else {"name": GPU, "util": None, "vram_used": None, "vram_total": None} if UNREAD[0] <= index < UNREAD[1] else {"name": GPU, "util": 50, "vram_used": 2048 << 20, "vram_total": 8192 << 20}
        root = 950 if index >= ROWS - 60 else 400
        disks = [{"mount": "/", "used": root << 30, "total": 1000 << 30}, {"mount": "/boot/efi", "used": 3 << 20, "total": 100 << 20}]
        return {"t": self.start + index * 60, "disks": disks, "cpu": cpu, "ram": ram, "swap": 5, "load": cpu / 25, "gpus": [gpu], "queue": {"waiting": waiting, "active": 1}}

    def steps(self, browser: str) -> list[dict]:
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}#resources", "probe": probe(CHARTS), "shot": str(OUT / f"{browser}-{width}-resources.png")} for width, height in base.WIDTHS]
        steps.append({"width": 1366, "height": 768, "url": f"{self.base}?key#stream", "probe": probe(KEY), "shot": None})
        return steps

    def check(self, data: dict, browser: str) -> None:
        results = data["results"]
        for (width, _), found in zip(base.WIDTHS, results, strict=False):
            with self.subTest(browser=browser, width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["panels"], list(PANELS))
                self.assertEqual(len(found["axes"]), 1, found["axes"])
                self.assertLess(abs(found["since"] - (time.time() - 86400)), 600)
                self.assertEqual([(panel, lower) for panel, _, lower in found["bands"]], [("hardware", True)])
                for panel, ratio, _ in found["bands"]:
                    self.assertAlmostEqual(ratio, 3, delta=0.2, msg=panel)
                self.assertEqual(found["series"], [["hardware", ["/|disk", "/boot/efi|disk", "CPU|host", "RAM|host", "Swap|host", f"{GPU}|util", f"{GPU}|vram"]], ["tokens", []]])
                self.assertEqual(found["waits"], [[self.start + WAITED[0] * 60, self.start + WAITED[1] * 60, 2]])
                self.assertEqual(found["asleep"], [[self.start, self.start + ASLEEP * 60]])
                self.assertEqual(found["unknown"], [[self.start + UNREAD[0] * 60, self.start + UNREAD[1] * 60]])
                self.assertEqual((found["agents"], found["bottoms"], found["stacked"]), (["Skills", "Stage"], ["Skills"], True))
                self.assertEqual(found["legend"], ["CPU 60 %", "RAM 55 %", "Swap 5 %"])
                self.assertEqual(found["labels"], {"tab": ["Resources · G R or 6", "Resources"], "reload": ["Reload: read the sampler files, the accounts and the usage again · R", "Reload"], "titles": [[name, name] for name in PANELS.values()]})
                self.assertEqual((found["unlabelled"], found["plots"]), ([], [True] * 2))
                self.assertEqual((found["tall"], found["wide"]), (False, False), "the page scrolls")
                self.assertEqual(quiet(found["violations"]), [])
        self.assertEqual(results[len(base.WIDTHS)], {"opened": True, "current": "page"})

    def test_chromium_draws_the_resources_charts_from_the_sampler_files_at_three_widths(self):
        data = self.drive(self.steps("chromium"), None, init=GUARD)
        (OUT / "chromium-resources.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data, "chromium")

    def test_firefox_draws_the_resources_charts_from_the_sampler_files_at_three_widths(self):
        data = self.drive(self.steps("firefox"), None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"), init=GUARD)
        (OUT / "firefox-resources.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "firefox")


if __name__ == "__main__":
    unittest.main()
