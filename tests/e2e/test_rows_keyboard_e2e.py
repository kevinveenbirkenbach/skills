from __future__ import annotations

import itertools
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import hub_e2e_rows as rows
from hub_e2e_browser import needs_chromium

STATE = """(async () => {@HELPERS@
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const box = document.querySelector("#main .rows-box");
  const held = document.activeElement;
  const stop = held ? held.closest("#main [data-stop]") : null;
  const group = stop ? stop.closest("[data-stops]") : null;
  const lane = stop ? stop.closest("[data-lane]") : null;
  const pane = document.querySelector("#main .row-pane");
  const pager = document.querySelector("#main .rows-foot .leaf-pager-at");
  const stops = group ? all("[data-stop]", group) : [];
  const panel = all('#main [data-stops="marked"] [data-stop]');
  const pressed = document.querySelector('#main .rows-mark[aria-pressed="true"]');
  const named = stop && stop.getAttribute("aria-labelledby") ? stop.getAttribute("aria-labelledby").split(" ").map((id) => document.getElementById(id)) : [];
  const head = stop ? stop.querySelector(":scope > .row-head") : null;
  return {view: box.dataset.view, frame: box.dataset.frame, stop: stop ? stop.dataset.stop : null, onStop: Boolean(stop) && stop === held, inside: Boolean(stop) && stop !== held,
    at: stops.indexOf(stop), last: stops.length - 1, group: group ? group.dataset.stops : null, lane: lane ? lane.dataset.lane : null, row: stop ? stop.dataset.row || null : null,
    waits: stops.map((node, at) => (node.querySelector(".row-wait") ? at : -1)).filter((at) => at >= 0).slice(0, 3),
    open: all("#main [data-row][aria-expanded=true]").map((node) => node.dataset.row), whole: all("#main .row-whole").length, pane: pane ? pane.dataset.row : null,
    folded: all("#main [data-group][aria-expanded=true]").map((node) => node.dataset.group), listed: all("#main .rows-box [data-row]").length,
    panel: panel.length, panelOf: panel.length ? Number(panel[0].getAttribute("aria-setsize")) : 0, count: pressed ? Number(pressed.dataset.count) : null, page: pager ? text(pager) : null, label: held ? held.getAttribute("aria-label") : null,
    role: stop ? [stop.getAttribute("role"), stop.parentElement.getAttribute("role"), stop.getAttribute("aria-level"), stop.getAttribute("aria-selected")] : null,
    tree: stop ? stop.parentElement.getAttribute("aria-label") : null,
    place: stop ? [Number(stop.getAttribute("aria-posinset")), Number(stop.getAttribute("aria-setsize"))] : null,
    named: {parts: named.length, head: named.every((node) => Boolean(node) && Boolean(head) && head.contains(node)), says: named.map((node) => (node ? node.getAttribute("aria-label") || text(node) : "")).join(" ")},
    pressed: all("#page-tools .row-switch [aria-pressed=true]").map((node) => node.dataset.view), tabs: all("#main .rows-body [data-stops]").map((node) => all('[data-stop][tabindex="0"]', node).length)};
})()"""
FIRST = "#main .rows-box [data-stop]"
PANEL = '#main [data-stops="marked"] [data-stop]'
CROSS = '#main .rows-marked button[aria-label="Close the entries of the mark"]'
NEXT = '#main .rows-foot .leaf-pager-turn[aria-label="Next page"]'
PLAN = (
    ("start", {}),
    ("row", {"tabTo": FIRST}),
    ("down", {"keys": ["ArrowDown", "ArrowDown"]}),
    ("open", {"keys": ["Enter"]}),
    ("shut", {"keys": ["Escape"]}),
    ("home", {"keys": ["Home"]}),
    ("spread", {"keys": ["ArrowRight"]}),
    ("fold", {"keys": ["ArrowLeft"]}),
    ("whole", {"keys": ["Enter"]}),
    ("into", {"keys": ["Tab"]}),
    ("out", {"keys": ["Escape"]}),
    ("end", {"keys": ["End"]}),
    ("over", {"keys": ["ArrowDown"]}),
    ("back", {"keys": ["PageUp"]}),
    ("on", {"keys": ["PageDown"]}),
    ("left", {"keys": ["PageUp", "Home"]}),
    ("split", {"keys": ["v"]}),
    ("pick", {"keys": ["ArrowDown"]}),
    ("cards", {"keys": ["v"]}),
    ("card", {"keys": ["ArrowDown"]}),
    ("beside", {"keys": ["ArrowRight"]}),
    ("grouped", {"keys": ["v"]}),
    ("unfold", {"keys": ["Enter"]}),
    ("member", {"keys": ["ArrowDown"]}),
    ("read", {"keys": ["Enter"]}),
    ("unread", {"keys": ["Escape"]}),
    ("parent", {"keys": ["ArrowLeft"]}),
    ("columns", {"keys": ["v"]}),
    ("column", {"keys": ["ArrowRight", "ArrowRight"]}),
    ("brick", {"keys": ["ArrowDown"]}),
    ("laid", {"keys": ["Enter"]}),
    ("unlaid", {"keys": ["Escape"]}),
    ("timeline", {"keys": ["v"]}),
    ("first", {"keys": ["Home"]}),
    ("along", {"keys": ["ArrowRight"]}),
    ("lane", {"keys": ["ArrowDown"]}),
    ("low", {"keys": ["PageDown"]}),
    ("mark", {"keys": ["Enter"]}),
    ("listed", {"tabTo": PANEL}),
    ("entry", {"keys": ["Enter"]}),
    ("closed", {"keys": ["Escape"]}),
    ("gone", {"keys": ["Escape"]}),
    ("again", {"keys": ["Enter"]}),
    ("cross", {"tabTo": CROSS}),
    ("crossed", {"keys": ["Enter"]}),
    ("wrap", {"keys": ["v"]}),
    ("reverse", {"keys": ["Shift+v"]}),
    ("pager", {"tabTo": NEXT}),
    ("turn", {"keys": ["Enter"]}),
    ("switch", {"tabTo": '#page-tools .row-switch [data-view="cards"]'}),
    ("picked", {"keys": ["Enter"]}),
)
WALK = (
    ("row", {"tabTo": FIRST}),
    ("down", {"keys": ["ArrowDown"]}),
    ("open", {"keys": ["Enter"]}),
    ("shut", {"keys": ["Escape"]}),
    *((view, {"keys": ["v"]}) for view in (*rows.VIEWS[1:], rows.VIEWS[0])),
)


@needs_chromium
class TestRowsKeyboard(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        rows.seed_rows(self, 150, 150)

    def walked(self, name: str, plan: tuple[tuple[str, dict], ...], width: int, height: int) -> dict[str, dict]:
        route, _ = rows.PAGES[name]
        probe = STATE.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?keys{width}{route}" if not at else None, **step, "probe": probe, "shot": self.shot(f"{width}-rows-keys-{name}") if not at else None}
                 for at, (_, step) in enumerate(plan)]
        data = self.drive(steps, None)
        (base.OUT / f"chromium-rows-keys-{name}-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [], data)
        found = {label: result for (label, _), result in zip(plan, data["results"], strict=True)}
        for label, seen in found.items():
            self.assertNotIn("error", seen, (label, seen))
        return found

    def check(self, name: str) -> None:
        found = self.walked(name, PLAN, 1366, 768)
        seen = lambda label, *keys: tuple(found[label][key] for key in keys)
        with self.subTest(page=name, part="Lines: one tab stop, arrows, Enter, Escape"):
            self.assertEqual(seen("start", "view", "frame", "pressed"), ("lines", "lines", ["lines"]), found["start"])
            self.assertEqual(seen("row", "at", "onStop", "tabs"), (0, True, [1]), found["row"])
            self.assertEqual(seen("down", "at", "onStop"), (2, True), found["down"])
            self.assertEqual(seen("open", "open", "whole", "onStop"), ([found["down"]["row"]], 1, True), found["open"])
            self.assertEqual(seen("shut", "open", "whole", "stop", "onStop"), ([], 0, found["down"]["stop"], True), found["shut"])
            self.assertEqual(seen("home", "at"), (0,), found["home"])
            self.assertEqual(seen("whole", "open"), ([found["home"]["row"]],), found["whole"])
        with self.subTest(page=name, part="Lines: a tree whose items say where they stand and are named by their line"):
            self.assertEqual(found["home"]["role"], ["treeitem", "tree", "1", None], found["home"])
            self.assertEqual(seen("spread", "open", "stop", "onStop"), ([found["home"]["row"]], found["home"]["stop"], True), found["spread"])
            self.assertEqual(seen("fold", "open", "stop", "onStop"), ([], found["home"]["stop"], True), found["fold"])
            self.assertEqual(found["home"]["place"][0], 1, found["home"])
            self.assertGreater(found["home"]["place"][1], found["home"]["listed"], found["home"])
            self.assertEqual(found["over"]["place"], [found["end"]["place"][0] + 1, found["home"]["place"][1]], found["over"])
            for label in ("home", "spread"):
                self.assertGreaterEqual(found[label]["named"]["parts"], 3, found[label])
                self.assertTrue(found[label]["named"]["head"], found[label])
            self.assertEqual(found["spread"]["named"]["says"], found["home"]["named"]["says"], found["spread"])
        if name == "stream":
            with self.subTest(page=name, part="the actions of a waiting entry"):
                self.assertEqual(found["row"]["waits"][:1], [0], found["row"])
                self.assertEqual(seen("into", "inside", "stop"), (True, found["home"]["stop"]), found["into"])
                self.assertEqual(seen("out", "open", "onStop", "stop"), ([], True, found["home"]["stop"]), found["out"])
        with self.subTest(page=name, part="Lines: the keys turn the page"):
            self.assertEqual(seen("end", "at", "page"), (found["end"]["last"], found["start"]["page"]), found["end"])
            self.assertTrue(found["start"]["page"].startswith("1/"), found["start"])
            self.assertEqual(seen("over", "at", "onStop"), (0, True), found["over"])
            self.assertTrue(found["over"]["page"].startswith("2/"), found["over"])
            self.assertTrue(found["back"]["page"].startswith("1/") and found["back"]["at"] == found["back"]["last"], found["back"])
            self.assertTrue(found["on"]["page"].startswith("2/") and found["on"]["at"] == 0, found["on"])
            self.assertTrue(found["left"]["page"].startswith("1/") and found["left"]["at"] == 0, found["left"])
        with self.subTest(page=name, part="V walks the views"):
            for label, view in (("split", "split"), ("cards", "cards"), ("grouped", "grouped"), ("columns", "columns"), ("timeline", "timeline"), ("wrap", "lines"), ("reverse", "timeline")):
                self.assertEqual(seen(label, "view", "frame", "pressed"), (view, view, [view]), found[label])
                self.assertTrue(found[label]["onStop"], found[label])
        with self.subTest(page=name, part="List and content"):
            self.assertEqual(found["split"]["pane"], found["split"]["row"], found["split"])
            self.assertEqual(found["split"]["role"], ["treeitem", "tree", "1", "true"], found["split"])
            self.assertEqual(seen("pick", "at", "pane"), (found["split"]["at"] + 1, found["pick"]["row"]), found["pick"])
        with self.subTest(page=name, part="Cards"):
            self.assertEqual(seen("card", "at", "lane"), (found["cards"]["at"] + 1, found["cards"]["lane"]), found["card"])
            self.assertNotEqual(found["beside"]["lane"], found["card"]["lane"], found["beside"])
            self.assertTrue(found["beside"]["onStop"], found["beside"])
        with self.subTest(page=name, part="Grouped"):
            self.assertEqual(seen("grouped", "folded", "listed"), ([], 0), found["grouped"])
            self.assertEqual(len(found["unfold"]["folded"]), 1, found["unfold"])
            self.assertGreater(found["unfold"]["listed"], 0, found["unfold"])
            self.assertIsNotNone(found["member"]["row"], found["member"])
            self.assertEqual(seen("read", "open", "whole"), ([found["member"]["row"]], 1), found["read"])
            self.assertEqual(seen("unread", "open", "stop", "onStop"), ([], found["member"]["stop"], True), found["unread"])
            self.assertEqual(found["member"]["role"][:3], ["treeitem", "tree", "2"], found["member"])
            self.assertEqual(seen("parent", "stop", "onStop"), (f"group:{found['unfold']['folded'][0]}", True), found["parent"])
            self.assertEqual(found["parent"]["role"][:3], ["treeitem", "tree", "1"], found["parent"])
        with self.subTest(page=name, part="Columns"):
            self.assertNotEqual(found["column"]["lane"], found["columns"]["lane"], found["column"])
            self.assertEqual(seen("brick", "lane", "at"), (found["column"]["lane"], found["column"]["at"] + 1), found["brick"])
            self.assertEqual(seen("laid", "open", "stop"), ([found["brick"]["row"]], found["brick"]["stop"]), found["laid"])
            self.assertGreaterEqual(found["brick"]["named"]["parts"], 3, found["brick"])
            self.assertEqual(found["laid"]["named"]["says"], found["brick"]["named"]["says"], found["laid"])
            self.assertEqual(seen("unlaid", "open", "stop", "onStop"), ([], found["brick"]["stop"], True), found["unlaid"])
        with self.subTest(page=name, part="Timeline"):
            self.assertEqual(seen("first", "lane", "onStop"), (found["timeline"]["lane"], True), found["first"])
            self.assertEqual(seen("along", "lane", "at"), (found["first"]["lane"], found["first"]["at"] + 1), found["along"])
            self.assertNotEqual(found["lane"]["lane"], found["along"]["lane"], found["lane"])
            self.assertEqual(found["mark"]["panelOf"], found["mark"]["count"], found["mark"])
            self.assertGreater(found["mark"]["panel"], 0, found["mark"])
            self.assertEqual(seen("listed", "group", "at"), ("marked", 0), found["listed"])
            self.assertEqual((found["listed"]["role"][:2], found["listed"]["tree"]), (["treeitem", "tree"], "Entries of the mark"), found["listed"])
            self.assertNotIn(found["home"]["tree"], (None, "", found["listed"]["tree"]), found["home"])
            self.assertEqual(seen("entry", "open"), ([found["listed"]["row"]],), found["entry"])
            self.assertEqual(seen("closed", "open", "panel"), ([], found["mark"]["panel"]), found["closed"])
            self.assertEqual(seen("gone", "panel", "group", "onStop"), (0, "main", True), found["gone"])
        with self.subTest(page=name, part="Timeline: the lane of a mark stays on the page when its entries open and close"):
            self.assertEqual(seen("mark", "lane", "stop"), seen("low", "lane", "stop"), found["mark"])
            self.assertEqual(seen("gone", "lane", "stop"), seen("low", "lane", "stop"), found["gone"])
            self.assertEqual(found["again"]["panel"], found["mark"]["panel"], found["again"])
            self.assertEqual(found["cross"]["label"], "Close the entries of the mark", found["cross"])
            self.assertEqual(seen("crossed", "panel", "lane", "stop", "onStop"), (0, *seen("low", "lane", "stop"), True), found["crossed"])
        with self.subTest(page=name, part="the pager and the switch take the keyboard"):
            self.assertEqual(found["pager"]["label"], "Next page", found["pager"])
            self.assertNotEqual(found["turn"]["page"], found["pager"]["page"], found["turn"])
            self.assertIn(found["turn"]["label"], ("Next page", "Previous page"), found["turn"])
            self.assertEqual(seen("picked", "view", "pressed"), ("cards", ["cards"]), found["picked"])

    def test_chromium_the_keyboard_alone_moves_opens_closes_turns_and_switches_on_stream(self):
        self.check("stream")

    def test_chromium_the_keyboard_alone_moves_opens_closes_turns_and_switches_on_audit(self):
        self.check("audit")

    def test_chromium_the_keyboard_opens_an_entry_and_walks_the_views_on_a_large_screen_and_a_phone(self):
        for name, (width, height) in itertools.product(rows.PAGES, ((1920, 1080), (390, 844))):
            found = self.walked(name, WALK, width, height)
            with self.subTest(page=name, width=width, part="an entry"):
                self.assertEqual((found["row"]["at"], found["down"]["at"]), (0, 1), found["down"])
                self.assertEqual((found["open"]["open"], found["open"]["onStop"]), ([found["down"]["row"]], True), found["open"])
                self.assertEqual((found["shut"]["open"], found["shut"]["stop"], found["shut"]["onStop"]), ([], found["down"]["stop"], True), found["shut"])
            for view in rows.VIEWS:
                with self.subTest(page=name, width=width, view=view):
                    seen = found[view]
                    self.assertEqual((seen["view"], seen["pressed"], seen["onStop"]), (view, [view], True), seen)
                    self.assertEqual(seen["frame"], "lines" if view == "split" and width < 900 else view, seen)


if __name__ == "__main__":
    unittest.main()
