from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base

TRIGGER = "e2e-one-more"
BOX = """(async () => {@HELPERS@
  const stores = await until(() => (all("#main .data-store").length ? all("#main .data-store") : null), 10000);
  if (!stores) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  stores.find((node) => node.dataset.store === "audit").click();
  const rows = () => all("#main .data-row");
  await until(() => rows().length >= 200, 10000);
  await rest();
  const box = document.querySelector("#main .data-screen");
  const scroll = box.querySelector(".data-scroll");
  const rect = (node) => node.getBoundingClientRect();
  const head = rect(document.getElementById("head"));
  const dock = rect(document.getElementById("dock"));
  const fit = {above: Math.round(rect(box).top - head.bottom), below: Math.round(dock.top - rect(box).bottom), overflow: getComputedStyle(box).overflow,
    outside: rows().filter((row) => rect(row).top < rect(scroll).bottom && Math.min(rect(row).bottom, rect(scroll).bottom) > rect(box).bottom + 1).length};
  const target = rows()[20];
  scroll.scrollTop = target.offsetTop - box.querySelector("thead").offsetHeight;
  await rest();
  const th = rect(box.querySelector("thead th"));
  const sticky = Math.abs(th.top - rect(scroll).top) <= 2;
  const first = rows().find((row) => rect(row).top >= rect(scroll).top + box.querySelector("thead").offsetHeight - 2);
  const before = {key: first.dataset.key, top: Math.round(rect(first).top)};
  await fetch("/api/data?db=audit&table=audit&q=@TRIGGER@", {cache: "no-store"});
  const pill = await until(() => { const node = box.querySelector(".data-pill"); return node && !node.hidden ? node : null; }, 15000);
  const kept = box.querySelector(`.data-row[data-key="${before.key}"]`);
  const follow = {pill: pill ? text(pill) : null, top: kept ? Math.round(rect(kept).top) : null, before};
  if (pill) {
    pill.click();
    await until(() => scroll.scrollTop === 0, 5000);
  }
  follow.after = {top: scroll.scrollTop, hidden: box.querySelector(".data-pill").hidden};
  const shown = rows().length;
  scroll.scrollTop = scroll.scrollHeight;
  await until(() => rows().length > shown + 150, 10000);
  const older = {before: shown, after: rows().length};
  const filter = document.querySelector('#page-tools .data-filter-menu input[aria-label="Filter kind"]');
  filter.value = "decision.created";
  filter.dispatchEvent(new Event("input"));
  await until(() => rows().length && rows().every((row) => text(row).includes("decision.created")), 10000);
  const filtered = {rows: rows().length, items: rows().map((row) => text(row))};
  filter.value = "approval";
  filter.dispatchEvent(new Event("input"));
  await until(() => rows().length && rows().every((row) => text(row).includes("approval")), 10000);
  const gone = all("#main .data-row .data-gone").map((node) => text(node));
  const link = document.querySelector('#main .data-row a.data-link[data-target="card"]');
  const out = {fit, sticky, follow, older, filtered, gone, href: link ? link.getAttribute("href") : null};
  if (!link) {
    return out;
  }
  link.click();
  const card = await until(() => document.querySelector('#main .match-card.front[data-card="@CARD@"]'), 15000);
  out.card = Boolean(card);
  history.back();
  out.back = Boolean(await until(() => document.querySelector("#main .data-screen .data-row"), 10000));
  out.hash = location.hash;
  return out;
})()""".replace("@TRIGGER@", TRIGGER)
DEEP = """(async () => {@HELPERS@
  const linked = () => document.querySelector('#main .data-row[data-key="@KEY@"]');
  if (!(await until(linked, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const newest = () => document.querySelector("#main .data-row").dataset.key;
  const seat = () => (document.activeElement.closest(".data-row") || {dataset: {}}).dataset.key || null;
  await need("the focus on the linked row", () => seat() === linked().dataset.key);
  const drawn = linked();
  const before = newest();
  await fetch("/api/data?db=audit&table=audit&q=@TRIGGER@", {cache: "no-store"});
  if (!(await until(() => newest() !== before, 15000))) {
    return {error: "the new row did not arrive"};
  }
  const row = linked();
  const scroll = document.querySelector("#main .data-scroll").getBoundingClientRect();
  const box = row.getBoundingClientRect();
  return {expanded: row.getAttribute("aria-expanded"), landed: row.classList.contains("data-landed"), json: Boolean(document.querySelector("#main .data-drawer:not([hidden]) pre.audit-payload")),
    redrawn: row !== drawn, seat: seat(), seen: box.top >= scroll.top && box.bottom <= scroll.bottom, current: document.querySelector('#main .data-store[aria-current="true"]').dataset.store};
})()""".replace("@TRIGGER@", TRIGGER)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestDataBox(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        hub = self.httpd.hub
        result = self.tool("decision_request", {"question": "Ship?", "options": [{"label": "Yes", "description": ""}, {"label": "No", "description": ""}], "agent": "Skills session", "recommended": "Yes"})
        self.assertFalse(result["isError"], result)
        self.decision = result["structuredContent"]["id"]
        hub.audit.append("approval", "operator", json.dumps({"kind": "decision", "id": self.decision, "verb": "approve"}, sort_keys=True), {"title": "live"})
        hub.audit.append("approval", "operator", json.dumps({"kind": "review", "id": "0" * 16, "verb": "deny"}, sort_keys=True), {"title": "gone"})
        hub.audit.extend("bulk", "Skills", [(f"item:{number}", {"n": number}) for number in range(450)])
        self.old = next(row["seq"] for row in hub.audit.rows() if row["kind"] == "decision.created")
        original = hub.data_view

        def watched(query: dict[str, list[str]]) -> dict:
            if (query.get("q") or [""])[0] == TRIGGER:
                hub.audit.append("e2e.new", "Skills", "e2e:new", {})
            return original(query)

        patch = mock.patch.object(type(hub), "data_view", lambda _hub, query: watched(query))
        patch.start()
        self.addCleanup(patch.stop)

    def test_chromium_the_box_fits_follows_loads_older_filters_deep_links_and_links_out(self):
        card = f"decision:{self.decision}"
        steps = []
        for width, height in ((1366, 768), (390, 844)):
            steps.append({"width": width, "height": height, "url": f"http://localhost:{self.port}/?box{width}#data",
                          "probe": BOX.replace("@HELPERS@", base.HELPERS).replace("@CARD@", card), "shot": self.shot(f"{width}-data-box")})
            steps.append({"width": width, "height": height, "url": f"http://localhost:{self.port}/?deep{width}#data/audit/audit/{self.old}",
                          "probe": DEEP.replace("@HELPERS@", base.HELPERS).replace("@KEY@", str(self.old)), "shot": self.shot(f"{width}-data-deep-link")})
        data = self.drive(steps, None)
        (base.OUT / "chromium-data-box.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for index, found in enumerate(data["results"]):
            with self.subTest(step=index, found=str(found)[:160]):
                self.assertNotIn("error", found, found)
                if index % 2:
                    self.assertEqual((found["expanded"], found["landed"], found["json"], found["seen"], found["current"]), ("true", True, True, True, "audit"), found)
                    self.assertEqual((found["redrawn"], found["seat"]), (True, str(self.old)), found)
                    continue
                self.assertLessEqual(abs(found["fit"]["above"] - found["fit"]["below"]), 2, found["fit"])
                self.assertEqual((found["fit"]["overflow"], found["fit"]["outside"]), ("hidden", 0), found["fit"])
                self.assertTrue(found["sticky"], found)
                self.assertEqual(found["follow"]["pill"], "1 new ↑", found["follow"])
                self.assertLessEqual(abs(found["follow"]["top"] - found["follow"]["before"]["top"]), 1, found["follow"])
                self.assertEqual(found["follow"]["after"], {"top": 0, "hidden": True}, found["follow"])
                self.assertGreaterEqual(found["older"]["after"], 400, found["older"])
                self.assertEqual(found["filtered"]["rows"], 1, found["filtered"])
                self.assertIn(f"decision:{self.decision}", found["filtered"]["items"][0])
                self.assertEqual(found["gone"], ["0" * 16], found)
                self.assertEqual(found["href"], "#tasks/match", found)
                self.assertTrue(found["card"], found)
                self.assertTrue(found["back"], found)


if __name__ == "__main__":
    unittest.main()
