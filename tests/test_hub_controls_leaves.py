from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import NAV
from test_hub_tab_flyout import DOM_STUB

LEAVES_PROBE = DOM_STUB + r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const built = [];
const hashes = [];
const seen = {};
const builder = (name) => () => { built.push(name); return new El("div", {"data-built": name}); };
const fetched = [];
const fetching = (name) => () => {
  context.fetch(`/api/${name}`);
  return builder(name)();
};
const main = new El("main", {id: "main"});
main.connected = true;
const context = vm.createContext({
  fetch: (path) => {
    fetched.push(String(path));
    return new Promise(() => {});
  },
  Nav: require(`${dir}/nav.js`), Glossary: {RULE_HINTS: {}}, Object, String, Array, Map, Set, JSON, Math, Boolean, Number, Date, seen,
  h, icon, named, pill: (text, tone) => h("span", {class: "pill", "data-tone": tone}, text), counter: (count) => h("span", {class: "counter"}, String(count)),
  boxHead: (label, cls, ...kids) => h("div", {class: "box-head", "aria-label": label}, ...kids), PageBar: {tools: (screen, node) => node},
  ui: {screen: "rules", views: {rules: "rules/skips"}}, state: {rules: [], schedules: null},
  window: {innerHeight: @TALL@, setTimeout: () => 0, clearTimeout: () => {}, requestAnimationFrame: () => 0, history: {replaceState: (one, two, hash) => hashes.push(hash)}}, document: doc,
  githubSkipsSection: builder("skips"), hubRulesForm: builder("dialogs"), schedulesPanel: builder("schedules"),
  modelsPanel: fetching("models"), agentLinesPanel: fetching("agent-settings"), notesPanel: fetching("notes"), circlesPanel: fetching("circles"), diffsPanel: builder("diffs"), keysPanel: builder("keys"), limitsLeaf: builder("limits"), machineControls: builder("machine"), stripControls: builder("strip"),
});
vm.runInContext(["page-leafpager.js", "page-firewall.js", "page-rules.js"].map((name) => fs.readFileSync(`${dir}/${name}`, "utf8")).join("\n"), context);
vm.runInContext("const realPage = controlsPage; controlsPage = (leaves, bar) => { seen.keys = Object.keys(leaves); return realPage(leaves, bar); };", context);
const shown = () => main.querySelectorAll(".controls-leaf").map((leaf) => ({leaf: leaf.attrs["data-leaf"], id: leaf.id, label: leaf.attrs["aria-label"]}));
const pagerOf = () => {
  const pager = main.querySelector(".leaf-pager");
  if (!pager) {
    return null;
  }
  const [back, next] = pager.querySelectorAll("button");
  return {at: pager.querySelector(".leaf-pager-at").textContent, back: [back.textContent, back.attrs["aria-label"], back.attrs["data-tip"], "disabled" in back.attrs], next: [next.textContent, next.attrs["aria-label"], "disabled" in next.attrs]};
};
const items = () => main.querySelectorAll("li").map((item) => item.querySelector("code").textContent);
const out = {};
main.append(context.rulesScreen());
out.first = {shown: shown(), built: [...built], keys: seen.keys, adopted: context.ui.views.rules};
out.dialogs = {picked: context.controlsPick("rules/dialogs"), shown: shown(), built: [...built], hashes: [...hashes]};
out.back = {stepped: context.controlsStep(-1), shown: shown(), built: [...built]};
vm.runInContext("firewall.data = {patterns: Array.from({length: 23}, (_, at) => ({label: 'never', pattern: `p${at}`})), groups: [], files: [], sets: [], days: 7}", context);
out.patterns = {picked: context.controlsPick("rules/patterns"), items: items(), pager: pagerOf(), hash: hashes.at(-1)};
main.querySelector(".leaf-pager").querySelectorAll("button")[1].click();
out.second = {items: items(), pager: pagerOf()};
main.querySelector(".leaf-pager").querySelectorAll("button")[1].click();
out.third = {items: items(), pager: pagerOf()};
vm.runInContext("firewall.data.patterns = firewall.data.patterns.slice(0, 5)", context);
context.controlsPick("rules/patterns");
out.short = {items: items(), pager: pagerOf()};
main.replaceChildren();
out.offPage = {picked: context.controlsPick("models"), built: built.length};
main.append(context.rulesScreen());
const timers = [];
context.window.setTimeout = (run) => timers.push(run);
const resize = (height) => {
  context.window.innerHeight = height;
  context.repageLeaf();
  timers.splice(0).forEach((run) => run());
};
vm.runInContext("firewall.data.patterns = Array.from({length: 23}, (_, at) => ({label: 'never', pattern: `p${at}`}))", context);
context.controlsPick("rules/patterns");
main.querySelector(".leaf-pager").querySelectorAll("button")[1].click();
out.resized = [{items: items(), pager: pagerOf()}];
resize(@SHORT@);
out.resized.push({items: items(), pager: pagerOf()});
resize(@TALL@);
out.resized.push({items: items(), pager: pagerOf()});
context.controlsPick("models");
const typed = main.querySelector("[data-built]");
typed.attrs.value = "typed";
const mark = {built: built.length, fetched: fetched.length};
resize(@SHORT@);
out.kept = {same: main.querySelector("[data-built]") === typed, value: typed.attrs.value, built: built.length - mark.built, fetched: fetched.slice(mark.fetched)};
context.controlsShow("models");
out.rebuilt = {same: main.querySelector("[data-built]") === typed, built: built.length - mark.built, fetched: fetched.slice(mark.fetched)};
console.log(JSON.stringify(out));
"""
PAGE_PROBE = r"""
const Nav = require(process.argv[1]);
const {heights, tiny, sweep, long, bounds} = JSON.parse(process.argv[2]);
const size = (height) => Nav.pageSize(height);
console.log(JSON.stringify({
  sizes: heights.map(size), tiny: tiny.map(size), sweep: sweep.map(size),
  pages: heights.map((height) => Nav.pageOf(long, size(height), 0).pages),
  fit: heights.map((height) => [Nav.pageOf(size(height), size(height), 0).pages, Nav.pageOf(size(height) + 1, size(height), 0).pages]),
  bounds: bounds.map(([count, rows, at]) => Nav.pageOf(count, rows, at)),
}));
"""
HEIGHTS = (1080, 768, 600)
TALL_HEIGHT = HEIGHTS[1]
SHORT_HEIGHT = 520
TINY = (0, 120)
SWEEP = tuple(range(200, 1600, 7))
LONG_LIST = 100
BOUNDS = (
    ((23, 10, 0), {"page": 0, "pages": 3, "start": 0, "end": 10}),
    ((23, 10, 2), {"page": 2, "pages": 3, "start": 20, "end": 23}),
    ((23, 10, 9), {"page": 2, "pages": 3, "start": 20, "end": 23}),
    ((23, 10, -4), {"page": 0, "pages": 3, "start": 0, "end": 10}),
    ((23, 10, 1.7), {"page": 1, "pages": 3, "start": 10, "end": 20}),
    ((20, 10, 1), {"page": 1, "pages": 2, "start": 10, "end": 20}),
    ((0, 10, 3), {"page": 0, "pages": 1, "start": 0, "end": 0}),
)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLeafPageSize(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        asked = {"heights": HEIGHTS, "tiny": TINY, "sweep": SWEEP, "long": LONG_LIST, "bounds": [case for case, _ in BOUNDS]}
        done = subprocess.run(["node", "-e", PAGE_PROBE, str(NAV), json.dumps(asked)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)

    def test_the_page_size_shrinks_with_the_window_height_at_three_heights(self):
        sizes = self.data["sizes"]
        self.assertTrue(all(isinstance(size, int) and size >= 1 for size in sizes), sizes)
        self.assertEqual(sizes, sorted(set(sizes), reverse=True), dict(zip(HEIGHTS, sizes, strict=True)))

    def test_the_page_size_never_drops_as_the_window_grows_and_keeps_a_floor_under_any_height(self):
        sweep, tiny = self.data["sweep"], self.data["tiny"]
        self.assertEqual(sweep, sorted(sweep))
        self.assertEqual(len(set(tiny)), 1, tiny)
        self.assertTrue(1 <= tiny[0] <= min(sweep), (tiny, min(sweep)))

    def test_shrinking_the_window_raises_the_page_count_of_a_long_list(self):
        pages = self.data["pages"]
        self.assertEqual(pages, sorted(pages), dict(zip(HEIGHTS, pages, strict=True)))
        self.assertLess(pages[0], pages[-1], pages)

    def test_one_page_holds_exactly_the_page_size_and_one_row_more_turns_a_page(self):
        self.assertEqual(self.data["fit"], [[1, 2]] * len(HEIGHTS))

    def test_the_pager_clamps_the_asked_page_into_the_list_and_slices_its_rows(self):
        for (case, expected), found in zip(BOUNDS, self.data["bounds"], strict=True):
            with self.subTest(case=case):
                self.assertEqual(found, expected)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestControlsLeaves(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probe = LEAVES_PROBE.replace("@TALL@", str(TALL_HEIGHT)).replace("@SHORT@", str(SHORT_HEIGHT))
        done = subprocess.run(["node", "-e", probe, str(NAV.parent)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.data = json.loads(done.stdout)
        leaves = subprocess.run(["node", "-e", "console.log(JSON.stringify(require(process.argv[1]).leaves('rules')))", str(NAV)], capture_output=True, text=True, timeout=60, check=True)
        cls.leaves = json.loads(leaves.stdout)

    def test_rules_screen_has_one_builder_per_leaf_of_the_registry(self):
        self.assertEqual(sorted(self.data["first"]["keys"]), sorted(self.leaves))

    def test_only_the_asked_leaf_is_built_and_shown(self):
        first = self.data["first"]
        self.assertEqual(first["shown"], [{"leaf": "rules/skips", "id": "controls-rules-skips", "label": "Rules › GitHub skip rules"}])
        self.assertEqual(first["built"], ["skips"])
        self.assertIsNone(first["adopted"])

    def test_picking_a_leaf_swaps_the_page_builds_only_that_leaf_and_names_it_in_the_hash(self):
        dialogs = self.data["dialogs"]
        self.assertTrue(dialogs["picked"])
        self.assertEqual([one["leaf"] for one in dialogs["shown"]], ["rules/dialogs"])
        self.assertEqual(dialogs["built"], ["skips", "dialogs"])
        self.assertEqual(dialogs["hashes"], ["#rules/rules/dialogs"])

    def test_the_bracket_step_moves_to_the_leaf_before(self):
        back = self.data["back"]
        self.assertTrue(back["stepped"])
        self.assertEqual([one["leaf"] for one in back["shown"]], ["rules/skips"])
        self.assertEqual(back["built"], ["skips", "dialogs", "skips"])

    def test_a_list_longer_than_the_screen_pages_instead_of_scrolling(self):
        patterns = self.data["patterns"]
        self.assertTrue(patterns["picked"])
        self.assertEqual(patterns["hash"], "#rules/rules/patterns")
        self.assertEqual(patterns["items"], [f"p{at}" for at in range(10)])
        self.assertEqual(patterns["pager"], {"at": "1/3", "back": ["◀", "Previous page", "Previous page", True], "next": ["▶", "Next page", False]})

    def test_next_turns_the_page_and_the_last_page_holds_the_rest(self):
        self.assertEqual(self.data["second"]["items"], [f"p{at}" for at in range(10, 20)])
        self.assertEqual(self.data["second"]["pager"]["at"], "2/3")
        self.assertEqual(self.data["third"]["items"], ["p20", "p21", "p22"])
        self.assertEqual(self.data["third"]["pager"]["at"], "3/3")
        self.assertTrue(self.data["third"]["pager"]["next"][2])

    def test_negative_control_a_list_that_fits_shows_no_pager(self):
        self.assertEqual(self.data["short"], {"items": ["p0", "p1", "p2", "p3", "p4"], "pager": None})

    def test_negative_control_a_pick_off_the_controls_page_builds_nothing(self):
        self.assertEqual(self.data["offPage"], {"picked": False, "built": 3})

    def test_after_a_resize_the_row_that_was_first_visible_is_still_visible(self):
        before, shrunk, grown = self.data["resized"]
        self.assertEqual(before["items"][0], "p10", before)
        self.assertLess(len(shrunk["items"]), len(before["items"]), shrunk)
        self.assertIn("p10", shrunk["items"], shrunk)
        self.assertIn(shrunk["items"][0], grown["items"], grown)
        pages = [int(found["pager"]["at"].split("/")[1]) for found in (before, shrunk, grown)]
        self.assertEqual((pages[0] < pages[1], pages[2]), (True, pages[0]), pages)

    def test_a_resize_draws_no_leaf_without_a_paged_list_anew_so_its_typed_input_stays_and_no_fetch_starts(self):
        self.assertEqual(self.data["kept"], {"same": True, "value": "typed", "built": 0, "fetched": []})

    def test_negative_control_rebuilding_that_leaf_replaces_its_node_and_fetches_again(self):
        self.assertEqual(self.data["rebuilt"], {"same": False, "built": 1, "fetched": ["/api/models"]})


if __name__ == "__main__":
    unittest.main()
