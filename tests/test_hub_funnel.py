"""Exercise requirement 142: one funnel menu per widget with Show, Legend and Columns, kept in the view store."""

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
PROBE = r"""
const vm = require("vm");
class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, kids: [], parent: null, listeners: {}, hidden: false, open: false, disabled: false, colSpan: 1});
  }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
  }
  getAttribute(key) {
    return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null;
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
const sandbox = {document, body, out: {}, setTimeout: () => 0, clearTimeout: () => null, El};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const changes = [];
  const kinds = (widget) => Funnel.KINDS.map(([kind]) => kind).filter((kind) => Funnel.items(widget, kind).length);
  const textOf = (node) => node.textContent;
  const find = (root, test) => root.all().find(test);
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

  const head = new El("div");
  body.append(head);
  const button = Funnel.button(() => ["tasks/match"], "Filter Match", "tasks/match");
  head.append(button);
  const top = Funnel.button(() => ["tasks/match", "resources-hardware", "resources-accounts", "stream"], "Filter this page", "page");
  head.append(top);
  const empty = Funnel.button(() => ["stream"], "Filter Stream", "stream");
  head.append(empty);
  Funnel.paint();
  const [summary, box] = button.kids;
  out.button = {tag: button.tag, cls: button.getAttribute("class"), key: button.getAttribute("data-funnel"), count: textOf(summary.kids[1]), countHidden: summary.kids[1].hidden, title: summary.getAttribute("title"), hidden: button.hidden};
  out.empty = {hidden: empty.hidden, count: Funnel.count(["stream"])};
  out.opened = Funnel.open("tasks/match");
  const titles = (root) => root.all().filter((node) => node.tag === "h4").map(textOf);
  const items = (root) => root.all().filter((node) => node.getAttribute("data-funnel-item") !== null).map((node) => [node.getAttribute("data-section"), node.getAttribute("data-funnel-item"), node.getAttribute("aria-pressed")]);
  out.menu = {titles: titles(box), items: items(box), groups: box.all().filter((node) => node.getAttribute("class") === "funnel-group-title").map(textOf)};
  const all = find(box, (node) => (node.getAttribute("class") || "").includes("funnel-all"));
  out.menu.showAll = {disabled: all.disabled, text: textOf(all)};
  find(box, (node) => node.getAttribute("data-funnel-item") === "commit").click();
  out.clicked = {stored: ViewStore.get("funnel.widgets")["tasks/match"], count: textOf(summary.kids[1]), items: items(box)};
  find(box, (node) => node.getAttribute("data-funnel-item") === "commit").click();

  top.open = true;
  Funnel.paint();
  out.top = {count: textOf(top.kids[0].kids[1]), widgets: top.kids[1].all().filter((node) => node.getAttribute("class") === "funnel-widget").map(textOf), titles: titles(top.kids[1])};
  find(top.kids[1], (node) => node.getAttribute("data-funnel-item") === "cpu").click();
  out.legend = {changes: [...changes], count: Funnel.count(["resources-hardware"])};
  find(top.kids[1], (node) => node.getAttribute("data-funnel-item") === "legend").click();
  out.legend.afterSwitch = {changes: [...changes], count: Funnel.count(["resources-hardware"])};
  changes.length = 0;
  out.pageCount = textOf(top.kids[0].kids[1]);
  find(top.kids[1], (node) => (node.getAttribute("class") || "").includes("funnel-all")).click();
  out.showAll = {stored: ViewStore.get("funnel.widgets"), changes: [...changes], legend: {...legend}, count: Funnel.count(["tasks/match", "resources-hardware", "resources-accounts"]), label: textOf(top.kids[0].kids[1])};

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
  const amber = Funnel.button(() => ["warned"], "Filter Warned", "warned");
  head.append(amber);
  const look = () => [amber.getAttribute("data-warn"), textOf(amber.kids[0].kids[1]), amber.getAttribute("data-active"), amber.kids[0].getAttribute("title")];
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

    def test_the_button_shows_the_count_and_hides_without_sections(self):
        self.assertEqual(self.data["button"], {"tag": "details", "cls": "menu funnel", "key": "tasks/match", "count": "1", "countHidden": False,
                                               "title": "Filter Match: 1 filter active; Show, Legend and Columns", "hidden": False})
        self.assertEqual(self.data["empty"], {"hidden": True, "count": 0})

    def test_the_menu_lists_the_show_section_grouped_with_counts_and_show_all(self):
        self.assertTrue(self.data["opened"])
        menu = self.data["menu"]
        self.assertEqual(menu["titles"], ["Show"])
        self.assertEqual(menu["groups"], ["Kind", "Cards"])
        self.assertEqual(menu["items"], [["show", "commit", "true"], ["show", "ask", "false"], ["show", "hidden-cards", "true"]])
        self.assertEqual(menu["showAll"], {"disabled": False, "text": "Show all"})

    def test_a_click_stores_the_item_and_repaints_the_count_and_the_open_menu(self):
        self.assertEqual(self.data["clicked"]["stored"], {"show": ["ask", "hidden-cards", "commit"]})
        self.assertEqual(self.data["clicked"]["count"], "2")
        self.assertIn(["show", "commit", "false"], self.data["clicked"]["items"])

    def test_the_top_bar_funnel_lists_every_widget_of_the_page_with_its_name(self):
        self.assertEqual(self.data["top"]["widgets"], ["tasks/match", "Hardware", "Accounts"])
        self.assertEqual(self.data["top"]["titles"], ["Show", "Legend", "Columns"])
        self.assertEqual(self.data["top"]["count"], "2")

    def test_a_legend_series_toggles_through_its_owner_and_counts_while_off(self):
        self.assertEqual(self.data["legend"]["changes"], [["cpu", False]])
        self.assertEqual(self.data["legend"]["count"], 1)
        self.assertEqual(self.data["legend"]["afterSwitch"], {"changes": [["cpu", False], ["legend", False]], "count": 1})
        self.assertEqual(self.data["pageCount"], "3")

    def test_show_all_resets_every_filter_and_keeps_the_switches(self):
        found = self.data["showAll"]
        self.assertEqual(found["stored"], {"tasks/match": {"show": ["hidden-cards"]}})
        self.assertEqual(found["changes"], [["cpu", True]])
        self.assertEqual(found["legend"], {"cpu": True, "ram": True, "shown": False})
        self.assertEqual((found["count"], found["label"]), (0, ""))

    def test_hidden_columns_hide_their_cells_and_narrow_a_spanning_cell(self):
        self.assertEqual(self.data["columns"], [[[False, 1], [True, 1], [False, 1], [True, 1]], [[False, 2], [True, 1]], [[False, 1], [True, 1], [False, 1], [True, 1]]])
        self.assertEqual(self.data["columnsBack"], [[[False, 1]] * 4, [[False, 3], [False, 1]], [[False, 1]] * 4])

    def test_hidden_waiting_cards_turn_the_button_amber_with_their_count(self):
        self.assertEqual(self.data["amber"], [
            ["2", "2", "1", "Filter Warned: 2 waiting cards hidden by your filter; 1 filter active; Show, Legend and Columns"],
            ["0", "1", "1", "Filter Warned: 1 filter active; Show, Legend and Columns"],
        ])

    def test_negative_control_without_the_warning_the_button_shows_only_the_filter_count(self):
        found = probed({"funnel.js": ("const shown = waits || total;", "const shown = total;")})
        self.assertEqual(found["amber"][0][1], "1")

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
  out.repo = {hidden: GitHubInbox.hiddenNow(), item: row(Funnel.items("panel:tasks/match", "show").find((item) => item.id === "repo:guild/shared"))};
  ViewStore.start({funnel: {widgets: {github: {show: ["repo:acme/tools"]}}}});
  out.reloaded = GitHubInbox.hiddenNow();
  Funnel.showAll(["tasks/match"]);
  out.showAll = {hidden: GitHubInbox.hiddenNow(), stored: ViewStore.get("funnel.widgets")};
`.replace("vm_registered();", process.argv[2]), sandbox);
console.log(JSON.stringify(sandbox.out));
"""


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
    for name in GITHUB_NAMES:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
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
        self.assertEqual(self.data["everywhere"], [5, 5, 5, 5, 5])

    def test_hiding_an_owner_stores_it_once_hides_it_everywhere_and_redraws_stream_and_tasks(self):
        found = self.data["owner"]
        self.assertEqual(found["hidden"], {"owners": ["acme"], "repos": []})
        self.assertEqual(found["stored"], {"github": {"show": ["owner:acme"]}})
        self.assertEqual(found["counts"], [1, 1, 1, 1, 1])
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
