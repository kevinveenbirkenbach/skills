"""Exercise requirement 142 and decision 14: one filter in the bottom bar with Everywhere and This page groups, the widget sections kept in the view store."""

from __future__ import annotations

import copy
import json
import re
import subprocess
import unittest

from hub_case import HubCase
from hub_support import HOST_STATE, HUB, server
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.viewstore import FUNNEL_WIDGETS, VIEW, valid_view, value_at

TEMPLATES = HUB / "templates"
MODULES = ("view-store.js", "funnel.js")
DOM = r"""
const vm = require("vm");
class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, kids: [], parent: null, listeners: {}, hidden: false, open: false, disabled: false, colSpan: 1, dataset: {}});
  }
  getBoundingClientRect() {
    return {left: 0, right: 0, top: 0, bottom: 0, width: 0, height: 0};
  }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
  }
  getAttribute(key) {
    return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null;
  }
  hasAttribute(key) {
    return Object.hasOwn(this.attrs, key);
  }
  addEventListener(name, run) {
    (this.listeners[name] ||= []).push(run);
  }
  append(...nodes) {
    for (const node of nodes) {
      if (node instanceof El) {
        node.parent = this;
      }
      this.kids.push(node);
    }
  }
  replaceChildren(...nodes) {
    this.kids.filter((kid) => kid instanceof El).forEach((kid) => {
      kid.parent = null;
    });
    this.kids = [];
    this.append(...nodes);
  }
  get isConnected() {
    let at = this;
    while (at.parent) {
      at = at.parent;
    }
    return at === body;
  }
  get textContent() {
    return this.kids.map((kid) => (kid instanceof El ? kid.textContent : String(kid))).join("");
  }
  set textContent(value) {
    this.kids = [String(value)];
  }
  all() {
    return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]);
  }
  contains(node) {
    return node === this || this.all().includes(node);
  }
  querySelectorAll(selector) {
    const attr = selector.match(/^\[([a-z-]+)\]$/)[1];
    return this.all().filter((node) => node.getAttribute(attr) !== null);
  }
  focus() {
    document.activeElement = this;
  }
  click() {
    (this.listeners.click || []).forEach((run) => run({stopPropagation: () => null}));
  }
}
const body = new El("body");
const document = {
  activeElement: null,
  createElement: (tag) => new El(tag),
  createElementNS: (ns, tag) => new El(tag),
  getElementById: () => ({textContent: JSON.stringify({funnel: {widgets: {}}, legend: {views: {}, tiles: {}}})}),
};
"""
PROBE = DOM + r"""
const sandbox = {document, body, out: {}, setTimeout: () => 0, clearTimeout: () => null, El};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const changes = [];
  const kinds = (widget) => Funnel.KINDS.map(([kind]) => kind).filter((kind) => Funnel.items(widget, kind).length);
  const textOf = (node) => node.textContent;
  const find = (root, test) => root.all().find(test);
  const classed = (node, name) => (node.getAttribute("class") || "").split(" ").includes(name);
  const legend = {cpu: true, ram: true, shown: true};
  Funnel.section("tasks/match", {kind: "show", items: () => [
    {id: "commit", label: "Commit", group: "Kind", count: 3}, {id: "ask", label: "Ask", group: "Kind", count: 1},
    {id: "hidden-cards", label: "Show hidden cards", group: "Cards", switch: true, fallback: false},
  ]});
  Funnel.section("resources-hardware", {kind: "legend", name: "Hardware", items: () => [
    {id: "legend", label: "Legend", switch: true, on: legend.shown}, {id: "cpu", label: "CPU", on: legend.cpu, tone: "res-c0"}, {id: "ram", label: "RAM", on: legend.ram},
  ], onChange: (id, on) => {
    changes.push([id, on]);
    legend[id === "legend" ? "shown" : id] = on;
  }});
  Funnel.section("resources-accounts", {kind: "columns", name: "Accounts", items: () => [{id: "email", label: "Email"}, {id: "note", label: "Note"}]});
  Funnel.section("panel:resources-accounts", {kind: "columns", name: "Accounts", items: () => [{id: "email", label: "Email"}, {id: "note", label: "Note"}]});
  out.sections = {match: kinds("tasks/match"), hardware: kinds("resources-hardware"), accounts: kinds("resources-accounts"), none: kinds("stream"), has: [Funnel.has("tasks/match"), Funnel.has("stream")]};
  out.counts = {before: Funnel.count(["tasks/match", "resources-hardware", "resources-accounts"])};

  Funnel.flip("resources-accounts", "columns", "email", true);
  Funnel.flip("tasks/match", "show", "ask", true);
  Funnel.flip("tasks/match", "show", "hidden-cards", true);
  out.stored = ViewStore.get("funnel.widgets");
  out.tile = Funnel.items("panel:resources-accounts", "columns").map((item) => [item.id, item.on]);
  out.counts.after = [Funnel.count(["tasks/match"]), Funnel.count(["resources-accounts"]), Funnel.count(["panel:resources-accounts"]), Funnel.count(["tasks/match", "resources-accounts"])];

  const cur = {id: "match", name: "Match", widgets: []};
  const global = {active: 0, resets: 0};
  const dock = new El("footer");
  const main = new El("main");
  body.append(dock, main);
  Funnel.page("match", {name: "Match", widgets: () => ["tasks/match"]});
  Funnel.section("rules/queue", {kind: "show", name: "Queue", items: () => [{id: "class:gate", label: "gate", group: "Kinds", count: 2}, {id: "agent:Main", label: "Main", group: "Agents", count: 1}]});
  Funnel.page("rules/queue", {name: "Queue", widgets: () => ["rules/queue"]});
  const everywhere = () => [{id: "agent", label: "Agents", glyph: "bi-people", count: 0, draw: () => [new El("p")]}, {id: "silent", label: "Silent > 1 d: 10 hidden", glyph: "bi-moon", count: global.active, draw: () => [new El("p")]}];
  const shell = Funnel.shell({section: () => ({id: cur.id, name: cur.name}), widgets: () => cur.widgets, general: everywhere, sig: () => String(global.active), active: () => global.active,
    reset: () => {
      global.resets += 1;
      global.active = 0;
    }}, "Filter");
  dock.append(shell);
  const anchors = [
    Funnel.button(() => ["tasks/match"], "Filter", "tasks/match", {extra: () => null}),
    Funnel.button(() => ["resources-accounts"], "Data view settings", "data"),
    Funnel.button(() => [], "Filter artifacts", "artifacts", {general: () => [{id: "type", label: "Type", glyph: "bi-tags", count: 1, draw: () => [new El("p")]}], active: () => 1, sig: () => "a"}),
  ];
  main.append(...anchors);
  Funnel.paint();
  out.single = {funnels: body.all().filter((node) => node.tag === "details" && classed(node, "funnel")).length, anchors: anchors.map((anchor) => [anchor.tag, anchor.getAttribute("hidden"), anchor.getAttribute("class")])};
  main.replaceChildren(anchors[0]);

  const [summary, box] = shell.kids;
  const badge = () => textOf(summary.kids[1]);
  const groups = () => box.all().filter((node) => node.getAttribute("data-group") !== null).map((group) => [group.getAttribute("data-group"), textOf(group.kids[0]),
    group.all().filter((node) => node.getAttribute("role") === "tab").map((tab) => tab.getAttribute("data-cat"))]);
  const pane = () => box.kids[2];
  shell.open = true;
  Funnel.paint();
  out.match = {groups: groups(), badge: badge(), active: shell.getAttribute("data-active"), title: summary.getAttribute("title"), cls: shell.getAttribute("class"), key: shell.getAttribute("data-funnel")};
  out.opened = Funnel.open();
  const titles = (root) => root.all().filter((node) => node.tag === "h4").map(textOf);
  const items = (root) => root.all().filter((node) => node.getAttribute("data-funnel-item") !== null).map((node) => [node.getAttribute("data-section"), node.getAttribute("data-funnel-item"), node.getAttribute("aria-pressed")]);
  out.menu = {pane: pane().getAttribute("data-cat"), titles: titles(pane()), items: items(pane()), groups: pane().all().filter((node) => node.getAttribute("class") === "funnel-group-title").map(textOf)};
  const all = find(pane(), (node) => classed(node, "funnel-all"));
  out.menu.showAll = {disabled: all.disabled, text: textOf(all)};
  find(pane(), (node) => node.getAttribute("data-funnel-item") === "commit").click();
  out.clicked = {stored: ViewStore.get("funnel.widgets")["tasks/match"], badge: badge(), items: items(pane())};
  find(pane(), (node) => node.getAttribute("data-funnel-item") === "commit").click();

  Object.assign(cur, {id: "resources", name: "Resources", widgets: ["tasks/match", "resources-hardware", "resources-accounts", "stream"]});
  main.replaceChildren();
  Funnel.open();
  out.top = {badge: badge(), widgets: pane().all().filter((node) => node.getAttribute("class") === "funnel-widget").map(textOf), titles: titles(pane()), label: textOf(find(box, (node) => node.getAttribute("data-cat") === "view" && node.getAttribute("role") === "tab"))};
  find(pane(), (node) => node.getAttribute("data-funnel-item") === "cpu").click();
  out.legend = {changes: [...changes], count: Funnel.count(["resources-hardware"])};
  find(pane(), (node) => node.getAttribute("data-funnel-item") === "legend").click();
  out.legend.afterSwitch = {changes: [...changes], count: Funnel.count(["resources-hardware"])};
  changes.length = 0;
  out.pageBadge = badge();
  find(pane(), (node) => classed(node, "funnel-all")).click();
  out.showAll = {stored: ViewStore.get("funnel.widgets"), changes: [...changes], legend: {...legend}, count: Funnel.count(["tasks/match", "resources-hardware", "resources-accounts"]), badge: badge()};

  Object.assign(cur, {id: "rules/queue", name: "Queue", widgets: []});
  Funnel.paint();
  out.queue = {groups: groups(), badge: badge()};
  Funnel.flip("rules/queue", "show", "class:gate", true);
  Funnel.paint();
  out.queue.flipped = [badge(), shell.getAttribute("data-active")];
  global.active = 2;
  Funnel.paint();
  out.queue.global = [badge(), Funnel.active()];
  find(box, (node) => classed(node, "funnel-reset")).click();
  Funnel.paint();
  out.queue.cleared = {resets: global.resets, stored: ViewStore.get("funnel.widgets")["rules/queue"] || null, badge: badge(), disabled: find(box, (node) => classed(node, "funnel-reset")).disabled};

  Object.assign(cur, {id: "artifacts", name: "Artifacts", widgets: []});
  main.replaceChildren(anchors[2]);
  Funnel.paint();
  out.artifacts = {groups: groups(), badge: badge()};

  Object.assign(cur, {id: "radio", name: "Radio", widgets: []});
  main.replaceChildren();
  Funnel.paint();
  out.radio = {groups: groups(), none: box.all().filter((node) => classed(node, "funnel-cats-none")).map(textOf)};

  const table = new El("table");
  const row = (spans) => {
    const tr = new El("tr");
    tr.cells = spans.map((span) => Object.assign(new El("td"), {colSpan: span}));
    return tr;
  };
  table.rows = [row([1, 1, 1, 1]), row([3, 1]), row([1, 1, 1, 1])];
  Funnel.hideColumns(table, ["active", "provider", "email", "note"], new Set(["provider", "note"]));
  out.columns = table.rows.map((tr) => tr.cells.map((cell) => [cell.hidden, cell.colSpan]));
  Funnel.hideColumns(table, ["active", "provider", "email", "note"], new Set());
  out.columnsBack = table.rows.map((tr) => tr.cells.map((cell) => [cell.hidden, cell.colSpan]));
  try {
    Funnel.section("x", {kind: "filters", items: () => []});
  } catch (error) {
    out.badKind = error.message;
  }

  let waiting = 2;
  Funnel.section("warned", {kind: "show", items: () => [{id: "commit", label: "Commit"}], warn: () => waiting});
  Funnel.flip("warned", "show", "commit", true);
  Object.assign(cur, {id: "warned", name: "Warned", widgets: ["warned"]});
  const look = () => [shell.getAttribute("data-warn"), badge(), shell.getAttribute("data-active"), summary.getAttribute("title")];
  Funnel.paint();
  out.amber = [look()];
  waiting = 0;
  Funnel.paint();
  out.amber.push(look());
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def probed(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: template name to (old, new), one replacement each, for the negative controls.

    Returns:
        What PROBE found over view-store.js and funnel.js.
    """
    parts = []
    for name in MODULES:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        old, new = (changes or {}).get(name, ("", ""))
        if old:
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        parts.append(text)
    done = subprocess.run(["node", "-e", PROBE, "\n".join(parts)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestFunnelMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_each_widget_lists_only_the_sections_it_registered(self):
        self.assertEqual(self.data["sections"], {"match": ["show"], "hardware": ["legend"], "accounts": ["columns"], "none": [], "has": [True, False]})

    def test_the_count_covers_filters_off_their_default_and_skips_switches(self):
        self.assertEqual(self.data["counts"], {"before": 0, "after": [1, 1, 0, 2]})

    def test_state_is_kept_per_widget_in_the_view_store(self):
        self.assertEqual(self.data["stored"], {"resources-accounts": {"columns": ["email"]}, "tasks/match": {"show": ["ask", "hidden-cards"]}})
        self.assertEqual(self.data["tile"], [["email", True], ["note", True]])

    def test_exactly_one_funnel_exists_and_every_widget_funnel_is_a_hidden_anchor(self):
        self.assertEqual(self.data["single"]["funnels"], 1)
        self.assertEqual(self.data["single"]["anchors"], [["span", "", "funnel-anchor"]] * 3)

    def test_negative_control_a_widget_funnel_of_its_own_makes_a_second_funnel(self):
        found = probed({"funnel.js": ('const anchor = el("span", {class: "funnel-anchor"', 'const anchor = el("details", {class: "menu funnel"')})
        self.assertEqual(found["single"]["funnels"], 4)

    def test_match_lists_everywhere_first_then_this_page_match_with_its_sections(self):
        self.assertEqual(self.data["match"]["groups"], [["everywhere", "Everywhere", ["agent", "silent"]], ["page", "This page: Match", ["view"]]])
        self.assertEqual((self.data["match"]["cls"], self.data["match"]["key"]), ("menu funnel funnel-panel funnel-shell", "page"))

    def test_queue_lists_everywhere_then_this_page_queue(self):
        self.assertEqual(self.data["queue"]["groups"], [["everywhere", "Everywhere", ["agent", "silent"]], ["page", "This page: Queue", ["view"]]])

    def test_a_page_part_with_its_own_categories_lists_them_under_this_page(self):
        self.assertEqual(self.data["artifacts"]["groups"], [["everywhere", "Everywhere", ["agent", "silent"]], ["page", "This page: Artifacts", ["here:type"]]])
        self.assertEqual(self.data["artifacts"]["badge"], "1")

    def test_a_page_without_entries_shows_no_this_page_group(self):
        self.assertEqual(self.data["radio"]["groups"], [["everywhere", "Everywhere", ["agent", "silent"]]])
        self.assertEqual(self.data["radio"]["none"], [])

    def test_the_badge_counts_the_active_filters_of_the_page_and_everywhere(self):
        self.assertEqual((self.data["match"]["badge"], self.data["match"]["active"]), ("1", "1"))
        self.assertEqual(self.data["match"]["title"], "Filter: 1 filter active; everywhere and on this page: Match")
        self.assertEqual(self.data["queue"]["badge"], "")
        self.assertEqual(self.data["queue"]["flipped"], ["1", "1"])
        self.assertEqual(self.data["queue"]["global"], ["3", 3])

    def test_negative_control_a_badge_without_the_everywhere_filters_misses_them(self):
        found = probed({"funnel.js": ("return Number(entry.spec.active()) + own + count(widgetsHere());", "return own + count(widgetsHere());")})
        self.assertEqual(found["queue"]["global"], ["1", 1])

    def test_clear_resets_everywhere_and_the_page(self):
        self.assertEqual(self.data["queue"]["cleared"], {"resets": 1, "stored": None, "badge": "", "disabled": True})

    def test_the_page_pane_lists_the_show_section_grouped_with_counts_and_show_all(self):
        self.assertTrue(self.data["opened"])
        menu = self.data["menu"]
        self.assertEqual(menu["pane"], "view")
        self.assertEqual(menu["titles"], ["Show"])
        self.assertEqual(menu["groups"], ["Kind", "Cards"])
        self.assertEqual(menu["items"], [["show", "commit", "true"], ["show", "ask", "false"], ["show", "hidden-cards", "true"]])
        self.assertEqual(menu["showAll"], {"disabled": False, "text": "Show all"})

    def test_a_click_stores_the_item_and_repaints_the_badge_and_the_open_pane(self):
        self.assertEqual(self.data["clicked"]["stored"], {"show": ["ask", "hidden-cards", "commit"]})
        self.assertEqual(self.data["clicked"]["badge"], "2")
        self.assertIn(["show", "commit", "false"], self.data["clicked"]["items"])

    def test_this_page_lists_every_widget_of_the_page_with_its_name(self):
        self.assertEqual(self.data["top"]["widgets"], ["tasks/match", "Hardware", "Accounts"])
        self.assertEqual(self.data["top"]["titles"], ["Show", "Legend", "Columns"])
        self.assertEqual(self.data["top"]["label"], "Show, Legend, Columns2")
        self.assertEqual(self.data["top"]["badge"], "2")

    def test_a_legend_series_toggles_through_its_owner_and_counts_while_off(self):
        self.assertEqual(self.data["legend"]["changes"], [["cpu", False]])
        self.assertEqual(self.data["legend"]["count"], 1)
        self.assertEqual(self.data["legend"]["afterSwitch"], {"changes": [["cpu", False], ["legend", False]], "count": 1})
        self.assertEqual(self.data["pageBadge"], "3")

    def test_show_all_resets_every_filter_and_keeps_the_switches(self):
        found = self.data["showAll"]
        self.assertEqual(found["stored"], {"tasks/match": {"show": ["hidden-cards"]}})
        self.assertEqual(found["changes"], [["cpu", True]])
        self.assertEqual(found["legend"], {"cpu": True, "ram": True, "shown": False})
        self.assertEqual((found["count"], found["badge"]), (0, ""))

    def test_hidden_columns_hide_their_cells_and_narrow_a_spanning_cell(self):
        self.assertEqual(self.data["columns"], [[[False, 1], [True, 1], [False, 1], [True, 1]], [[False, 2], [True, 1]], [[False, 1], [True, 1], [False, 1], [True, 1]]])
        self.assertEqual(self.data["columnsBack"], [[[False, 1]] * 4, [[False, 3], [False, 1]], [[False, 1]] * 4])

    def test_hidden_waiting_cards_turn_the_filter_amber_and_the_badge_keeps_the_filter_count(self):
        self.assertEqual(self.data["amber"], [
            ["2", "1", "1", "Filter: 2 waiting cards hidden by your filter; 1 filter active; everywhere and on this page: Warned"],
            ["0", "1", "1", "Filter: 1 filter active; everywhere and on this page: Warned"],
        ])

    def test_an_unknown_section_kind_is_refused(self):
        self.assertEqual(self.data["badKind"], "a funnel section must be show, legend or columns, not filters")

    def test_negative_control_without_the_columns_section_accounts_lose_their_columns(self):
        with self.assertRaises(AssertionError) as caught:
            probed({"funnel.js": (', ["columns", "Columns"]', "")})
        self.assertIn("a funnel section must be show, legend or columns, not columns", str(caught.exception))

    def test_negative_control_counting_switches_counts_the_hidden_cards_switch(self):
        found = probed({"funnel.js": ("const active = (item) => !item.switch && item.on !== item.fallback;", "const active = (item) => item.on !== item.fallback;")})
        self.assertEqual(found["counts"]["after"][0], 2)


GITHUB_NAMES = ("GITHUB_FUNNEL", "GITHUB_WIDGETS", "githubHidden", "githubApply", "githubItems", "githubPick")
GITHUB_REGISTERED = re.compile(r"^  GITHUB_WIDGETS\.forEach\(.*\);$", re.MULTILINE)
GITHUB_PROBE = r"""
const vm = require("vm");
const sandbox = {
  out: {}, draws: {stream: 0, tasks: 0}, asked: 0,
  document: {getElementById: () => ({textContent: JSON.stringify({funnel: {widgets: {}}})})},
  setTimeout: () => 0, clearTimeout: () => null,
  githubView: {data: {prs: [{repo: "acme/widget"}, {repo: "acme/widget"}, {repo: "Guild/Shared"}], issues: [{repo: "acme/tools"}]}},
};
sandbox.drawStream = () => {
  sandbox.draws.stream += 1;
};
sandbox.drawTasks = () => {
  sandbox.draws.tasks += 1;
};
sandbox.needGithub = () => {
  sandbox.asked += 1;
};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  Funnel.section("tasks/match", {kind: "show", items: () => [{id: "ask", label: "Ask", group: "Kind"}]});
  vm_registered();
  ViewStore.on(Funnel.PATH, githubApply);
  const row = (item) => [item.id, item.group, item.count, item.on];
  out.items = Funnel.items("tasks/match", "show").map(row);
  out.asked = asked;
  out.everywhere = GITHUB_WIDGETS.map((widget) => Funnel.items(widget, "show").filter((item) => item.spec.id === "github").length);
  const pick = (widget, id) => {
    const item = Funnel.items(widget, "show").find((one) => one.id === id);
    item.spec.onChange(item.id, !item.on);
  };
  pick("stream", "owner:acme");
  out.owner = {hidden: GitHubInbox.hiddenNow(), stored: ViewStore.get("funnel.widgets"), counts: GITHUB_WIDGETS.map((widget) => Funnel.count([widget])), draws: {...draws}, shown: GitHubInbox.shownRepo("acme/widget")};
  pick("tasks/match", "repo:guild/shared");
  out.repo = {hidden: GitHubInbox.hiddenNow(), item: row(Funnel.items("tasks/board", "show").find((item) => item.id === "repo:guild/shared"))};
  ViewStore.start({funnel: {widgets: {github: {show: ["repo:acme/tools"]}}}});
  out.reloaded = GitHubInbox.hiddenNow();
  Funnel.showAll(["tasks/match"]);
  out.showAll = {hidden: GitHubInbox.hiddenNow(), stored: ViewStore.get("funnel.widgets")};
`.replace("vm_registered();", process.argv[2]), sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def piece(source: str, name: str) -> str:
    """Args:
        source: a page template.
        name: a top-level function or const of it.

    Returns:
        Its definition, a const turned into a var so a probe can share it.
    """
    found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
    if found is None:
        raise AssertionError(f"{name} not found")
    return found.group(0).replace(f"const {name} = ", f"var {name} = ")


def github_probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: a snippet of page-funnel.js to replace once, for a negative control; empty for the template as it is.
        new: its replacement.

    Returns:
        What GITHUB_PROBE found over the GitHub owners and repositories of the Show sections.
    """
    source = (TEMPLATES / "page-funnel.js").read_text(encoding="utf-8")
    if old:
        if old not in source:
            raise AssertionError(f"page-funnel.js lost {old!r}")
        source = source.replace(old, new, 1)
    parts = [(TEMPLATES / name).read_text(encoding="utf-8") for name in ("github.js", *MODULES)]
    parts.extend(piece(source, name) for name in GITHUB_NAMES)
    registered = GITHUB_REGISTERED.search(source)
    if registered is None:
        raise AssertionError("page-funnel.js lost the GitHub sections")
    done = subprocess.run(["node", "-e", GITHUB_PROBE, "\n".join(parts), registered.group(0)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestFunnelGithub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = github_probed()

    def test_the_show_section_lists_the_widgets_own_items_then_owners_and_repositories_with_counts(self):
        self.assertEqual(self.data["items"], [
            ["ask", "Kind", None, True], ["owner:acme", "GitHub owners", 3, True], ["repo:acme/tools", "GitHub repositories", 1, True],
            ["repo:acme/widget", "GitHub repositories", 2, True], ["owner:guild", "GitHub owners", 1, True], ["repo:guild/shared", "GitHub repositories", 1, True],
        ])
        self.assertEqual(self.data["everywhere"], [5, 5, 5, 5])

    def test_hiding_an_owner_stores_it_once_hides_it_everywhere_and_redraws_stream_and_tasks(self):
        found = self.data["owner"]
        self.assertEqual(found["hidden"], {"owners": ["acme"], "repos": []})
        self.assertEqual(found["stored"], {"github": {"show": ["owner:acme"]}})
        self.assertEqual(found["counts"], [1, 1, 1, 1])
        self.assertEqual(found["draws"], {"stream": 1, "tasks": 1})
        self.assertFalse(found["shown"])

    def test_a_repository_hides_on_its_own_and_shows_off_on_every_widget(self):
        self.assertEqual(self.data["repo"], {"hidden": {"owners": ["acme"], "repos": ["guild/shared"]}, "item": ["repo:guild/shared", "GitHub repositories", 1, False]})

    def test_a_stored_set_is_applied_again_on_load(self):
        self.assertEqual(self.data["reloaded"], {"owners": [], "repos": ["acme/tools"]})

    def test_show_all_shows_every_owner_and_repository_again(self):
        self.assertEqual(self.data["showAll"], {"hidden": {"owners": [], "repos": []}, "stored": {}})

    def test_drawing_the_github_section_asks_for_the_github_data_the_stream_never_loads(self):
        self.assertEqual(self.data["asked"], 1)
        self.assertEqual(github_probed("    needGithub();\n", "")["asked"], 0)

    def test_negative_control_without_hide_the_stored_owner_stays_shown(self):
        found = github_probed('GitHubInbox.hide({owners: picked("owner:"), repos: picked("repo:")});', "")
        self.assertEqual(found["owner"]["hidden"], {"owners": [], "repos": []})


SECTION_NAMES = {
    "page-tabflyout.js": ("shownSubView",),
    "page-stream.js": ("streamScreen", "streamFilterActive", "streamFilterReset", "streamFilterSig"),
    "page-funnel.js": ("QUEUE_WIDGET", "queueFilterItems", "filterSection"),
    "page-firewall.js": ("controlsShow", "controlsPick", "controlsPage"),
}
SECTION_LINES = {
    "page-funnel.js": re.compile(r'^  Funnel\.(?:section\(QUEUE_WIDGET|page\("tasks/queue"|page\("stream").*\);$', re.MULTILINE),
}
SECTIONS_PROBE = DOM + r"""
const window = {history: {replaceState: () => null}, setTimeout: () => 0, clearTimeout: () => null};
const sandbox = {document, body, window, out: {}, setTimeout: () => 0, clearTimeout: () => null, El};
vm.runInNewContext(process.argv[1] + "\n" + process.argv[2], sandbox);
console.log(JSON.stringify(sandbox.out));
"""
SECTIONS_SCENARIO = r"""
const h = (tag, attrs, ...kids) => {
  const node = new El(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key === "on") {
      Object.entries(value).forEach(([name, run]) => node.addEventListener(name, run));
    } else if (value !== null && value !== undefined && value !== false) {
      node.setAttribute(key, value === true ? "" : value);
    }
  }
  node.append(...kids.flat().filter((kid) => kid !== null && kid !== undefined));
  return node;
};
const icon = (name) => h("svg", {class: "bi"}, h("use", {href: `#${name}`}));
const caret = () => h("span", {class: "caret"});
const named = (label, hint) => ({"aria-label": label, title: hint || label});
const customRange = () => h("span", {class: "custom"});
const PageBar = {tools: (id, node) => node};
const rowBox = (name) => ({name, root: h("div", {"data-rows": name})});
const rowSwitch = () => ({node: h("div", {class: "row-switch"}), fill: () => null});
const STREAM_CUSTOM = "custom";
const streamEmpty = () => h("p", {});
const keyAttrs = (id, attrs) => attrs;
const boxHead = (title, cls, ...kids) => h("div", {class: cls}, h("h2", {}, title), ...kids);
const countBy = (rows, of) => rows.reduce((found, row) => found.set(of(row), (found.get(of(row)) || 0) + 1), new Map());
const ui = {screen: "tasks", views: {tasks: "queue", rules: null}};
const AUDIT_VIEW = ["audit"];
const PARTS = [["user", "User"], ["assistant", "Assistant"]];
const STREAM_START = "all";
const filter = {view: "all", saved: "", kinds: new Set(["radio"]), waiting: false, parts: new Set(["user", "assistant"]), agent: "", session: "", sub: "", q: ""};
let refilled = 0;
const refilter = () => {
  refilled += 1;
};
const state = {queue_jobs: [{class: "gate", agent: "Main"}, {class: "gate", agent: "Stage"}, {class: "lint", agent: "Main"}]};
const firewall = {tab: Nav.leaves("rules")[0]};
const controlsDom = {leaves: {}, body: null};
const controlsLeaf = (leaf) => h("section", {"data-leaf": leaf});
const drawFirewall = () => null;
const stream = {dom: null};
const dock = new El("footer");
const main = new El("main");
body.append(dock, main);
const shell = Funnel.shell({section: filterSection, widgets: () => [], general: () => [{id: "agent", label: "Agents", glyph: "bi-people", count: 0, draw: () => [new El("p")]}],
  sig: () => "", active: () => 0, reset: () => null}, "Filter");
dock.append(shell);
const box = shell.kids[1];
const textOf = (node) => node.textContent;
const look = () => {
  Funnel.open();
  const pane = box.kids[2];
  return {
    section: filterSection(), tip: shell.kids[0].getAttribute("title"),
    groups: box.all().filter((node) => node.getAttribute("data-group") !== null).map((group) => [textOf(group.kids[0]), group.all().filter((node) => node.getAttribute("role") === "tab").map((tab) => tab.getAttribute("data-cat"))]),
    items: pane.all().filter((node) => node.getAttribute("data-funnel-item") !== null).map((node) => [node.getAttribute("data-funnel-widget"), node.getAttribute("data-funnel-item")]),
    headings: pane.all().filter((node) => node.tag === "h3").map(textOf),
  };
};
const funnels = (root) => root.all().filter((node) => node.tag === "use" && node.getAttribute("href") === "#bi-funnel").length;
out.queue = {...look(), shown: ui.views.tasks};
ui.screen = "rules";
main.replaceChildren(controlsPage({}, new El("div")));
out.picked = controlsPick("rules/skips");
out.skips = look();
ui.screen = "stream";
main.replaceChildren(streamScreen());
out.stream = {...look(), inMain: funnels(main), inPage: funnels(body), menus: body.all().filter((node) => node.tag === "details").length, kinds: box.kids[2].contains(stream.dom.kinds),
  focus: [box.contains(stream.dom.focus), main.contains(stream.dom.focus)]};
const badge = () => textOf(shell.kids[0].kids[1]);
const clear = () => box.all().find((node) => (node.getAttribute("class") || "").split(" ").includes("funnel-reset"));
out.stream.badge = badge();
filter.view = "";
filter.parts.delete("user");
filter.agent = "Main";
Funnel.paint();
out.streamSet = {badge: badge(), clear: !clear().disabled};
clear().click();
Funnel.paint();
out.streamCleared = {badge: badge(), view: filter.view, parts: filter.parts.size, agent: filter.agent, refilled};
"""


def sections_probed(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: template name to (old, new), one replacement each, for the negative controls.

    Returns:
        What SECTIONS_SCENARIO found: the one filter's page group on Tasks › Queue, after a pick of Controls › Rules ›
        GitHub skip rules, and on Stream.
    """
    parts = [(TEMPLATES / name).read_text(encoding="utf-8") for name in (*MODULES, "nav.js")]
    for name, names in SECTION_NAMES.items():
        source = (TEMPLATES / name).read_text(encoding="utf-8")
        old, new = (changes or {}).get(name, ("", ""))
        if old:
            if old not in source:
                raise AssertionError(f"{name} lost {old!r}")
            source = source.replace(old, new, 1)
        parts.extend(piece(source, one) for one in names)
        if name in SECTION_LINES:
            lines = SECTION_LINES[name].findall(source)
            if not lines:
                raise AssertionError(f"{name} lost its filter registration")
            parts.extend(lines)
    done = subprocess.run(["node", "-e", SECTIONS_PROBE, "\n".join(parts), SECTIONS_SCENARIO], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


QUEUE_ITEMS = [["rules/queue", "class:gate"], ["rules/queue", "class:lint"], ["rules/queue", "agent:Main"], ["rules/queue", "agent:Stage"]]
STREAM_HEADINGS = ["Kinds", "Transcript parts", "Saved views", "Custom time range"]


class TestFilterSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = sections_probed()

    def test_tasks_queue_names_the_shown_leaf_and_lists_its_kinds_and_agents(self):
        found = self.data["queue"]
        self.assertEqual(found["shown"], "queue")
        self.assertEqual(found["section"], {"id": "tasks/queue", "name": "Queue"})
        self.assertEqual(found["groups"], [["Everywhere", ["agent"]], ["This page: Queue", ["view"]]])
        self.assertEqual(found["items"], QUEUE_ITEMS)

    def test_a_leaf_picked_in_place_names_the_deeper_leaf_and_without_entries_draws_no_page_group(self):
        self.assertTrue(self.data["picked"])
        self.assertEqual(self.data["skips"]["section"], {"id": "rules/rules/skips", "name": "GitHub skip rules"})
        self.assertEqual((self.data["skips"]["groups"], self.data["skips"]["tip"]), ([["Everywhere", ["agent"]]], "Filter: everywhere and on this page: GitHub skip rules"))

    def test_negative_control_reading_the_consumed_route_view_names_controls_instead_of_the_picked_leaf(self):
        found = sections_probed({"page-funnel.js": ("const view = shownSubView(ui.screen);", "const view = ui.views[ui.screen] || \"\";")})["skips"]
        self.assertEqual(found["section"], {"id": "rules", "name": "Controls"})
        self.assertEqual(found["tip"], "Filter: everywhere and on this page: Controls")

    def test_stream_holds_one_funnel_in_the_bottom_bar_with_its_options_under_this_page_stream(self):
        found = self.data["stream"]
        self.assertEqual((found["inMain"], found["inPage"], found["menus"]), (0, 1, 1))
        self.assertEqual(found["section"], {"id": "stream", "name": "Stream"})
        self.assertEqual(found["groups"], [["Everywhere", ["agent"]], ["This page: Stream", ["view"]]])
        self.assertEqual(found["headings"], STREAM_HEADINGS)
        self.assertTrue(found["kinds"])

    def test_negative_control_a_stream_menu_of_its_own_makes_a_second_funnel(self):
        found = sections_probed({"page-stream.js": ('boxHead("Stream", "filters stream-head", search, count, views.node)', 'boxHead("Stream", "filters stream-head", search, h("details", {class: "menu"}, h("summary", {}, icon("bi-funnel"))), count, views.node)')})["stream"]
        self.assertEqual((found["inMain"], found["inPage"], found["menus"]), (1, 2, 2))

    def test_negative_control_without_the_page_entry_stream_options_leave_the_filter(self):
        found = sections_probed({"page-funnel.js": ("extra: () => (stream.dom ? stream.dom.options : null)", "extra: () => null")})["stream"]
        self.assertEqual(found["groups"], [["Everywhere", ["agent"]]])
        self.assertEqual((found["headings"], found["kinds"]), ([], False))

    def test_the_stream_focus_chip_sits_in_the_filter_menu_and_not_on_the_page(self):
        self.assertEqual(self.data["stream"]["focus"], [True, False])

    def test_negative_control_the_focus_chip_on_the_page_leaves_the_menu(self):
        found = sections_probed({"page-stream.js": ('boxHead("Stream", "filters stream-head", search, count, views.node)), list)', 'boxHead("Stream", "filters stream-head", search, count, views.node)), focus, list)')})["stream"]
        self.assertTrue(found["focus"][1])

    def test_set_stream_filters_count_in_the_badge_and_clear_sets_them_back(self):
        self.assertEqual(self.data["stream"]["badge"], "")
        self.assertEqual(self.data["streamSet"], {"badge": "3", "clear": True})
        self.assertEqual(self.data["streamCleared"], {"badge": "", "view": "all", "parts": 2, "agent": "", "refilled": 1})

    def test_negative_control_without_active_and_reset_the_badge_misses_them_and_clear_keeps_them(self):
        found = sections_probed({"page-funnel.js": ("active: streamFilterActive, reset: streamFilterReset, ", "")})
        self.assertEqual(found["streamSet"]["badge"], "")
        self.assertEqual((found["streamCleared"]["view"], found["streamCleared"]["agent"]), ("", "Main"))


class TestFunnelDocument(unittest.TestCase):
    def test_funnel_widgets_hold_sections_of_item_ids_and_refuse_anything_else(self):
        good = copy.deepcopy(VIEW)
        good["funnel"]["widgets"] = {"tasks/match": {"show": ["ask"]}, "resources-accounts": {"columns": ["email", "note"]}}
        self.assertEqual(valid_view(copy.deepcopy(good))["funnel"], good["funnel"])
        for broken in ({"tasks/match": {"filters": ["ask"]}}, {"tasks/match": {"show": "ask"}}, {"tasks/match": {"show": ["a b"]}}, {"tasks match": {}},
                       {"tasks/match": {"show": ["ask", "ask"]}}, {f"w{index}": {} for index in range(FUNNEL_WIDGETS + 1)}, ["tasks/match"]):
            doc = copy.deepcopy(VIEW)
            doc["funnel"]["widgets"] = broken
            with self.subTest(broken=str(broken)[:60]), self.assertRaises(ToolError):
                valid_view(doc)

    def test_a_tile_widget_leaves_with_its_pin_and_a_page_widget_stays(self):
        doc = copy.deepcopy(VIEW)
        doc["home"]["pins"] = [{"kind": "panel", "id": "resources-accounts", "w": 6, "h": 3}]
        doc["funnel"]["widgets"] = {"panel:resources-accounts": {"columns": ["email"]}, "panel:tasks/match": {"show": ["ask"]}, "tasks/match": {"show": ["ask"]}}
        self.assertEqual(valid_view(doc)["funnel"]["widgets"], {"panel:resources-accounts": {"columns": ["email"]}, "tasks/match": {"show": ["ask"]}})


class TestFunnelStore(HubCase):
    def patch(self, values: dict) -> tuple[int, bytes]:
        _, _, raw = self.get("/api/view")
        stored = json.loads(raw)
        body = json.dumps({"set": values, "expect": {path: value_at(stored, path) for path in values}}).encode()
        status, _, answer = self.call("PATCH", "/api/view", body, {**self.guard(self.host), "Content-Type": "application/json"})
        return status, answer

    def reopen(self) -> None:
        self.httpd.hub = server.open_hub(
            council=self.council, pages=self.pages, public_port=self.port, state=self.state, host_state=HOST_STATE, transcripts=self.projects, scripts=self.scripts,
            templates=HUB / "templates",
            places=server.Places(tree_file=self.tree_file, timers=self.timers, vendor=HUB / "vendor", cleanup=self.cleanup, offices=self.offices, kept=self.kept),
            model=server.Model(url="", model="", key=""), engines=self.engines, approvers=self.approvers, redirects=self.redirects(), live_ttl=self.live_ttl(),
        )

    def test_the_hub_keeps_per_widget_funnel_state_across_a_restart_and_the_page_carries_it(self):
        widgets = {"tasks/match": {"show": ["ask", "hidden-cards"]}, "resources-accounts": {"columns": ["email"]}}
        self.assertEqual(self.patch({"funnel.widgets": widgets})[0], 200)
        self.reopen()
        _, _, raw = self.get("/api/view")
        self.assertEqual(json.loads(raw)["funnel"]["widgets"], widgets)
        embedded = re.search(r'<script nonce="[^"]+" id="view" type="application/json">(.*?)</script>', self.index())
        self.assertEqual(json.loads(embedded.group(1))["funnel"]["widgets"], widgets)

    def test_a_malformed_funnel_answers_400_and_stores_nothing(self):
        self.assertEqual(self.patch({"funnel.widgets": {"tasks/match": {"filters": ["ask"]}}})[0], 400)
        _, _, raw = self.get("/api/view")
        self.assertEqual(json.loads(raw)["funnel"], {"widgets": {}})


if __name__ == "__main__":
    unittest.main()
