from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_accounts_inline_e2e as inline
import test_resources_accounts_e2e as acc
import test_resources_view_e2e as res
import test_workbench_w4_e2e as w4
from hub_case import HubCase

OUT = acc.OUT
CAL_KIT = """
  const view = (name) => box().querySelector(`[data-acc-view="${name}"]`);
  const span = (name) => (Funnel.open(Funnel.VIEW_CAT) ? document.querySelector(`#task-filter [data-funnel-widget="resources-accounts"][data-funnel-item="span-${name}"]`) : null);
  const headSwitch = () => box().querySelectorAll("[data-cal-span], .cal-range").length;
  const calRows = () => all("#main .res-accounts .cal-row[data-cal-account]").map((row) => [row.dataset.calAccount, row.classList.contains("cal-current")]);
  const segments = (id) => all(`#main .res-accounts [data-cal-account="${id}"] .cal-seg`).map((node) => ({kind: node.dataset.kind, seg: node.style.getPropertyValue("--seg"), tone: node.dataset.tone || null, x: parseFloat(node.style.getPropertyValue("--x")), title: node.title}));
  const marks = (id) => all(`#main .res-accounts [data-cal-account="${id}"] .cal-mark`).map((node) => [node.dataset.mark, Number(node.dataset.at), text(node)]);
  const styled = () => all("#main .res-accounts [style]").filter((node) => node.closest(".acc-cal") && !/^(--[\\w-]+: [^;]+;\\s*)+$/.test(node.getAttribute("style"))).length;
"""
CALENDAR = """(async () => {@HELPERS@@READ@@KIT@@CAL_KIT@
  if (!(await until(() => box() && view("calendar"), 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  const viewPressed = () => [view("table").getAttribute("aria-pressed"), view("calendar").getAttribute("aria-pressed")];
  const before = viewPressed();
  view("calendar").click();
  await until(() => calRows().length && span("month"), 6000);
  const month = {pressed: viewPressed(), rows: calRows(), spans: ["month", "quarter", "year"].map((name) => span(name).getAttribute("aria-pressed")), one: segments("@ONE@"), marks: marks("@ONE@"), styled: styled(), head: headSwitch()};
  const current = month.one.find((segment) => segment.kind === "current");
  const pace = {seg: current ? current.seg : null};
  span("year").click();
  await until(() => span("year") && span("year").getAttribute("aria-pressed") === "true", 6000);
  const year = {count: segments("@ONE@").length, spans: ["month", "quarter", "year"].map((name) => span(name).getAttribute("aria-pressed"))};
  box().querySelector("[data-forecast-toggle]").click();
  await until(() => segments("@ONE@").some((segment) => segment.kind === "future" && segment.seg), 6000);
  const forecast = segments("@ONE@").filter((segment) => segment.kind === "future").map((segment) => [segment.seg !== "", segment.tone]);
  return {before, month, pace, year, forecast, page: wide(), violations: window.e2eViolations || null};
})()"""
RELOAD = """(async () => {@HELPERS@@READ@@KIT@@CAL_KIT@
  if (!(await until(() => box() && calRows().length, 15000))) {
    return {error: text(box()) || text(document.getElementById("main"))};
  }
  const kept = {calendar: view("calendar").getAttribute("aria-pressed"), year: span("year").getAttribute("aria-pressed"), rows: calRows().length};
  view("table").click();
  const table = Boolean(await until(() => !calRows().length && box().querySelector("table.acc-table"), 6000));
  return {kept, table, page: wide(), violations: window.e2eViolations || null};
})()"""
DATE_SPAN = r"^.+ – .+: "


def probe(template: str, ids: dict[str, str]) -> str:
    names = {"@HELPERS@": base.HELPERS, "@READ@": res.READ, "@KIT@": acc.KIT, "@CAL_KIT@": CAL_KIT, **ids}
    for key, value in names.items():
        template = template.replace(key, value)
    return template


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAccountsCalendar(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        inline.TestAccountsInline.setUp(self)
        acc.read_by_the_host(self.kept / "resources", {acc.EMAIL: (4, 4.2)}, self.httpd.hub.accounts.ledger.listed()[0]["reset"])

    def steps(self, browser: str) -> list[dict]:
        width, height = base.WIDTHS[0]
        shot = OUT / f"{browser}-{width}"
        return [
            {"width": width, "height": height, "url": f"{self.base}?{width}#resources", "probe": probe(CALENDAR, self.ids), "shot": f"{shot}-accounts-calendar.png"},
            {"width": width, "height": height, "url": f"{self.base}?{width}-reload#resources", "probe": probe(RELOAD, self.ids), "shot": f"{shot}-accounts-calendar-reloaded.png"},
        ]

    def check(self, data: dict) -> None:
        found, reload = data["results"]
        one, two, three = self.ids["@ONE@"], self.ids["@TWO@"], self.ids["@THREE@"]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], ["true", "false"])
        month = found["month"]
        self.assertEqual(month["pressed"], ["false", "true"])
        self.assertEqual(month["rows"], [[one, True], [two, False]])
        self.assertNotIn(three, [row[0] for row in month["rows"]])
        self.assertEqual(month["spans"], ["true", "false", "false"])
        kinds = [segment["kind"] for segment in month["one"]]
        self.assertEqual(kinds.count("current"), 1)
        self.assertIn("past", kinds)
        self.assertTrue(all(segment["tone"] == "neutral" and segment["seg"] == "" for segment in month["one"] if segment["kind"] == "future"), month["one"])
        self.assertTrue(found["pace"]["seg"].startswith("oklch("), found["pace"])
        for segment in month["one"]:
            self.assertRegex(segment["title"], DATE_SPAN)
            self.assertIn("pace", segment["title"])
        self.assertEqual({kind for kind, _, _ in month["marks"]}, {"reset"})
        self.assertTrue(all(symbol == "⟳" for kind, _, symbol in month["marks"] if kind == "reset"))
        self.assertEqual((month["styled"], month["head"]), (0, 0))
        self.assertEqual(found["year"]["spans"], ["false", "false", "true"])
        self.assertGreater(found["year"]["count"], len(month["one"]))
        self.assertTrue(found["forecast"] and all(coloured and tone is None for coloured, tone in found["forecast"]), found["forecast"])
        self.assertEqual(found["page"], {"wide": False})
        self.assertEqual(w4.quiet(found["violations"]), [])
        self.assertNotIn("error", reload, reload)
        self.assertEqual(reload["kept"], {"calendar": "true", "year": "true", "rows": 2})
        self.assertTrue(reload["table"])
        self.assertEqual(w4.quiet(reload["violations"]), [])
        self.assertEqual(self.httpd.hub.settings.get()["accounts"]["view"], "table")
        self.assertEqual(self.httpd.hub.settings.get()["accounts"]["span"], "year")

    def test_chromium_switches_to_the_calendar_changes_the_span_and_checks_marks_and_colours(self):
        data = self.drive(self.steps("chromium"), None, init=w4.GUARD)
        (OUT / "chromium-accounts-calendar.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data)


if __name__ == "__main__":
    unittest.main()
