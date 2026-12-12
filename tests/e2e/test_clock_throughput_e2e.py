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
import test_design_standard_e2e as design
import test_workbench_w4_e2e as w4
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-314-shots")))
READINGS = {"clock_mhz": 3449.0, "clock_max_mhz": 4600.0, "temp_c": 86.0, "throughput_pct": 37.4}
SHOWN = {"clock": "3.4 GHz", "temp": "86 °C", "throughput": "37 %"}
LINE = "machine:clock"
KEPT = ["machine:temp", "machine:throughput"]
GAUGES = """(async () => {@HELPERS@@DESIGN@
  const ids = @IDS@;
  const value = (id) => text(document.querySelector(`#main .mach-gauge[data-gauge="${id}"] .mach-value`));
  if (!(await until(() => ids.every((id) => value(id) && value(id) !== "–"), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(400);
  const gauges = Object.fromEntries(ids.map((id) => {
    const node = document.querySelector(`#main .mach-gauge[data-gauge="${id}"]`);
    const tip = node.getAttribute("data-tip") || "";
    const unit = value(id).split(" ").slice(1).join(" ");
    return [id, {value: value(id), source: /\\/(sys|proc)\\/\\S+/.test(tip), unit: unit !== "" && tip.includes(unit), label: Boolean(node.getAttribute("aria-label")), spoken: node.getAttribute("aria-valuetext") === value(id)}];
  }));
  const names = all("#main .mach-gauge .mach-name").map((node) => lineCount(node));
  return {gauges, names, findings: designFindings().filter((finding) => finding.area === "view"), violations: window.e2eViolations || null};
})()"""
TOGGLE = """(async () => {@HELPERS@@DESIGN@
  const chip = () => document.querySelector('#main .res-hardware .legend-chip[data-chip="@LINE@"]');
  const drawn = (id) => Boolean(document.querySelector(`#main svg.res-chart[data-chart="hardware"] path.res-line[data-id="${id}"]`));
  const stored = async () => (await (await fetch("/api/view", {cache: "no-store"})).json()).resources.hidden;
  const storedUntil = async (test, ms) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (test(await stored())) {
        return true;
      }
      await sleep(200);
    }
    return false;
  };
  if (!(await until(() => chip() && document.querySelector('#main svg.res-chart[data-chart="hardware"]'), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(300);
  const seen = () => ({pressed: chip().getAttribute("aria-pressed"), line: drawn("@LINE@"), kept: @KEPT@.map(drawn)});
  const before = seen();
  const chips = all("#main .res-hardware .legend-chip.k-machine").map((node) => lineCount(node));
  const fits = {@FITS@};
  if (!@FLIP@) {
    return {before, chips, wide: fits.wide, violations: window.e2eViolations || null};
  }
  const hide = before.pressed === "true";
  chip().click();
  const saved = await storedUntil((hidden) => hidden.includes("@LINE@") === hide, 4000);
  const redrawn = Boolean(await until(() => drawn("@LINE@") !== hide, 4000));
  await sleep(400);
  return {before, chips, wide: fits.wide, saved, redrawn, after: seen(), violations: window.e2eViolations || null};
})()"""


def probe(template: str, flip: bool) -> str:
    names = {"@HELPERS@": base.HELPERS, "@DESIGN@": design.DESIGN, "@IDS@": json.dumps(list(SHOWN)), "@LINE@": LINE, "@KEPT@": json.dumps(KEPT), "@FLIP@": json.dumps(flip), "@FITS@": base.FITS}
    for key, value in names.items():
        template = template.replace(key, value)
    return template


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestClockThroughput(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.start = now - now % 60 - w4.ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([{**self.sample(index), **READINGS} for index in range(w4.ROWS)]), encoding="utf-8")
        (folder / "tokens.jsonl").write_text("", encoding="utf-8")
        self.base = f"http://{self.host}/"

    def gauges(self, driver: str, binary: str) -> list[dict]:
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}-gauges#resources/machine", "wait": 1500, "probe": probe(GAUGES, False), "shot": str(OUT / f"{Path(driver).stem}-{width}-machine.png")}
                 for width, height in design.WIDTHS]
        return self.drive(steps, None, driver, binary, init=w4.GUARD)["results"]

    def toggles(self, driver: str, binary: str) -> list[dict]:
        width, height = design.WIDTHS[0]
        step = {"width": width, "height": height, "wait": 1500}
        steps = [{**step, "url": f"{self.base}?{width}-{name}#resources/overview", "probe": probe(TOGGLE, flip), "shot": str(OUT / f"{Path(driver).stem}-{width}-{name}.png")}
                 for name, flip in (("hide", True), ("reload-show", True), ("reload", False))]
        return self.drive(steps, None, driver, binary, init=w4.GUARD)["results"]

    def check_gauges(self, results: list[dict]) -> None:
        for (width, _), found in zip(design.WIDTHS, results, strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual({key: entry["value"] for key, entry in found["gauges"].items()}, SHOWN)
                self.assertEqual([key for key, entry in found["gauges"].items() if not (entry["source"] and entry["unit"] and entry["label"] and entry["spoken"])], [])
                self.assertTrue(found["names"])
                self.assertEqual(set(found["names"]), {1})
                self.assertEqual(found["findings"], [])
                self.assertEqual(w4.quiet(found["violations"]), [])

    def check_toggles(self, results: list[dict]) -> None:
        hidden, shown, kept = results
        for found in results:
            self.assertNotIn("error", found, found)
            self.assertEqual(found["before"]["kept"], [True] * len(KEPT))
            self.assertEqual(set(found["chips"]), {1})
            self.assertFalse(found["wide"])
            self.assertEqual(w4.quiet(found["violations"]), [])
        self.assertEqual(hidden["before"], {"pressed": "true", "line": True, "kept": [True] * len(KEPT)})
        self.assertEqual((hidden["saved"], hidden["redrawn"], hidden["after"]), (True, True, {"pressed": "false", "line": False, "kept": [True] * len(KEPT)}))
        self.assertEqual(shown["before"], {"pressed": "false", "line": False, "kept": [True] * len(KEPT)})
        self.assertEqual((shown["saved"], shown["redrawn"], shown["after"]), (True, True, {"pressed": "true", "line": True, "kept": [True] * len(KEPT)}))
        self.assertEqual(kept["before"], {"pressed": "true", "line": True, "kept": [True] * len(KEPT)})

    def test_chromium_shows_the_gauges_and_keeps_a_hidden_line_over_a_reload(self):
        chromium = os.environ.get("CHROMIUM", "chromium")
        self.check_gauges(self.gauges("cdp.mjs", chromium))
        self.check_toggles(self.toggles("cdp.mjs", chromium))

    def test_firefox_shows_the_gauges_and_keeps_a_hidden_line_over_a_reload(self):
        firefox = os.environ.get("FIREFOX", "firefox")
        self.check_gauges(self.gauges("bidi.mjs", firefox))
        self.check_toggles(self.toggles("bidi.mjs", firefox))


if __name__ == "__main__":
    unittest.main()
