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
import test_resources_view_e2e as res
import test_workbench_w4_e2e as w4
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-070-shots")))
OPUS = "claude-opus-5-5"
DAY = 86400
WEEK = 7 * DAY
OLD_SKILL = "kvb-old"
KIT = """
  const box = () => document.querySelector("#main .res-usage");
  const rows = () => all("#main .res-usage tbody tr.use-row");
  const keys = () => rows().map((row) => row.dataset.key);
  const cells = (column) => rows().map((row) => text(row.querySelector(`[data-column="${column}"]`)));
  const group = () => document.querySelector("#main [data-usage-group]");
  const period = () => document.querySelector("#main [data-usage-period]");
  const choose = (select, value) => {
    select.value = value;
    select.dispatchEvent(new Event("change", {bubbles: true}));
  };
  const sortBy = (key) => document.querySelector(`#main .res-usage [data-sort="${key}"]`).click();
  const sorted = () => all("#main .res-usage [data-usage-table] thead th").map((th) => th.getAttribute("aria-sort"));
  const filters = () => all("#main .res-usage [data-filter]").map((node) => node.dataset.filter);
  const split = () => Boolean(document.querySelector("#main .res-usage [data-usage-split]"));
  const context = () => all("#main .res-usage [data-usage-context] tbody tr").map((row) => all("td", row).map((cell) => text(cell)));
  const rowOf = (key) => rows().find((row) => row.dataset.key === key);
  const wide = () => ({wide: document.documentElement.scrollWidth > innerWidth + 1});
"""
EXPLORE = """(async () => {@HELPERS@@READ@@KIT@
  if (!(await until(() => document.querySelector("#page-tools .res-panels-menu") && box(), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  await pickPanel("usage", true);
  if (!(await until(() => rows().length === 3, 8000))) {
    return {error: text(box())};
  }
  const bySkill = {group: group().value, keys: keys(), split: split(), context: context(), panels: panelsShown()};
  sortBy("cost");
  const byCost = {keys: keys(), costs: cells("cost"), sorted: sorted()};
  rowOf("kvb-help").click();
  const drilled = Boolean(await until(() => filters().join() === "skill" && keys().join() === "kvb-help", 6000));
  choose(group(), "tool");
  const regrouped = Boolean(await until(() => keys().join() === "Bash,Read," && split(), 6000));
  const byTool = {group: group().value, keys: keys(), shares: cells("share"), split: split(), filters: filters()};
  box().scrollIntoView({block: "start"});
  return {bySkill, byCost, drilled, switched: regrouped, byTool, page: wide(), violations: window.e2eViolations || null};
})()"""
RESET = """(async () => {@HELPERS@@READ@@KIT@
  document.querySelector('#main .res-usage [data-filter="skill"]').click();
  const cleared = Boolean(await until(() => !filters().length && keys().length === 4, 6000));
  const after = {keys: keys(), filters: filters()};
  await pickPanel("usage", false);
  return {cleared, after, panels: panelsShown(), page: wide(), violations: window.e2eViolations || null};
})()"""
PERIOD = """(async () => {@HELPERS@@READ@@KIT@
  const asked = [];
  const fetched = window.fetch;
  window.fetch = (url, options) => {
    if (String(url).startsWith("/api/usage?")) {
      asked.push({query: new URLSearchParams(String(url).split("?")[1]), at: Date.now() / 1000});
    }
    return fetched(url, options);
  };
  await pickPanel("usage", true);
  choose(group(), "skill");
  if (!(await until(() => keys().length === 3, 8000))) {
    return {error: text(box())};
  }
  const pick = async (seconds, done) => {
    const before = asked.length;
    choose(period(), String(seconds));
    const shown = Boolean(await until(() => asked.length > before && done(), 6000));
    const {query, at} = asked[asked.length - 1];
    return {shown, keys: [...keys()].sort(), query: {group: query.get("group"), minutes: Math.round((at - Number(query.get("since"))) / 60), until: query.has("until")}};
  };
  const week = await pick(@WEEK@, () => keys().includes("@OLD@"));
  const day = await pick(@DAY@, () => !keys().includes("@OLD@"));
  window.fetch = fetched;
  return {week, day, page: wide(), violations: window.e2eViolations || null};
})()"""


def probe(template: str) -> str:
    for key, value in {"@HELPERS@": base.HELPERS, "@READ@": res.READ, "@KIT@": KIT, "@WEEK@": str(WEEK), "@DAY@": str(DAY), "@OLD@": OLD_SKILL}.items():
        template = template.replace(key, value)
    return template


def seed(case: HubCase) -> None:
    """Args:
        case: a hub case whose sampler folder gets the samples, the four token
            rows of skills kvb-help and i8-test, a usage row of OLD_SKILL three
            days back that only a period longer than a day reaches, and the
            context row; it sets case.start and case.base.
    """
    now = int(time.time())
    case.start = now - now % 60 - w4.ROWS * 60
    hour = now - now % 3600 - 3600
    tokens = [
        {"t": hour, "agent": "Skills", "model": OPUS, "input": 1000, "output": 100, "cache_read": 3000, "cache_write": 0, "skill": "kvb-help", "tool": "Bash,Read"},
        {"t": hour, "agent": "Skills", "model": "claude-haiku-5-5", "input": 500, "output": 50, "cache_read": 0, "cache_write": 0, "skill": "kvb-help"},
        {"t": hour, "agent": "Stage", "model": OPUS, "input": 4000, "output": 1000, "cache_read": 0, "cache_write": 1000, "tool": "Edit"},
        {"t": hour, "agent": "Stage", "model": "mystery", "input": 50000, "output": 0, "cache_read": 0, "cache_write": 0, "skill": "i8-test", "tool": "Bash"},
    ]
    folder = case.kept / "resources"
    folder.mkdir()
    (folder / "samples.jsonl").write_text(case.jsonl([case.sample(index) for index in range(w4.ROWS)]), encoding="utf-8")
    (folder / "tokens.jsonl").write_text(case.jsonl([{name: value for name, value in row.items() if name not in ("skill", "tool")} for row in tokens]), encoding="utf-8")
    old = {"t": hour - 3 * DAY, "agent": "Skills", "model": OPUS, "input": 70, "output": 7, "cache_read": 0, "cache_write": 0, "skill": OLD_SKILL}
    (folder / "usage.jsonl").write_text(case.jsonl([old, *tokens]), encoding="utf-8")
    (folder / "context.jsonl").write_text(case.jsonl([{"t": hour - hour % DAY, "agent": "Skills", "turns": {"12": 1, "30": 2, "99": 1}, "compactions": 2}]), encoding="utf-8")
    case.base = f"http://{case.host}/"


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestResourcesUsage(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        seed(self)

    def steps(self, browser: str) -> list[dict]:
        steps = []
        for width, height in base.WIDTHS:
            shot = OUT / f"{browser}-{width}"
            steps += [
                {"width": width, "height": height, "url": f"{self.base}?{width}#resources", "probe": probe(EXPLORE), "shot": f"{shot}-usage.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(RESET), "shot": f"{shot}-usage-reset.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(PERIOD), "shot": f"{shot}-usage-period.png"},
            ]
        return steps

    def check(self, data: dict, browser: str) -> None:
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            explore, reset, period = next(results), next(results), next(results)
            with self.subTest(browser=browser, width=width):
                self.assertNotIn("error", explore, explore)
                by_skill = explore["bySkill"]
                self.assertEqual((by_skill["group"], by_skill["keys"], by_skill["split"]), ("skill", ["i8-test", "", "kvb-help"], False))
                self.assertEqual(by_skill["panels"][-2:], [["resources-usage", False], ["resources-github", True]])
                self.assertEqual([(row[1], row[2], row[5]) for row in by_skill["context"]], [("Skills", "4", "2")])
                self.assertEqual(explore["byCost"]["keys"], ["", "kvb-help", "i8-test"])
                self.assertEqual(explore["byCost"]["costs"], ["$0.04", "$0.01", "–"])
                self.assertEqual(explore["byCost"]["sorted"], ["none"] * 7 + ["descending", "none"])
                self.assertTrue(explore["drilled"], explore)
                self.assertTrue(explore["switched"], explore)
                self.assertEqual(explore["byTool"], {"group": "tool", "keys": ["Bash", "Read", ""], "shares": ["88.2 %", "88.2 %", "11.8 %"], "split": True, "filters": ["skill"]})
                self.assertEqual(explore["page"], {"wide": False})
                self.assertEqual(w4.quiet(explore["violations"]), [])
                self.assertTrue(reset["cleared"], reset)
                self.assertEqual(reset["after"], {"keys": ["Edit", "Read", "", "Bash"], "filters": []})
                self.assertEqual(reset["panels"][-2:], [["resources-usage", True], ["resources-github", True]])
                self.assertEqual(reset["page"], {"wide": False})
                self.assertEqual(w4.quiet(reset["violations"]), [])
                self.assertNotIn("error", period, period)
                day = ["", "i8-test", "kvb-help"]
                self.assertEqual(period["week"], {"shown": True, "keys": sorted([*day, OLD_SKILL]), "query": {"group": "skill", "minutes": WEEK // 60, "until": False}}, period)
                self.assertEqual(period["day"], {"shown": True, "keys": day, "query": {"group": "skill", "minutes": DAY // 60, "until": False}}, period)
                self.assertEqual(period["page"], {"wide": False})
                self.assertEqual(w4.quiet(period["violations"]), [])

    def test_chromium_groups_drills_down_and_sorts_the_usage_by_estimated_cost_at_three_widths(self):
        data = self.drive(self.steps("chromium"), None, init=w4.GUARD)
        (OUT / "chromium-resources-usage.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data, "chromium")

    def test_firefox_groups_drills_down_and_sorts_the_usage_by_estimated_cost_at_three_widths(self):
        data = self.drive(self.steps("firefox"), None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"), init=w4.GUARD)
        (OUT / "firefox-resources-usage.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "firefox")


if __name__ == "__main__":
    unittest.main()
