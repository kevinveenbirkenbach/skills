from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import NAV

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-253-shots")))
MODES = ((1366, 768, False), (390, 844, True))
FLYOUT_TABS = """
const N = require(process.argv[1]);
console.log(JSON.stringify(N.TABS.map(([tab]) => tab).filter((tab) => N.subViews(tab).length)));
"""
OPEN_MS = 200
PRESS_MS = (500, 900)
JOIN_PX = 0.5
ROW_GAP_PX = 4
APART_PX = 4
CONTROL_ROW = ("overview", "tools", "rules", "schedules", "models", "agents", "notes", "circles", "diffs", "keys", "machine", "strip")
RULE_ROW = ("rules/signed", "rules/skips", "rules/dialogs", "rules/settings", "rules/patterns", "rules/groups", "rules/limits", "rules/sets", "rules/routing")
CONTROLS = "rules"
BRANCH, BRANCH_LABEL = "rules", "Rules"
SAMPLE_ROWS = {CONTROLS: CONTROL_ROW, "resources": ("overview", "machine", "daily")}
GALAXY_LOW ='() => window.localStorage.setItem("kvb-orchestrator.galaxy-quality", JSON.stringify("low"))'
OPEN = """(async () => {@HELPERS@
  const group = await until(() => document.querySelector('.tab-group[data-flyout="@TAB@"]'), 8000);
  if (!group) {
    return {error: "no flyout on the @TAB@ tab"};
  }
  const touch = @TOUCH@;
  const button = group.querySelector(".tab-button");
  const flyout = group.querySelector(".tab-flyout");
  const point = (node, kind) => node.dispatchEvent(new PointerEvent(kind, {bubbles: !/enter|leave/.test(kind), cancelable: true, pointerId: 3, pointerType: touch ? "touch" : "mouse", isPrimary: true}));
  let [at, late, soon] = [null, false, false];
  const watch = new MutationObserver(() => {
    if (!flyout.hidden) {
      watch.disconnect();
      [at, soon] = [performance.now(), !late];
    }
  });
  watch.observe(flyout, {attributes: true, attributeFilter: ["hidden"]});
  const before = location.hash;
  const started = performance.now();
  point(touch ? button : group, touch ? "pointerdown" : "pointerenter");
  setTimeout(() => {
    late = true;
  }, @LIMIT@);
  await e2eWaits.until(() => at, 2000);
  if (touch) {
    point(button, "pointerup");
    button.click();
  }
  await rest();
  const edge = flyout.getBoundingClientRect();
  const buttons = all("button[data-sub-view]", flyout);
  return {
    ms: at === null ? null : Math.round(at - started), soon, shown: !flyout.hidden, expanded: button.getAttribute("aria-expanded"), stayed: location.hash === before, ring: all(".ctx-radial").filter((node) => !node.hidden).length,
    inside: edge.left >= 0 && edge.top >= 0 && edge.right <= innerWidth && edge.bottom <= innerHeight,
    views: buttons.map((node) => node.dataset.subView),
    unnamed: buttons.filter((node) => !node.getAttribute("aria-label") || node.getAttribute("data-tip") !== node.getAttribute("aria-label") || node.hasAttribute("title") || !node.querySelector("svg.bi") || text(node) !== "").map((node) => node.id),
  };
})()"""
PICK = """(async () => {@HELPERS@
  const group = document.querySelector('.tab-group[data-flyout="@TAB@"]');
  const flyout = group.querySelector(".tab-flyout");
  const target = all("button[data-sub-view]", flyout)[1];
  const [id, route] = [target.dataset.subView, target.dataset.route];
  target.click();
  const closed = flyout.hidden;
  const shown = Boolean(await screenShown(8000));
  await rest();
  const hash = location.hash;
  const hover = (kind) => group.dispatchEvent(new PointerEvent(kind, {pointerType: "mouse", isPrimary: true}));
  hover("pointerenter");
  await until(() => !flyout.hidden, 2000);
  const current = flyout.querySelector(`[data-sub-view="${id}"]`).getAttribute("aria-current");
  hover("pointerleave");
  const left = Boolean(await until(() => flyout.hidden, 2000));
  const tools = document.getElementById("page-tools");
  const labels = new Set(all("button[data-sub-view]", flyout).map((node) => node.getAttribute("aria-label")));
  return {
    id, route, hash, closed, shown, current, left,
    switcher: all('[role="tablist"], [role="tab"], .subtabs, .view-switch', tools).length + all("button:not(.task-match), summary", tools).filter((node) => labels.has(name(node))).length,
  };
})()"""
TAP = """(async () => {@HELPERS@
  location.hash = "#home";
  await screenShown(8000);
  const group = document.querySelector('.tab-group[data-flyout="stream"]');
  const button = group.querySelector(".tab-button");
  const point = (kind) => button.dispatchEvent(new PointerEvent(kind, {bubbles: true, cancelable: true, pointerId: 4, pointerType: "touch", isPrimary: true}));
  point("pointerdown");
  await dwell(120, "a finger rests on the tab, shorter than the long press: this timer always ends before the one of 500 ms");
  point("pointerup");
  button.click();
  await rest();
  return {hash: location.hash, flyout: !group.querySelector(".tab-flyout").hidden};
})()"""
ROWS = """(async () => {@HELPERS@
  await screenShown(8000);
  const group = () => document.querySelector('.tab-group[data-flyout="@TAB@"]');
  const head = () => group().querySelector(".tab-button");
  const flyout = () => group().querySelector(".tab-flyout");
  const key = async (name) => {
    const before = document.activeElement;
    before.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
    await until(() => document.activeElement !== before, 2000);
    return document.activeElement === head() ? "tab" : document.activeElement.dataset.subView || "";
  };
  const rows = () => all(".tab-row", flyout()).map((row) => [row.dataset.depth, row.getAttribute("aria-label"), all("button", row).map((node) => [node.dataset.subView, node.getAttribute("aria-current")])]);
  const crumbs = () => all(".tab-row", flyout()).map((row) => all('button:not([aria-current="false"])', row).map((node) => [node.dataset.subView, node.getAttribute("aria-current")]));
  head().focus();
  const walk = [await key("ArrowDown")];
  for (let step = 0; step < @RIGHTS@; step += 1) {
    walk.push(await key("ArrowRight"));
  }
  walk.push(await key("ArrowDown"));
  const joined = {shown: !flyout().hidden, rows: rows()};
  walk.push(await key("ArrowRight"), await key("ArrowLeft"), await key("ArrowLeft"), await key("ArrowUp"), await key("ArrowDown"), await key("ArrowRight"));
  document.activeElement.click();
  const closed = flyout().hidden;
  await screenShown(8000);
  const opened = {hash: location.hash, leaf: all("#main .controls-leaf").map((node) => node.dataset.leaf)};
  head().focus();
  const back = await key("ArrowDown");
  const trail = crumbs();
  all(".tab-row", flyout())[0].querySelector('[data-sub-view="@BRANCH@"]').click();
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const level2 = {rows: all(".tab-row", flyout()).length, current: crumbs()};
  const escaped = {key: await key("Escape"), hidden: flyout().hidden};
  location.hash = "#@TAB@/@BRANCH@";
  const leaves = () => all("#main .controls-leaf").map((node) => node.dataset.leaf);
  const redirected = await until(() => location.hash !== "#@TAB@/@BRANCH@" && leaves().length === 1 && location.hash === `#@TAB@/${leaves()[0]}` && {hash: location.hash, leaf: leaves()}, 8000);
  return {walk, joined, closed, opened, back, trail, level2, escaped, redirected};
})()"""
DEEP = """(async () => {@HELPERS@
  await screenShown(8000);
  const tabs = Nav.TABS.map(([id]) => id).filter((id) => Nav.subViews(id).length);
  const [tab, leaf] = tabs.flatMap((id) => Nav.leaves(id).map((path) => [id, path])).reduce((deepest, one) => (one[1].split("/").length > deepest[1].split("/").length ? one : deepest));
  const parts = leaf.split("/");
  const group = () => document.querySelector(`.tab-group[data-flyout="${tab}"]`);
  const head = () => group().querySelector(".tab-button");
  const flyout = () => group().querySelector(".tab-flyout");
  const hover = (kind) => group().dispatchEvent(new PointerEvent(kind, {pointerType: "mouse", isPrimary: true}));
  const button = (depth) => document.getElementById(`sub-${tab}-${parts.slice(0, depth).join("-")}`);
  const edge = (node) => node.getBoundingClientRect();
  const look = () => {
    const [tabBox, box, rows] = [edge(head()), edge(flyout()), all(".tab-row", flyout())];
    const inside = (own) => own.top >= box.top - 0.5 && own.bottom <= box.bottom + 0.5 && own.left >= box.left - 0.5 && own.right <= box.right + 0.5;
    return {
      gap: box.top - tabBox.bottom, under: box.left <= tabBox.left + 0.5 && box.right >= tabBox.right - 0.5,
      surface: getComputedStyle(head()).backgroundColor === getComputedStyle(flyout()).backgroundColor,
      depths: rows.map((row) => row.dataset.depth), stacked: rows.every((row, at) => inside(edge(row)) && (!at || Math.abs(edge(row).top - edge(rows[at - 1]).bottom) <= @ROWS@)),
      words: flyout().innerText.trim(),
      unnamed: all("button[data-sub-view]", flyout()).filter((node) => !node.getAttribute("aria-label") || node.getAttribute("aria-label") !== node.getAttribute("data-tip") || !node.querySelector("svg") || node.innerText.trim()).map((node) => node.id),
    };
  };
  const settled = async (check) => {
    await until(check, 2000);
    await rest();
  };
  const reopen = async () => {
    hover("pointerleave");
    await until(() => flyout().hidden, 2000);
    hover("pointerenter");
    await settled(() => !flyout().hidden);
  };
  await reopen();
  const levels = [look()];
  for (let depth = 1; depth < parts.length; depth += 1) {
    button(depth).click();
    await settled(() => all(".tab-row", flyout()).length > depth);
    levels.push(look());
  }
  const route = Nav.subViews(tab, parts.slice(0, -1).join("/") || null).find((entry) => entry.path === leaf).route;
  button(parts.length).click();
  const closed = flyout().hidden;
  await screenShown(8000);
  await until(() => location.hash === route, 2000);
  await reopen();
  const crumbs = all(".tab-row", flyout()).map((row) => all('button:not([aria-current="false"])', row).map((node) => [node.dataset.subView, node.getAttribute("aria-current")]));
  const shown = look();
  const apart = new CSSStyleSheet();
  apart.replaceSync(".tab-flyout { translate: 0 @APART@px !important; }");
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, apart];
  await settled(() => true);
  const parted = look();
  document.adoptedStyleSheets = document.adoptedStyleSheets.filter((one) => one !== apart);
  const last = all(".tab-row", flyout()).at(-1);
  button(1).click();
  await settled(() => !last.isConnected && all(".tab-row", flyout()).length === 2);
  const back = {...look(), current: button(1).getAttribute("aria-current"), expanded: button(1).getAttribute("aria-expanded"), left: !last.isConnected};
  return {tab, leaf, maxDepth: Nav.MAX_DEPTH, route, hash: location.hash, levels, closed, crumbs, shown, parted, back};
})()"""


def probe(template: str, tab: str, touch: bool) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@TAB@", tab).replace("@TOUCH@", "true" if touch else "false").replace("@LIMIT@", str(PRESS_MS[1] if touch else OPEN_MS))


def flyout_tabs() -> list[str]:
    """Returns:
        Every tab of nav.js that holds sub-views, in tab order.
    """
    done = subprocess.run(["node", "-e", FLYOUT_TABS, str(NAV)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTabFlyout(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.snapshot()
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_opens_a_sub_view_of_every_tab_with_sub_views_from_the_flyout_by_hover_and_by_long_press(self):
        tabs = flyout_tabs()
        self.assertLessEqual(set(SAMPLE_ROWS), set(tabs), tabs)
        steps = []
        for width, height, touch in MODES:
            mode = "press" if touch else "hover"
            for index, tab in enumerate(tabs):
                url = f"{self.page_url}?{width}-{mode}#home" if index == 0 else None
                steps += [
                    {"width": width, "height": height, "url": url, "probe": probe(OPEN, tab, touch), "shot": str(OUT / f"chromium-{width}-{mode}-{tab}-flyout.png")},
                    {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(PICK, tab, touch), "shot": str(OUT / f"chromium-{width}-{mode}-{tab}-picked.png")},
                ]
            if touch:
                steps.append({"width": width, "height": height, "url": None, "wait": 0, "probe": probe(TAP, "stream", touch), "shot": None})
        data = self.drive(steps, None, init=GALAXY_LOW)
        (OUT / "chromium-253.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _, touch in MODES:
            for tab in tabs:
                opened, picked = next(results), next(results)
                with self.subTest(width=width, tab=tab, part="flyout"):
                    self.assertNotIn("error", opened, opened)
                    self.assertEqual((opened["shown"], opened["expanded"], opened["stayed"], opened["inside"], opened["unnamed"]), (True, "true", True, True, []), opened)
                    self.assertGreater(len(opened["views"]), 1, opened)
                    if tab in SAMPLE_ROWS:
                        self.assertEqual(opened["views"], list(SAMPLE_ROWS[tab]), opened)
                    self.assertTrue(opened["soon"], opened)
                    self.assertEqual(opened["ring"], 0, opened)
                    if touch:
                        self.assertGreaterEqual(opened["ms"], PRESS_MS[0], opened)
                with self.subTest(width=width, tab=tab, part="sub-view"):
                    self.assertEqual((picked["closed"], picked["shown"], picked["current"], picked["left"], picked["switcher"]), (True, True, "page", True, 0), picked)
                    self.assertIn(picked["hash"], ("#stream", picked["route"]) if tab == "stream" else (picked["route"],), picked)
            if touch:
                with self.subTest(width=width, part="tap"):
                    self.assertEqual(next(results), {"hash": "#stream", "flyout": False})

    def test_chromium_walks_the_controls_rows_by_keys_down_to_a_rules_leaf_and_back_by_the_breadcrumb(self):
        source = probe(ROWS, CONTROLS, False).replace("@BRANCH@", BRANCH).replace("@RIGHTS@", str(CONTROL_ROW.index(BRANCH)))
        steps = [{"width": 1366, "height": 768, "url": f"{self.page_url}?rows#home", "probe": source, "shot": str(OUT / "chromium-1366-rows.png")}]
        data = self.drive(steps, None)
        (OUT / "chromium-253-rows.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        first, second, last = RULE_ROW[0], RULE_ROW[1], RULE_ROW[-1]
        self.assertEqual(found["walk"], [*CONTROL_ROW[:CONTROL_ROW.index(BRANCH) + 1], first, second, first, last, BRANCH, first, second], found)
        rows = [["2", "views", [[view, "true" if view == BRANCH else "false"] for view in CONTROL_ROW]], ["3", BRANCH_LABEL, [[view, "false"] for view in RULE_ROW]]]
        self.assertEqual(found["joined"], {"shown": True, "rows": rows}, found)
        self.assertEqual((found["closed"], found["opened"]), (True, {"hash": f"#{CONTROLS}/{second}", "leaf": [second]}), found)
        trail = [[[BRANCH, "true"]], [[second, "page"]]]
        self.assertEqual((found["back"], found["trail"], found["level2"]), (BRANCH, trail, {"rows": 2, "current": trail}), found)
        self.assertEqual((found["escaped"], found["redirected"]), ({"key": "tab", "hidden": True}, {"hash": f"#{CONTROLS}/{first}", "leaf": [first]}), found)

    def assert_joined(self, look: dict, depths: list[str]) -> None:
        """Args:
            look: what the DEEP probe's look() read off the open flyout.
            depths: the data-depth of every row it must hold, top down.
        """
        self.assertEqual(look["depths"], depths, look)
        self.assertLessEqual(abs(look["gap"]), JOIN_PX, look)
        self.assertEqual((look["under"], look["surface"], look["stacked"], look["words"], look["unnamed"]), (True, True, True, "", []), look)

    def test_chromium_walks_the_deepest_branch_by_clicks_on_rows_joined_to_the_tab_without_visible_text_and_a_crumb_returns_to_level_2(self):
        steps = [{"width": 1366, "height": 768, "url": f"{self.page_url}?deep#home", "probe": probe(DEEP, "", False).replace("@APART@", str(APART_PX)).replace("@ROWS@", str(ROW_GAP_PX)), "shot": str(OUT / "chromium-1366-deep.png")}]
        data = self.drive(steps, None)
        (OUT / "chromium-292-deep.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        parts = found["leaf"].split("/")
        self.assertGreater(len(parts), 1, found)
        self.assertLessEqual(len(parts) + 1, found["maxDepth"], found)
        for at, look in enumerate(found["levels"]):
            with self.subTest(level=at + 2):
                self.assert_joined(look, [str(depth) for depth in range(2, at + 3)])
        self.assertEqual((found["closed"], found["hash"]), (True, found["route"]), found)
        self.assertEqual(found["crumbs"], [[["/".join(parts[:at + 1]), "true"]] for at in range(len(parts) - 1)] + [[[found["leaf"], "page"]]], found)
        depths = [str(depth) for depth in range(2, len(parts) + 2)]
        self.assert_joined(found["shown"], depths)
        self.assertGreater(abs(found["parted"]["gap"]), JOIN_PX, found["parted"])
        with self.assertRaises(AssertionError):
            self.assert_joined(found["parted"], depths)
        self.assert_joined(found["back"], ["2", "3"])
        self.assertEqual((found["back"]["current"], found["back"]["expanded"], found["back"]["left"]), ("true", "true", True), found)


if __name__ == "__main__":
    unittest.main()
