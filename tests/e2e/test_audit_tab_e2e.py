from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base

AUDIT = """(async () => {@HELPERS@
  const list = await until(() => document.querySelector("#main .audit-list .audit-row"), 10000);
  if (!list) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const rows = () => all("#main .audit-row").map((row) => [row.dataset.seq, row.dataset.kind, row.classList.contains("broken")]);
  const first = rows();
  const warn = text(document.querySelector("#main .audit-warn"));
  const select = document.querySelector('#page-tools select[aria-label="Kind"]');
  select.value = "score.set";
  select.dispatchEvent(new Event("change"));
  await until(() => all("#main .audit-row").every((row) => row.dataset.kind === "score.set"), 5000);
  const filtered = rows();
  const opened = await wholeEntry(document.querySelector("#main .audit-row"));
  return {first, warn, filtered, payload: text(opened ? opened.querySelector(".audit-payload") : null), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
TILE = """(async () => {@HELPERS@
  await screenShown(8000);
  await ViewStore.update("home.pins", () => [{kind: Panels.PANEL, id: "stream/audit", w: 12, h: 6}]);
  const drawn = () => document.querySelector("#main .home-tile .audit-tab");
  const rows = () => all("#main .home-tile .audit-row").map((row) => row.dataset.seq);
  if (!(await until(() => rows().length, 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const [before, first] = [rows(), drawn()];
  const answered = window.fetch;
  window.fetch = (path, ...more) => (String(path).startsWith("/api/audit?") ? new Promise(() => null) : answered(path, ...more));
  await ViewStore.update("home.bar", (bars) => Panels.barToggle(bars, "panel:stream/audit"));
  const anew = await until(() => drawn() !== first, 8000);
  return {before, anew: Boolean(anew), after: rows()};
})()"""
DATA = """(async () => {@HELPERS@
  const stores = await until(() => all("#main .data-store").length ? all("#main .data-store") : null, 10000);
  if (!stores) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  stores.find((node) => node.dataset.store === "audit").click();
  await until(() => document.querySelector("#main .data-row"), 5000);
  return {tabs: await pagedAll(() => all("#main .data-store").map((node) => node.dataset.store)), heads: all("#main .data-grid thead tr:first-child th").map(text), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAuditTab(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        scores = {"Merge now": {"fix": {"value": 90, "reason": "tests"}}}
        options = [{"label": "Merge now", "description": ""}, {"label": "Wait", "description": ""}]
        for question in ("First?", "Second?"):
            result = self.tool("decision_request", {"question": question, "options": options, "agent": "Skills session", "recommended": "Merge now", "scores": scores})
            self.assertFalse(result["isError"], result)
        audit = self.httpd.hub.audit
        with sqlite3.connect(audit.file) as db:
            db.execute("DROP TRIGGER audit_no_update")
            db.execute("UPDATE audit SET payload = '{\"question\": \"Forged?\"}' WHERE seq = 3")

    def test_chromium_the_audit_tab_filters_opens_a_payload_and_flags_the_tampered_row_and_data_lists_the_databases(self):
        steps = [
            {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?audit#stream/audit", "wait": 1500, "probe": AUDIT.replace("@HELPERS@", base.HELPERS), "shot": self.shot("chromium-audit-tab")},
            {"width": 390, "height": 844, "url": f"http://localhost:{self.port}/?audit390#stream/audit", "wait": 1500, "probe": AUDIT.replace("@HELPERS@", base.HELPERS), "shot": self.shot("chromium-390-audit-tab")},
            {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?data#data", "wait": 1500, "probe": DATA.replace("@HELPERS@", base.HELPERS), "shot": self.shot("chromium-data-tab")},
        ]
        data = self.drive(steps, None)
        (base.OUT / "chromium-audit-tab.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        *audits, stored = data["results"]
        for found in audits:
            with self.subTest(found=str(found)[:120]):
                self.assertNotIn("error", found, found)
                self.assertEqual([seq for seq, _, _ in found["first"]], sorted((seq for seq, _, _ in found["first"]), key=int, reverse=True))
                self.assertEqual([seq for seq, _, broken in found["first"] if broken], ["3"])
                self.assertIn("breaks at row 3", found["warn"])
                self.assertTrue(found["filtered"] and all(kind == "score.set" for _, kind, _ in found["filtered"]), found)
                self.assertIn('"metric": "fix"', found["payload"])
                self.assertFalse(found["wide"], found)
        self.assertNotIn("error", stored, stored)
        self.assertEqual(stored["tabs"], ["audit", "gates", "review", "security-accepted", "aware", "flows", "people", "jobs", "register"])
        self.assertEqual(stored["heads"], ["seq", "ts", "kind", "actor", "item", "payload", "prev", "hash"])
        self.assertFalse(stored["wide"], stored)

    def test_chromium_a_home_tile_drawn_anew_shows_its_audit_rows_before_the_hub_answers(self):
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?tile#home", "wait": 1500, "probe": TILE.replace("@HELPERS@", base.HELPERS), "shot": self.shot("chromium-audit-tile")}
        found = self.drive([step], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["anew"], found)
        self.assertEqual(found["after"], found["before"])


if __name__ == "__main__":
    unittest.main()
