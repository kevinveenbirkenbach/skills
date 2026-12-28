from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_workbench_w4_e2e as w4
from hub_case import HubCase

OUT = Path(tempfile.gettempdir()) / "hub-411-shots"
ROWS = 120
HOLDS = ((30, 40, "median"), (60, 70, "median"), (90, 100, "max"))
LIMITS = {"hold": {"upper": {"median": 90, "max": 98}, "lower": {"median": 85, "max": 93}}, "light": {"upper": {"median": 88}, "lower": {"median": 83}}}
THERMAL = """(async () => {@HELPERS@
  const menu = await e2eWaits.until(() => {
    const node = document.querySelector("#page-tools .res-panels-menu");
    return node && node.querySelector('input[data-pick="thermal"]') ? node : null;
  }, 15000);
  if (!menu) {
    return {error: text(document.getElementById("main"))};
  }
  menu.open = true;
  const pick = menu.querySelector('input[data-pick="thermal"]');
  if (!pick.checked) {
    pick.click();
  }
  menu.open = false;
  const chart = () => document.querySelector('#main svg.res-chart[data-chart="thermal"]');
  if (!(await until(() => chart() && document.querySelector('#main .res-thermal-table tr[data-step="hold"]'), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  const hold = document.querySelector('#main .res-thermal-table tr[data-step="hold"]');
  const cell = (name) => text(hold.querySelector(`[data-cell="${name}"]`));
  return {
    series: all("#main svg.res-chart[data-chart=thermal] path.res-line").map((path) => path.dataset.series),
    limits: all("#main path.res-limit-step").map((path) => `${path.dataset.step} ${path.dataset.bound} ${path.dataset.metric}`).sort(),
    bands: all("#main rect.res-band").map((rect) => `${rect.dataset.band} ${rect.dataset.value}`),
    table: {starts: cell("starts"), share: cell("share"), by: Object.fromEntries(all('#main tr[data-step="hold"] [data-metric]').map((node) => [node.dataset.metric, node.dataset.count]))},
    violations: window.e2eViolations || null,
  };
})()"""


def held(index: int) -> tuple[int, int, str] | None:
    return next((hold for hold in HOLDS if hold[0] <= index < hold[1]), None)


def counts(index: int) -> dict:
    begun = [hold for hold in HOLDS if hold[0] <= index]
    seconds = sum(60 * (min(index + 1, end) - start) for start, end, _ in begun)
    return {"starts": {"hold": len(begun)}, "seconds": {"hold": seconds}, "by": {"hold": dict(Counter(metric for *_, metric in begun))}}


def expected() -> dict:
    """Returns:
        What the panel must show for the HOLDS feed, in the shape observed()
        reads from the probe.
    """
    changes = sum(held(index) != held(index - 1) for index in range(1, ROWS))
    return {
        "series": ["package", "min", "median", "max"],
        "limits": sorted(f"{step} {bound} {metric}" for step, bounds in LIMITS.items() for bound, metrics in bounds.items() for metric in metrics),
        "step bands": sum(bool(held(index)) and held(index) != held(index - 1) for index in range(ROWS)),
        "fan bands": 1 + changes,
        "starts": str(len(HOLDS)),
        "by": {metric: str(count) for metric, count in Counter(metric for *_, metric in HOLDS).items()},
        "share": f"{round(sum(end - start for start, end, _ in HOLDS) / (ROWS - 1) * 100)} %",
    }


def observed(found: dict) -> dict:
    bands = found["bands"]
    table = found["table"]
    return {"series": found["series"], "limits": found["limits"], "step bands": bands.count("step hold"), "fan bands": sum(band.startswith("fan ") for band in bands),
            "starts": table["starts"], "by": table["by"], "share": table["share"]}


@unittest.skipUnless(shutil.which("chromium"), "no Chromium")
class TestResourcesThermal(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.start = now - now % 60 - ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(index) for index in range(ROWS)]), encoding="utf-8")
        (folder / "tokens.jsonl").write_text("", encoding="utf-8")
        self.base = f"http://{self.host}/"

    def sample(self, index: int) -> dict:
        hold = held(index)
        cores = {"temp_c": 70 + index % 10, "temp_min_c": 60, "temp_median_c": 65 + index % 5, "temp_max_c": 75 + index % 7}
        thermal = {"thermal_step": "hold" if hold else "full", "thermal_limits": LIMITS, "thermal_counts": counts(index), "fan_stage": 2 if hold else 1}
        return {"t": self.start + index * 60, "disks": [], "cpu": 10, "ram": 20, "swap": 0, "load": 0.4, "gpus": [], "queue": {"waiting": 0, "active": 0}, **cores, **thermal}

    def steps(self, browser: str) -> list[dict]:
        return [{"width": width, "height": height, "url": f"{self.base}?{width}#resources", "probe": THERMAL.replace("@HELPERS@", base.HELPERS), "shot": f"{OUT / browser}-{width}-thermal.png"} for width, height in base.WIDTHS]

    def check(self, data: dict) -> None:
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(observed(found), expected())
                self.assertEqual(w4.quiet(found["violations"]), [])

    def test_chromium_draws_the_thermal_track_and_its_range_table_at_three_widths(self):
        data = self.drive(self.steps("chromium"), None, init=w4.GUARD)
        (OUT / "chromium-thermal.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data)


if __name__ == "__main__":
    unittest.main()
