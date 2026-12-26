from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MODULES = ("view-store.js", "funnel.js", "panels.js", "expiry.js", "page-expiry.js")
PICKS = {
    "page-funnel.js": ("QUEUE_WIDGET", "TILE_SECTIONS", "RETIRED_PICKS", "keepsPicks", "sectionOf", "pageWidgets", "dropTilePicks"),
    "page-tasks-filter.js": ("redrawFiltered",),
    "page-accounts.js": ("ACCOUNT_COLUMNS", "ACCOUNT_PAGE", "accountColumnsShown"),
    "page-stream.js": ("entryWaits", "entryShown", "streamRows"),
    "page-home.js": ("homeStream",),
}
PROBE = r"""
const vm = require("vm");
const sandbox = {
  out: {}, pins: [], draws: {tasks: 0, match: 0, home: 0, paint: 0, instant: false}, setTimeout: () => 0, clearTimeout: () => null,
  ui: {screen: "home", preset: 0}, state: {inbox: []}, stream: {events: [], entries: [], key: "k"},
  live: () => false, nowSeconds: () => 100, staleRequests: () => [], homeFetch: () => null, fetchEvents: () => null, stored: () => null,
  streamHides: (entry) => Boolean(entry.muted), agentRowShown: (session, agent) => agent !== "Hidden", agentPicked: (keys) => !keys.includes("Unpicked"),
  homeWait: (words) => ({wait: words}), eventRow: (entry) => entry.id, h: (tag, attrs, ...kids) => ({tag, attrs, kids: kids.flat()}),
};
sandbox.document = {querySelectorAll: (selector) => (selector === "#main .home-tile[data-pin]" ? sandbox.pins.map((pin) => ({dataset: {pin}})) : [])};
sandbox.drawTasks = () => { sandbox.draws.tasks += 1; };
sandbox.drawMatch = (force, instant) => { sandbox.draws.match += 1; sandbox.draws.instant = instant === true; };
sandbox.drawHome = () => { sandbox.draws.home += 1; };
sandbox.drawQueue = () => null;
vm.createContext(sandbox);
vm.runInContext(process.argv[1], sandbox);
vm.runInContext(`
  const paint = Funnel.paint;
  Funnel.paint = () => {
    draws.paint += 1;
    paint();
  };
  Funnel.hideColumns = (table, keys, hidden) => {
    table.hidden = [...hidden].sort();
  };
  const stored = (id) => ({id, label: id});
  Funnel.section("resources-accounts", {kind: "columns", name: "Accounts", items: () => ["email", "note"].map(stored)});
  Funnel.section("resources-usage", {kind: "legend", name: "Usage", items: () => [stored("legend")]});
  Funnel.section("panel:resources-usage", {kind: "legend", name: "Usage", items: () => [stored("cpu")]});
  Funnel.section("tasks/match", {kind: "show", name: "Match", items: () => ["commit", "ask"].map(stored)});
  Funnel.section("rules/queue", {kind: "show", name: "Queue", items: () => ["gate"].map(stored)});
  out.keys = ["panel:tasks/match", "tasks/match", "agent:Skills"].map((key) => Panels.filterKey(key));

  ViewStore.start({funnel: {widgets: {"resources-accounts": {columns: ["email"]}}}});
  pins = ["panel:resources-accounts", "panel:resources-usage"];
  out.home = pageWidgets();
  out.badge = Funnel.count(pageWidgets());
  const table = {};
  accountColumnsShown({querySelector: () => table});
  out.tile = table.hidden;
  pins = ["panel:resources-usage"];
  out.ownHome = pageWidgets();
  pins = ["panel:stream/queue"];
  out.queueHome = pageWidgets();

  ViewStore.start({funnel: {widgets: {"panel:resources-accounts": {columns: ["email"]}, "panel:tasks/match": {show: ["ask"]}, "panel:radio-log": {show: ["x"]}, "resources-accounts": {columns: ["note"]}, github: {show: ["owner:acme"]}}}});
  dropTilePicks();
  out.dropped = ViewStore.get("funnel.widgets");

  stream.events = [{id: "ev1", ts: 40, agent: "Skills"}];
  stream.entries = [{id: "e1", ts: 30, agent: "Skills"}, {id: "e2", ts: 20, agent: "Hidden"}, {id: "e3", ts: 10, agent: "Skills", muted: true}, {id: "e4", ts: 50, agent: "Main 2.0"}, {id: "e5", ts: 5, agent: "Hidden", waiting: true, kind: "review"}, {id: "e6", ts: 4, agent: "Unpicked", waiting: true, kind: "review"}];
  out.stream = {page: streamRows([]).map((entry) => entry.id), widget: homeStream({w: 6, h: 4}).kids};

  redrawFiltered();
  out.redraw = {...draws};
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""
FILTER_KEY = "const filterKey = (key) => (key.startsWith(`${PANEL}:`) ? key.slice(PANEL.length + 1) : key);"


def picked(name: str, text: str) -> str:
    """Args:
        name: a template of PICKS.
        text: its source.

    Returns:
        Its picked constants and functions, each const turned var so the probe reaches them.
    """
    parts = []
    for symbol in PICKS[name]:
        found = re.search(rf"^  const {symbol} = [^\n]*;$", text, re.MULTILINE) or re.search(rf"^  (?:function {symbol}\(|const {symbol} = ).*?^  [}}\]];?$", text, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} lost {symbol}")
        parts.append(found.group(0).replace(f"const {symbol} = ", f"var {symbol} = "))
    return "\n".join(parts)


def probed(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: per template file an (old, new) replacement applied once, a negative control; None for the templates as
            they are.

    Returns:
        What PROBE found over the tile keys, the Home funnel, the dropped tile picks, the Stream widget and the redraw.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        old, new = (changes or {}).get(name, ("", ""))
        if old:
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    script = "\n".join([*(read(name) for name in MODULES), *(picked(name, read(name)) for name in PICKS)])
    done = subprocess.run(["node", "-e", PROBE, script], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestWidgetFilters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_tile_resolves_to_its_pages_filter_key_and_home_lists_the_page_picks(self):
        self.assertEqual(self.data["keys"], ["tasks/match", "tasks/match", "agent:Skills"])
        self.assertEqual(self.data["home"], ["panel:resources-accounts", "panel:resources-usage", "resources-accounts"])
        self.assertEqual(self.data["badge"], 1)

    def test_negative_control_without_the_tile_key_resolved_home_lists_no_page_picks(self):
        found = probed({"panels.js": (FILTER_KEY, "const filterKey = (key) => key;")})
        self.assertEqual((found["home"], found["badge"]), (["panel:resources-accounts", "panel:resources-usage"], 0))

    def test_the_page_picks_hide_the_same_columns_in_the_widget(self):
        self.assertEqual(self.data["tile"], ["email"])

    def test_negative_control_with_the_old_tile_key_the_page_picks_do_not_apply(self):
        found = probed({"page-accounts.js": ('Funnel.flipped(ACCOUNT_PAGE, "columns")', 'Funnel.flipped("panel:resources-accounts", "columns")')})
        self.assertEqual(found["tile"], [])

    def test_a_tile_that_keeps_picks_of_its_own_lists_no_second_section_of_its_page(self):
        self.assertEqual(self.data["ownHome"], ["panel:resources-usage"])

    def test_negative_control_without_the_own_picks_check_home_lists_the_page_section_twice(self):
        found = probed({"page-funnel.js": ("tiles.filter((key) => !keepsPicks(key)).map(", "tiles.map(")})
        self.assertEqual(found["ownHome"], ["panel:resources-usage", "resources-usage"])

    def test_the_queue_tile_lists_the_queue_section_whose_picks_it_shares(self):
        self.assertEqual(self.data["queueHome"], ["panel:stream/queue", "rules/queue"])

    def test_negative_control_without_the_tile_section_map_the_queue_tile_lists_no_queue_section(self):
        found = probed({"page-funnel.js": ("TILE_SECTIONS[key] || Panels.filterKey(key)", "Panels.filterKey(key)")})
        self.assertEqual(found["queueHome"], ["panel:stream/queue"])

    def test_only_the_retired_tile_keys_are_dropped_and_every_other_key_stays(self):
        kept = {"panel:tasks/match": {"show": ["ask"]}, "panel:radio-log": {"show": ["x"]}, "resources-accounts": {"columns": ["note"]}, "github": {"show": ["owner:acme"]}}
        self.assertEqual(self.data["dropped"], kept)

    def test_negative_control_without_the_drop_the_tile_picks_stay_stored(self):
        found = probed({"page-funnel.js": ("if (stale.length) {", "if (false) {")})
        self.assertEqual(found["dropped"]["panel:resources-accounts"], {"columns": ["email"]})

    def test_negative_control_dropping_every_tile_key_without_a_section_at_boot_loses_picks_of_a_later_section(self):
        found = probed({"page-funnel.js": ("RETIRED_PICKS.includes(widget));", "Panels.filterKey(widget) !== widget && !keepsPicks(widget));")})
        self.assertNotIn("panel:radio-log", found["dropped"])

    def test_the_stream_widget_lists_the_rows_of_its_page_and_what_waits_stays_when_its_agent_went_silent(self):
        self.assertEqual(self.data["stream"], {"page": ["e4", "ev1", "e1", "e5"], "widget": ["e4", "ev1", "e1", "e5"]})

    def test_negative_control_every_entry_in_the_stream_widget_shows_rows_its_page_hides(self):
        found = probed({"page-home.js": ("streamRows(staleRequests())", "[...stream.events, ...stream.entries].sort((a, b) => b.ts - a.ts)")})
        self.assertEqual(found["stream"]["widget"], ["e4", "ev1", "e1", "e2", "e3", "e5", "e6"])

    def test_a_filter_change_redraws_match_and_the_home_widgets_off_the_match_page(self):
        self.assertEqual(self.data["redraw"], {"tasks": 1, "match": 1, "home": 1, "paint": 1, "instant": True})

    def test_negative_control_a_match_redraw_that_animates_moves_the_widget_on_every_pick(self):
        found = probed({"page-tasks-filter.js": ("    drawMatch(true, true);\n", "    drawMatch(true);\n")})
        self.assertEqual((found["redraw"]["match"], found["redraw"]["instant"]), (1, False))

    def test_negative_control_a_redraw_of_match_only_on_its_page_leaves_the_widgets_stale(self):
        found = probed({"page-tasks-filter.js": ("    drawMatch(true, true);\n    drawHome();\n", "    if (ui.screen === \"match\") {\n      drawMatch(true, true);\n    }\n")})
        self.assertEqual((found["redraw"]["match"], found["redraw"]["home"]), (0, 0))


if __name__ == "__main__":
    unittest.main()
