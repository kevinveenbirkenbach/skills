"""Exercise requirement 156 and decision 14: the one two-pane filter, one shared filter, the page's own sections under "This page"."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB, template_files
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.viewstore import FILTER_QUERY, VIEW, ViewStore, valid_view

TEMPLATES = HUB / "templates"
MODULES = ("view-store.js", "funnel.js", "taskquery.js", "waits.js", "cardtint.js", "agentorder.js", "expiry.js", "page-expiry.js", "page-tasks-filter.js")
PROBE = r"""
const vm = require("vm");
const input = JSON.parse(process.argv[1]);
class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, kids: [], parent: null, listeners: {}, hidden: false, open: false, disabled: false, checked: false, value: "", indeterminate: false});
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
    for (const node of nodes.flat()) {
      if (node === null || node === undefined) {
        continue;
      }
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
  querySelector(selector) {
    return selector === "summary" ? this.all().find((node) => node.tag === "summary") || null : this.querySelectorAll(selector)[0] || null;
  }
  focus() {
    document.activeElement = this;
  }
  setSelectionRange() {}
  click() {
    (this.listeners.click || []).forEach((run) => run({stopPropagation: () => null, target: this}));
  }
  fire(name) {
    (this.listeners[name] || []).forEach((run) => run({target: this}));
  }
}
const PROPS = new Set(["checked", "hidden", "value", "disabled"]);
function h(tag, attrs, ...children) {
  const node = new El(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key === "on") {
      Object.entries(value).forEach(([name, run]) => node.addEventListener(name, run));
    } else if (PROPS.has(key)) {
      node[key] = value;
    } else if (value !== null && value !== undefined && value !== false) {
      node.setAttribute(key, value === true ? "" : value);
    }
  }
  node.append(...children);
  return node;
}
const body = new El("body");
const document = {activeElement: null, createElement: (tag) => new El(tag), createElementNS: (ns, tag) => new El(tag), getElementById: () => ({textContent: JSON.stringify(input.view)})};
const log = {tasks: 0, match: 0, hashes: []};
const sandbox = {
  document, body, El, h, out: {}, log, setTimeout: () => 0, clearTimeout: () => null, URLSearchParams,
  window: {location: {hash: input.hash}, history: {replaceState: (a, b, hash) => log.hashes.push(hash)}},
  STATUS_GROUP_NAMES: {tasks: "Tasks", queue: "Queue jobs"}, TASK_KINDS: {queue: ["Queue"]}, HUMAN: "Operator",
  Plan: {stale: () => false}, Kanban: {marks: () => []}, markSources: () => [], taskWorking: () => false,
  state: {tasks: input.tasks, inbox: [{kind: "review", agent: "lim-quality-green"}], now: 100}, settings: {bookmarks: [{name: "Mine", q: "agent:me"}]}, ui: {screen: "match"},
  taskView: {q: "", filter: "all", dom: null}, githubView: {data: null, at: 0}, opView: {at: 0},
  GitHubInbox: {SOURCES: [["agents", "Agents"], ["prs", "GitHub PRs"]], rowsOf: () => []},
  sourceEntries: () => [], opFilterCats: () => [], statusBoxes: () => [h("label", {class: "check task-filter"}, "Open")], waitingCount: () => 0, waitsPlan: () => ({items: [], ids: [], parent: {}}),
  people: () => ({}), nameOf: String, agentKey: String, agentRank: () => -1, agentNames: () => ["Store", "Main 2.0"], agentFace: (name) => h("img", {alt: name}),
  AgentLife: {fold: () => new Map()}, agentLife: () => ({hidden: new Map(), parents: new Map(), keys: new Map()}), agentShown: () => true, lifeRow: () => h("div", {class: "agent-life"}), lifeView: {choice: {}, all: false, loud: false}, lifeSig: () => "[]",
  lifeChoice: () => ({follow: true, span: null, subagents: input.subagents === true}),
  life: {active: 0}, lifeActive: () => sandbox.life.active, stored: () => null, keep: () => true,
  named: (label, hint) => ({title: hint || label, "aria-label": label}), revealed: String, counter: (value) => h("span", {class: "count"}, String(value)),
  iconBtn: (name, label) => h("button", {"aria-label": label}), keyAttrs: (id, attrs) => ({...attrs, "data-shortcut": id}), icon: (name) => h("svg", {"data-icon": name}), fadeSwap: () => null,
  tintSwatch: (hue) => h("span", {class: "tint-swatch", "data-hue": String(hue)}),
  drawTasks: () => { log.tasks += 1; }, drawMatch: () => { log.match += 1; }, drawHome: () => null, drawQueue: () => null, toast: () => null, saveSettings: async () => true,
};
vm.runInNewContext(`${input.code}
  const tabsOf = (button) => button.all().filter((node) => node.getAttribute("role") === "tab");
  const paneOf = (button) => button.all().find((node) => node.getAttribute("role") === "tabpanel");
  const pick = (button, id) => tabsOf(button).find((tab) => tab.getAttribute("data-cat") === id).click();
  const ticked = (button) => paneOf(button).all().filter((node) => node.getAttribute("data-pick") !== null && node.checked).map((node) => node.getAttribute("data-pick"));
  const look = (button) => ({cats: tabsOf(button).map((tab) => [tab.getAttribute("data-cat"), tab.getAttribute("aria-selected")]), pane: paneOf(button).getAttribute("data-cat"), ticked: ticked(button),
    find: paneOf(button).all().some((node) => node.getAttribute("data-find-field") !== null), count: button.kids[0].kids[1].textContent});
  sharedFilterBoot();
  out.booted = taskView.q;
  Funnel.section("tasks/match", {kind: "show", name: "Match", items: () => [{id: "commit", label: "Commit", group: "Kind"}, {id: "stale", label: "Stale", group: "State"}]});
  Funnel.section("tasks/board", {kind: "show", name: "Board", items: () => [{id: "members", label: "Show members", switch: true, fallback: false}]});
  const cur = {id: "match", name: "Match"};
  const shell = Funnel.shell(filterSpec(() => ({...cur}), () => []), "Filter");
  const dock = new El("footer");
  const main = new El("main");
  body.append(dock, main);
  dock.append(shell);
  const views = {};
  for (const widget of ["tasks/match", "tasks/board", "tasks/gantt"]) {
    const extra = widget === "tasks/gantt" ? h("div", {class: "task-menu-tools", "data-extra": "range"}, "Range") : null;
    views[widget] = filterButton(widget, false, () => extra);
  }
  const show = (widget, id) => {
    cur.id = id;
    main.replaceChildren(views[widget]);
    Funnel.paint();
  };
  show("tasks/match", "match");
  out.anchors = Object.values(views).map((anchor) => [anchor.tag, anchor.getAttribute("hidden")]);
  shell.open = true;
  Funnel.paint();
  out.first = look(shell);
  pick(shell, "agent");
  out.agent = look(shell);
  out.agentPicks = paneOf(shell).all().map((node) => node.getAttribute("data-pick")).filter((pick) => pick && pick.startsWith("agent:"));
  out.sameBox = [shell.kids[1].kids.length, shell.kids[1].kids[1].getAttribute("role")];
  const idle = shell.kids[1].kids[3];
  out.idle = [idle.getAttribute("data-cat"), idle.getAttribute("data-idle")];
  shell.open = false;
  show("tasks/gantt", "tasks/gantt");
  out.shut = [shell.open, shell.all().some((node) => node.getAttribute("data-extra") === "range")];
  shell.open = true;
  show("tasks/match", "match");
  pick(shell, "agent");
  const store = paneOf(shell).all().find((node) => node.getAttribute("data-pick") === "agent:Store");
  store.checked = true;
  store.fire("change");
  out.stored = ViewStore.get("filter.query");
  out.redrawn = [log.tasks, log.match];
  ui.screen = "tasks";
  for (const widget of ["tasks/board", "tasks/gantt"]) {
    show(widget, widget);
    pick(shell, "agent");
    out[widget] = look(shell);
  }
  show("tasks/match", "match");
  pick(shell, "view");
  out.matchView = {pane: paneOf(shell).getAttribute("data-cat"), items: paneOf(shell).all().filter((node) => node.getAttribute("data-funnel-item") !== null).map((node) => node.getAttribute("data-funnel-item"))};
  paneOf(shell).all().find((node) => node.getAttribute("data-funnel-item") === "stale").click();
  show("tasks/board", "tasks/board");
  pick(shell, "view");
  out.boardView = paneOf(shell).all().filter((node) => node.getAttribute("data-funnel-item") !== null).map((node) => [node.getAttribute("data-funnel-item"), node.getAttribute("aria-pressed")]);
  out.perView = ViewStore.get("funnel.widgets");
  show("tasks/gantt", "tasks/gantt");
  pick(shell, "view");
  out.ganttView = paneOf(shell).all().some((node) => node.getAttribute("data-extra") === "range");
  ViewStore.set("filter.query", "repo:r1");
  out.remote = [taskView.q, log.hashes.slice(-1)[0]];
  setTaskQuery("");
  out.cleared = ViewStore.get("filter.query");
  out.badge = [look(shell).count];
  life.active = 1;
  Funnel.paint();
  out.badge.push(look(shell).count);
  setTaskQuery("agent:Store kind:queue");
  out.badge.push(look(shell).count);
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""
TASKS = [
    {"task": "work/a", "worker": "Store", "kind": "task", "repo": "r1", "status": "running", "roles": {}},
    {"task": "work/b", "worker": "Main 2.0", "kind": "queue", "repo": "r2", "status": "running", "roles": {}},
]
WITH_SUBAGENT = [*TASKS, {"task": "work/c", "worker": "subagent-explore", "kind": "task", "repo": "r1", "status": "running", "roles": {"Store": "A"}}]


def probed(view_query: str = "", hash_text: str = "#match", changes: list[tuple[str, str, str]] | None = None, tasks: list[dict] | None = None, subagents: bool = False) -> dict:
    """Args:
        view_query: the filter.query the page's view document starts with.
        hash_text: the location hash at boot.
        changes: (template, old, new) replacements for the negative controls.
        tasks: the register rows the page holds, TASKS for None.
        subagents: whether the Subagents switch of requirement 262 is on.

    Returns:
        What PROBE found driving the filter panels of Match, Kanban and Gantt.
    """
    parts = []
    for name in MODULES:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        for template, old, new in changes or []:
            if template == name:
                if old not in text:
                    raise AssertionError(f"{name} lost {old!r}")
                text = text.replace(old, new, 1)
        parts.append(text)
    view = {**json.loads(json.dumps(VIEW)), "filter": {"query": view_query}}
    payload = {"code": "\n".join(parts), "view": view, "hash": hash_text, "tasks": TASKS if tasks is None else tasks, "subagents": subagents}
    done = subprocess.run(["node", "-e", PROBE, json.dumps(payload)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


GENERAL = ["status", "waits", "from", "agent", "expired", "kind", "repo", "bookmarks", "view"]


class TestFilterPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_panel_lists_the_general_categories_then_this_view_and_opens_on_status(self):
        self.assertEqual([cat for cat, _ in self.data["first"]["cats"]], GENERAL)
        self.assertEqual(self.data["first"]["pane"], "status")
        self.assertEqual(self.data["first"]["cats"][0], ["status", "true"])

    def test_a_category_switch_changes_only_the_right_pane(self):
        agent = self.data["agent"]
        self.assertEqual([cat for cat, _ in agent["cats"]], GENERAL)
        self.assertEqual([cat for cat, on in agent["cats"] if on == "true"], ["agent"])
        self.assertEqual(agent["pane"], "agent")
        self.assertEqual(self.data["sameBox"], [4, "tablist"])
        self.assertEqual(self.data["idle"], ["view", ""])

    def test_a_shut_panel_keeps_the_view_controls_in_the_page_for_their_shortcuts(self):
        self.assertEqual(self.data["shut"], [False, True])

    def test_the_agents_list_names_the_owner_of_a_waiting_card_the_register_does_not_know(self):
        self.assertIn("agent:lim-quality-green", self.data["agentPicks"])

    def test_negative_control_live_names_alone_drop_the_owner_of_a_waiting_card(self):
        data = probed(changes=[("page-tasks-filter.js", "[...agentNames(), ...waiting]", "agentNames()")])
        self.assertNotIn("agent:lim-quality-green", data["agentPicks"])

    def test_with_the_subagents_switch_on_a_subagent_worker_is_its_own_entry(self):
        self.assertIn("agent:subagent-explore", probed(tasks=WITH_SUBAGENT, subagents=True)["agentPicks"])

    def test_negative_control_with_the_subagents_switch_off_the_subagent_folds_into_its_parent(self):
        picks = probed(tasks=WITH_SUBAGENT)["agentPicks"]
        self.assertNotIn("agent:subagent-explore", picks)
        self.assertIn("agent:Store", picks)

    def test_agents_and_repository_carry_a_search_field(self):
        self.assertTrue(self.data["agent"]["find"])
        self.assertFalse(self.data["first"]["find"])

    def test_agent_store_set_in_match_is_the_one_stored_filter_and_redraws_the_views(self):
        self.assertEqual(self.data["stored"], "agent:Store")
        self.assertGreater(self.data["redrawn"][0], 0)
        self.assertGreater(self.data["redrawn"][1], 0)

    def test_agent_store_set_in_match_stays_ticked_in_kanban_and_gantt(self):
        for widget in ("tasks/board", "tasks/gantt"):
            with self.subTest(widget=widget):
                self.assertEqual(self.data[widget]["ticked"], ["agent:Store"])
                self.assertEqual(self.data[widget]["count"], "1")

    def test_this_view_holds_the_sections_of_its_own_view_and_keeps_them_per_view(self):
        self.assertEqual(self.data["matchView"], {"pane": "view", "items": ["commit", "stale"]})
        self.assertEqual(self.data["boardView"], [["members", "false"]])
        self.assertEqual(self.data["perView"], {"tasks/match": {"show": ["stale"]}})
        self.assertTrue(self.data["ganttView"])

    def test_a_change_from_another_view_or_browser_is_adopted_and_mirrored_into_the_hash(self):
        self.assertEqual(self.data["remote"][0], "repo:r1")
        self.assertIn("q=repo:r1", self.data["remote"][1])
        self.assertEqual(self.data["cleared"], "")

    def test_boot_takes_the_stored_filter_and_a_hash_query_wins(self):
        self.assertEqual(probed("agent:Store")["booted"], "agent:Store")
        self.assertEqual(probed("agent:Store", "#tasks/list?q=kind:queue")["booted"], "kind:queue")

    def test_negative_control_a_per_view_general_filter_loses_agent_store_in_kanban(self):
        per_view = [
            ("page-tasks-filter.js", "    taskView.q = text;\n", "    taskView.q = text;\n    taskView.views = {...(taskView.views || {}), [ui.screen]: text};\n"),
            ("page-tasks-filter.js", "    const ticked = TaskQuery.valuesOf(taskView.q, key);", "    const ticked = TaskQuery.valuesOf((taskView.views || {})[ui.screen] || \"\", key);"),
        ]
        data = probed(changes=per_view)
        self.assertNotEqual(data["tasks/board"]["ticked"], ["agent:Store"])

    def test_negative_control_a_panel_drawn_only_while_open_drops_the_view_controls_when_shut(self):
        data = probed(changes=[("funnel.js", "    if (entry.root.open || partsHere().some((part) => part.extra && part.extra())) {", "    if (entry.root.open) {")])
        self.assertEqual(data["shut"], [False, False])

    def test_each_view_gets_a_hidden_anchor_instead_of_a_filter_of_its_own(self):
        self.assertEqual(self.data["anchors"], [["span", ""]] * 3)

    def test_the_badge_counts_each_shared_token_and_the_silence_cut(self):
        self.assertEqual(self.data["badge"], ["", "1", "3"])

    def test_negative_control_a_badge_without_the_silence_cut_misses_it(self):
        data = probed(changes=[("page-tasks-filter.js", "active: () => sharedActive() + lifeActive() + expiryActive(),", "active: () => sharedActive() + expiryActive(),")])
        self.assertEqual(data["badge"], ["", "", "2"])

    def test_negative_control_without_the_store_write_a_reload_loses_the_filter(self):
        data = probed(changes=[("page-tasks-filter.js", "      ViewStore.set(SHARED_FILTER, taskView.q);", "      void SHARED_FILTER;")])
        self.assertNotEqual(data["stored"], "agent:Store")


FLYOUT = ("task-sub-caret", "subHover", "details.task-sub", '"menu task-sub"', "filter-sub-open")


def flyouts(texts: dict[str, str]) -> list[str]:
    """Args:
        texts: template name to text.

    Returns:
        name: marker for every marker of the old flyout submenus still in a template.
    """
    return sorted(f"{name}: {marker}" for name, text in texts.items() for marker in FLYOUT if marker in text)


class TestNoFlyout(unittest.TestCase):
    def test_no_flyout_submenu_of_the_old_filter_menu_remains_in_the_templates(self):
        texts = {name: path.read_text(encoding="utf-8") for name, path in template_files(TEMPLATES, ".js", ".css", ".j2")}
        self.assertEqual(flyouts(texts), [])

    def test_negative_control_an_old_submenu_is_found(self):
        self.assertEqual(flyouts({"page-x.js": 'h("details", {class: "menu task-sub"})'}), ['page-x.js: "menu task-sub"'])


class TestSharedFilterStore(unittest.TestCase):
    def test_the_view_store_keeps_the_shared_filter_across_a_reload(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "view.json"
            ViewStore(file).patch(json.dumps({"set": {"filter.query": "agent:Store"}, "expect": {"filter.query": ""}}).encode())
            self.assertEqual(ViewStore(file).get()["filter"], {"query": "agent:Store"})

    def test_an_older_document_without_filter_starts_with_an_empty_query(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root) / "view.json"
            old = {key: value for key, value in VIEW.items() if key != "filter"}
            file.write_text(json.dumps(old), encoding="utf-8")
            self.assertEqual(ViewStore(file).get()["filter"], {"query": ""})

    def test_a_query_with_a_control_character_or_over_the_limit_is_refused(self):
        for query in ("agent:a\nb", "x" * (FILTER_QUERY + 1), 7):
            with self.subTest(query=str(query)[:12]), self.assertRaises(ToolError):
                valid_view({**VIEW, "filter": {"query": query}})


if __name__ == "__main__":
    unittest.main()
