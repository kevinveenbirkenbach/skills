from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB
from kvb_orchestrator import events, language, transcripts
from kvb_orchestrator.errors import ToolError

TEMPLATES = HUB / "templates"
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [dir, viewsJson, screensJson] = process.argv.slice(1);
const Nav = require(`${dir}/nav.js`);
const views = JSON.parse(viewsJson);
const calls = [];
const h = (tag, attrs, ...kids) => ({tag, attrs, kids: kids.flat(Infinity)});
const stateSource = fs.readFileSync(`${dir}/page-state.js`, "utf8");
const startLines = ["STREAM_START", "filter"].map((name) => new RegExp(`^  const ${name} = .*;$`, "m").exec(stateSource)[0]).join("\n");
const PARTS = [["user", "User"]];
const start = (order) => vm.runInNewContext(`${startLines}\n({view: filter.view, waiting: filter.waiting, kinds: [...filter.kinds]})`, {state: {views: order}, PARTS, Set});
const bars = [];
const context = vm.createContext({
  Nav, h, Set, Map, Object, String, Number, Boolean, Array, Math, Intl, Promise, JSON, document: {currentScript: null},
  state: {views}, ui: {screen: "home"}, stream: {dom: null}, filter: {view: Object.keys(views)[0]},
  named: (label) => ({"aria-label": label, title: label}), icon: (glyph) => ({tag: "svg", attrs: {"data-icon": glyph}, kids: []}),
  go: (screen, view) => calls.push(["go", screen, view]),
  window: {setTimeout: () => 0, clearTimeout: () => null, matchMedia: () => ({matches: false})}, getJson: async () => ({ok: false, text: ""}),
  boxHead: (label, cls, ...kids) => h("div", {class: `box-head ${cls}`, "aria-label": label}, ...kids),
  rowBox: (name) => ({name, root: h("div", {"data-rows": name})}), rowSwitch: () => ({node: h("div", {class: "row-switch"}), fill: () => null}),
  PageBar: {tools: (page, node) => {
    bars.push([page, node]);
    return null;
  }},
});
const sources = ["page-constants.js", "page-filters.js", "page-audit.js"].map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n");
vm.runInContext(`${sources}\nthis.auditScreen = auditScreen;\nthis.pickStreamView = pickStreamView;`, context);
const walk = (node) => (node && node.attrs ? [node, ...node.kids.flatMap(walk)] : []);
context.auditScreen();
const [barPage, barNode] = bars.at(-1);
const auditBar = {page: barPage, views: walk(barNode).filter((node) => node.attrs["data-stream-view"]).length, titles: walk(barNode).filter((node) => /^h[1-6]$/.test(node.tag)).length};
Object.assign(context.filter, {saved: "Mine", q: "x", agent: "Docs", session: "s1", sub: "a1"});
context.pickStreamView("funk");
const reordered = Object.fromEntries(Object.entries(views).filter(([id]) => id !== "all").concat(Object.entries(views).filter(([id]) => id === "all")));
console.log(JSON.stringify({
  stream: Nav.subViews("stream").map(({id, label, icon}) => [id, label, icon]), auditBar, picked: context.filter,
  start: start(views), reordered: start(reordered).view,
  screens: JSON.parse(screensJson).map((screen) => [screen, Nav.route(Nav.hashOf(screen, null), 0).screen]),
  nav: {tabs: Nav.TABS.map(([id]) => id), route: Nav.route("#stream/audit", 0), hash: Nav.hashOf("audit", null), tab: Nav.tabOf("audit")},
}));
"""


def row(kind: str, **fields) -> dict:
    return events.event({"kind": kind, "ts": 100.0, "title": kind, **fields})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStreamViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES), json.dumps(events.VIEWS), json.dumps(language.SCREENS)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_stream_offers_all_for_you_radio_work_transcripts_and_audit_in_this_order(self):
        self.assertEqual([[view_id, label] for view_id, label, _ in self.data["stream"]],
                         [["all", "All"], ["fuer-dich", "For you"], ["funk", "Radio"], ["arbeit", "Work"], ["transkripte", "Transcripts"], ["audit", "Audit"]])
        self.assertEqual([glyph for *_, glyph in self.data["stream"]], ["bi-collection", "bi-person-check", "bi-broadcast", "bi-briefcase", "bi-chat-left-text", "bi-journal-check"])

    def test_the_registry_names_every_server_view_with_its_own_label(self):
        registry = {view_id: label for view_id, label, _ in self.data["stream"] if view_id != "audit"}
        self.assertEqual(registry, {view_id: view["label"] for view_id, view in events.VIEWS.items()})

    def test_all_is_preselected_on_first_open_and_carries_every_kind_without_the_waiting_filter(self):
        self.assertEqual(self.data["start"]["view"], "all")
        self.assertFalse(self.data["start"]["waiting"])
        self.assertEqual(sorted(self.data["start"]["kinds"]), sorted(events.EVENT_KINDS))

    def test_negative_control_the_default_follows_the_first_view_so_a_list_without_all_first_opens_elsewhere(self):
        self.assertEqual(self.data["reordered"], "fuer-dich")

    def test_picking_a_stream_view_sets_its_filter_and_clears_search_agent_session_and_saved_view(self):
        self.assertEqual(self.data["picked"], {"view": "funk", "saved": "", "q": "", "agent": "", "session": "", "sub": ""})

    def test_the_navigation_has_no_audit_button_and_the_audit_hash_still_opens_the_audit_view_under_stream(self):
        nav = self.data["nav"]
        self.assertNotIn("audit", nav["tabs"])
        self.assertEqual(nav["route"], {"screen": "audit", "view": None, "redirect": None})
        self.assertEqual((nav["hash"], nav["tab"]), ("#stream/audit", "stream"))

    def test_the_ai_command_opens_the_audit_view_and_every_screen_it_offers_routes_to_itself(self):
        opened = language.nl_action({"name": "open", "arguments": {"view": "audit"}}, {}, [])
        self.assertEqual((opened["summary"], opened["args"]), ("Open: audit", {"view": "audit"}))
        self.assertEqual([[screen, routed] for screen, routed in self.data["screens"] if screen != routed], [])
        self.assertIn("audit", [screen for screen, _ in self.data["screens"]])

    def test_negative_control_the_ai_command_refuses_a_screen_outside_its_list(self):
        with self.assertRaisesRegex(ToolError, "unknown screen"):
            language.nl_action({"name": "open", "arguments": {"view": "controls"}}, {}, [])

    def test_all_lists_every_stream_row_without_a_filter(self):
        rows = [row(kind) for kind in events.EVENT_KINDS if kind != "transcript"]
        rows += [row("transcript", part=part) for part in transcripts.STREAM_KINDS]
        rows += [row("review", waiting=True), row("radio", agent="Docs", session="s9", sub="a1")]
        everything = events.event_filters({"view": ["all"]})
        self.assertEqual([entry for entry in rows if not events.wanted(entry, everything)], [])

    def test_negative_control_for_you_drops_rows_that_all_keeps(self):
        mine = events.event_filters({"view": ["fuer-dich"]})
        dropped = [entry["kind"] for entry in (row("radio"), row("transcript", part="user"), row("review", waiting=True)) if not events.wanted(entry, mine)]
        self.assertEqual(dropped, ["radio", "transcript"])

    def test_the_audit_screen_hands_its_filters_to_the_bottom_bar_without_a_view_switch(self):
        bar = self.data["auditBar"]
        self.assertEqual(bar["page"], "audit")
        self.assertEqual(bar["views"], 0)
        self.assertEqual(bar["titles"], 0)


if __name__ == "__main__":
    unittest.main()
