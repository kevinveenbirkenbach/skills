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

DATA = """(async () => {@HELPERS@
  const tab = await until(() => document.getElementById("tab-data"), 10000);
  if (!tab) {
    return {error: "no data tab"};
  }
  const button = {label: tab.getAttribute("aria-label"), text: tab.textContent.trim(), icon: tab.querySelector("use") ? tab.querySelector("use").getAttribute("href") : ""};
  tab.click();
  if (!(await until(() => all("#main .data-store").length, 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const names = await pagedAll(() => all("#main .data-store").map((node) => node.dataset.store));
  const stores = all("#main .data-store");
  stores.find((node) => node.dataset.store === "audit").click();
  const row = await until(() => document.querySelector("#main .data-row"), 5000);
  if (!row) {
    return {error: "no audit row"};
  }
  const grid = document.querySelector("#main .data-grid");
  const overflows = () => grid.scrollWidth > grid.parentElement.clientWidth + 1;
  const fits = !overflows();
  const folded = all("#main .data-grid thead th.data-fold").length;
  const widthOf = (th) => Math.round(th.getBoundingClientRect().width);
  const keyHeads = all("#main .data-grid thead th:not(.data-fold):not(.data-wide)");
  const foldHeads = all("#main .data-grid thead th.data-fold");
  const widths = {key: Math.min(...keyHeads.map(widthOf)), fold: Math.max(...foldHeads.map(widthOf))};
  const column = foldHeads[0].dataset.column;
  const head = () => document.querySelector(`#main .data-grid thead th[data-column="${column}"]`);
  head().querySelector("button.data-col").click();
  await until(() => head().classList.contains("data-wide"), 3000);
  const widened = {wide: head().classList.contains("data-wide"), expanded: head().querySelector("button").getAttribute("aria-expanded"), width: widthOf(head()), cells: all("#main .data-row td:not(.data-folded)").length > 0, overflows: overflows()};
  head().querySelector("button.data-col").click();
  await until(() => head().classList.contains("data-fold"), 3000);
  const collapsed = {fold: head().classList.contains("data-fold"), expanded: head().querySelector("button").getAttribute("aria-expanded"), overflows: overflows()};
  (await until(() => document.querySelector("#main .data-row"), 3000)).click();
  const pre = await until(() => document.querySelector("#main .data-drawer:not([hidden]) pre.audit-payload"), 5000);
  const opened = pre ? JSON.parse(pre.textContent) : null;
  const fields = all("#main .data-drawer [data-drawer-field]").map((node) => node.dataset.drawerField);
  const tsField = () => document.querySelector('#main .data-drawer [data-drawer-field="ts"]');
  const readable = {button: Boolean(tsField().querySelector(".data-time")), numeric: /^\\d+(\\.\\d+)?$/.test(text(tsField()))};
  Funnel.open(Funnel.VIEW_CAT);
  const rawItem = () => document.querySelector('#task-filter [data-funnel-widget="data"][data-funnel-item="raw-time"]');
  rawItem().click();
  await until(() => tsField() && !tsField().querySelector(".data-time"), 3000);
  const raw = {pressed: rawItem() ? rawItem().getAttribute("aria-pressed") : null, button: Boolean(tsField().querySelector(".data-time")), numeric: /^\\d+(\\.\\d+)?$/.test(text(tsField()))};
  rawItem().click();
  await until(() => tsField() && tsField().querySelector(".data-time"), 3000);
  document.getElementById("task-filter").open = false;
  document.querySelector('#main .data-drawer button[aria-label="Close the row"]').click();
  const closed = await until(() => document.querySelector("#main .data-drawer[hidden]") && document.querySelector('#main .data-row[aria-expanded="false"]'), 3000);
  head().querySelector("button.data-col").click();
  await until(() => head().classList.contains("data-wide"), 3000);
  const shown = all("#main .data-row").map((node) => node.dataset.key);
  const searchField = () => document.querySelector('#page-tools input[aria-label="Search the rows"]');
  const escape = async (place) => {
    all("#main .data-row")[0].click();
    await until(() => document.querySelector("#main .data-drawer:not([hidden])"), 3000);
    if (place === "body") {
      document.activeElement.blur();
    } else if (place === "field") {
      searchField().focus();
    }
    const from = document.activeElement;
    from.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
    const shut = await until(() => document.querySelector("#main .data-drawer[hidden]"), 3000);
    return {from: from.matches(".data-row") ? "row" : from.tagName, shut: Boolean(shut), wide: head().classList.contains("data-wide"),
      kept: shown.every((key) => all("#main .data-row").some((node) => node.dataset.key === key)), expanded: all('#main .data-row[aria-expanded="true"]').length};
  };
  const escaped = [await escape("row"), await escape("body"), await escape("field")];
  head().querySelector("button.data-col").click();
  await until(() => head().classList.contains("data-fold"), 3000);
  const search = searchField();
  const menu = document.querySelector("#page-tools details.data-filter-menu");
  const filterMenu = {beside: Boolean(menu) && menu.parentElement === (search.closest(".mic-frame") || search).parentElement, label: menu ? text(menu.querySelector("summary")) : null, inputs: menu ? all("input.data-filter", menu).length : 0, searches: all('#page-tools input[type="search"]').filter((node) => !node.closest("details")).length};
  search.value = "score.set";
  search.dispatchEvent(new Event("input"));
  await until(() => all("#main .data-row").length && all("#main .data-row").every((node) => text(node).includes("score.set")), 5000);
  const searched = all("#main .data-row").map((node) => text(node));
  const sticky = getComputedStyle(document.querySelector("#main .data-grid thead th")).position;
  const missing = stores.find((node) => node.dataset.store === "gates");
  return {
    button, current: location.hash, stores: names, missing: missing ? text(missing) : "",
    opened, fields, fits, folded, keys: keyHeads.length, widths, widened, collapsed, readable, raw, closed: Boolean(closed), escaped, filterMenu, searched, sticky, nulls: /\\bnull\\b/.test(document.body.innerText), wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""
STREAM = """(async () => {@HELPERS@
  if (!(await until(() => document.querySelector("#main .audit-list .audit-row"), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  return {
    subs: Nav.subViews("stream", null).map((entry) => [entry.path, entry.label]), current: document.getElementById("tab-stream").getAttribute("aria-current"),
    controls: Boolean(document.getElementById("tab-rules")),
    nav: all('#tabs [id^="tab-"]').map((node) => node.getAttribute("aria-label")), audit: Boolean(document.getElementById("tab-audit")),
    rows: all("#main .audit-list .audit-row").length, nulls: /\\bnull\\b/.test(document.body.innerText),
  };
})()"""
SURFACES = """(async () => {@HELPERS@
  const tokens = Ambience.THEMES["@MODE@"];
  for (const [name, value] of Object.entries(tokens)) {
    document.documentElement.style.setProperty(`--${name}`, value);
  }
  (await until(() => document.getElementById("tab-data"), 10000)).click();
  (await until(() => all("#main .data-store").find((node) => node.dataset.store === "audit"), 10000)).click();
  (await until(() => document.querySelector("#main .data-row"), 5000)).click();
  await until(() => document.querySelector("#main .data-drawer:not([hidden])"), 5000);
  const menu = document.querySelector("#page-tools details.data-filter-menu");
  menu.open = true;
  const paint = (selector) => {
    const node = document.querySelector(selector);
    return node ? getComputedStyle(node).backgroundColor : "missing";
  };
  const tone = (value) => {
    const probe = document.createElement("i");
    probe.style.color = value;
    document.body.append(probe);
    const color = getComputedStyle(probe).color;
    probe.remove();
    return color;
  };
  const link = document.querySelector("#main a.data-link");
  const found = {panel: tone(tokens.panel), accent: tone(tokens.accent), link: link ? getComputedStyle(link).color : "missing", screen: paint("#main .data-screen"), head: paint("#main .data-grid thead th"), drawer: paint("#main .data-drawer:not([hidden])"), filters: paint("#page-tools .data-filter-list")};
  menu.open = false;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestDataTab(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        scores = {"Merge now": {"fix": {"value": 90, "reason": "tests"}}}
        options = [{"label": "Merge now", "description": ""}, {"label": "Wait", "description": ""}]
        result = self.tool("decision_request", {"question": "Ship?", "options": options, "agent": "Skills session", "recommended": "Merge now", "scores": scores})
        self.assertFalse(result["isError"], result)

    def test_chromium_the_data_tab_opens_a_store_folds_columns_opens_a_row_drawer_and_never_shows_null_and_stream_has_three_sub_tabs(self):
        steps = []
        for width, height in ((1366, 768), (390, 844)):
            steps.append({"width": width, "height": height, "url": f"http://localhost:{self.port}/?d{width}#home", "wait": 1500, "probe": DATA.replace("@HELPERS@", base.HELPERS), "shot": self.shot(f"chromium-{width}-data-tab")})
        steps.append({"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?s#stream/audit", "wait": 1500, "probe": STREAM.replace("@HELPERS@", base.HELPERS), "shot": self.shot("chromium-stream-sub-tabs")})
        data = self.drive(steps, None)
        (base.OUT / "chromium-data-tab.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        *tabs, stream = data["results"]
        for found in tabs:
            with self.subTest(found=str(found)[:120]):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["button"], {"label": "Data", "text": "", "icon": "#bi-database"})
                self.assertEqual(found["current"], "#data")
                self.assertEqual(found["stores"], ["audit", "gates", "review", "security-accepted", "aware", "flows", "people", "jobs", "register"])
                self.assertIn("kvb-check-gate gates.py creates it", found["missing"])
                self.assertEqual(sorted(found["opened"]), ["actor", "hash", "item", "kind", "payload", "prev", "seq", "ts"])
                self.assertEqual(sorted(found["fields"]), ["actor", "hash", "item", "kind", "payload", "prev", "seq", "ts"])
                self.assertEqual((found["fits"], found["folded"], found["keys"]), (True, 5, 3), found)
                self.assertLess(found["widths"]["fold"], found["widths"]["key"], found)
                self.assertEqual({key: found["widened"][key] for key in ("wide", "expanded", "cells", "overflows")}, {"wide": True, "expanded": "true", "cells": True, "overflows": False}, found)
                self.assertGreater(found["widened"]["width"], found["widths"]["fold"], found)
                self.assertEqual(found["collapsed"], {"fold": True, "expanded": "false", "overflows": False}, found)
                self.assertEqual((found["readable"], found["raw"], found["closed"]), ({"button": True, "numeric": False}, {"pressed": "true", "button": False, "numeric": True}, True), found)
                kept = {"shut": True, "wide": True, "kept": True, "expanded": 0}
                self.assertEqual(found["escaped"], [{"from": "row", **kept}, {"from": "BODY", **kept}, {"from": "INPUT", **kept}], found)
                self.assertEqual({key: found["filterMenu"][key] for key in ("beside", "inputs", "searches")}, {"beside": True, "inputs": 8, "searches": 1}, found)
                self.assertTrue(found["filterMenu"]["label"].startswith("Column filters"), found)
                self.assertTrue(found["searched"] and all("score.set" in row for row in found["searched"]), found)
                self.assertEqual(found["sticky"], "sticky")
                self.assertFalse(found["nulls"], found)
                self.assertFalse(found["wide"], found)
        self.assertNotIn("error", stream, stream)
        self.assertIn(["audit", "Audit"], stream["subs"], stream)
        self.assertEqual((stream["current"], stream["controls"]), ("page", True), stream)
        self.assertNotIn("Audit", stream["nav"])
        self.assertFalse(stream["audit"])
        self.assertGreater(stream["rows"], 0)
        self.assertFalse(stream["nulls"], stream)

    def test_chromium_the_data_surfaces_are_solid_in_the_panel_colour_and_links_take_the_accent_in_both_modes(self):
        steps = [{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{mode}#home", "wait": 1500, "probe": SURFACES.replace("@HELPERS@", base.HELPERS).replace("@MODE@", mode), "shot": self.shot(f"chromium-data-surfaces-{mode}")} for mode in ("light", "dark")]
        for mode, found in zip(("light", "dark"), self.drive(steps, None)["results"]):
            with self.subTest(mode=mode):
                self.assertNotIn("error", found, found)
                self.assertEqual({key: found[key] for key in ("screen", "head", "drawer", "filters")}, dict.fromkeys(("screen", "head", "drawer", "filters"), found["panel"]), found)
                self.assertEqual(found["link"], found["accent"], found)


if __name__ == "__main__":
    unittest.main()
