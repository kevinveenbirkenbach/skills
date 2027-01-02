"""Exercise requirements 145 and 146 on the page: the board rows of every source through the switcher and the funnel ticks, the collector card, the OpenProject menu with its discovery row and mapping table, the op.<field>: submenus and the OpenProject Gantt."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB
from kvb_orchestrator import instances
from openproject_support import TOKEN, Stub, client, keyring, write_config

TEMPLATES = HUB / "templates"
NOW = 1_795_000_000
MODULES = ("kanban-marks.js", "kanban.js", "cloudboard.js", "boardrules.js", "github.js", "taskquery.js", "openproject.js", "boardsources.js", "sourceedit.js", "page-boardcard.js", "circleboards.js", "page-openproject.js", "page-circletask.js")
LANE = {"topic": "other-machine", "state": "working", "goal": "work far away", "url": "https://claude.ai/code/s1", "repository": "o/r", "model": "opus", "beat": NOW, "start": NOW, "questions": [], "subagents": [], "pull": None}
PROBE = r"""
const vm = require("vm");
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const make = (tag, attrs, children) => {
  const node = {tag, attrs: attrs || {}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false), listeners: (attrs && attrs.on) || {}};
  node.append = (...more) => node.children.push(...more);
  node.replaceWith = () => null;
  node.replaceChildren = (...kids) => { node.children = kids; };
  return node;
};
const walk = (node) => (node && typeof node === "object" ? [node, ...node.children.flatMap(walk)] : []);
const textOf = (node) => (node && typeof node === "object" ? (typeof node.textContent === "string" ? node.textContent : node.children.map(textOf).join("")) : String(node));
const log = {saved: [], drawn: 0, fetched: 0, funnel: null, opened: [], popups: [], view: {}};
const flipped = new Set(input.out);
const context = {
  console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, Promise,
  require: (name) => require(require("path").join(input.dir, name)),
  h: (tag, attrs, ...children) => make(tag, attrs, children), s: (tag, attrs, ...children) => make(tag, attrs, children),
  icon: (name) => make("svg", {"data-icon": name}, []), named: (label, hint) => ({title: hint || label, "aria-label": label}), counter: (value) => make("span", {class: "count"}, [String(value)]),
  caret: () => make("i", {}, []), pill: (text, tone) => make("span", {class: "pill", "data-tone": tone}, [text]), revealed: String, copyButton: (text) => make("button", {"data-copy": text}, []), commandChip: (text) => make("code", {class: "cmd-chip"}, [text]),
  when: (ts) => make("time", {"data-ts": ts}, []), stateTint: (node) => node, KANBAN_STATES: [{key: "running"}, {key: "queued"}, {key: "blocked"}, {key: "ended"}], BOARD_TONES: {done: "ended", running: "running", changes: "blocked"},
  columnWord: (id) => id, GANTT: {label: 240, right: 28, top: 34, lane: 30, width: 1180, bar: 16}, ganttAxis: () => null, cut: (text) => text, fixed: (value) => value.toFixed(1),
  absolute: {format: () => "d"}, stampOf: (t) => new Date(t * 1000), nowSeconds: () => input.now, ui: {offline: false},
  state: {beats: {}, now: input.now, tasks: [{task: "work/a", kind: "task", status: "running", ended: false, start: input.now - 60, end: null, prio: null, wsjf: null, after: [], repo: "", branch: "-", worktree_branch: "", workdir: "-", worktree: "", title: "a", open_work: [], roles: {}}]},
  settings: {openproject: {statuses: {"9": "review"}}}, taskView: {q: input.q, sig: "x"}, tree: {data: {repos: [], tasks: []}, busy: false},
  taskQueryContext: () => ({me: "Operator", stale: () => false, running: () => false}), boardGithub: () => input.github, fetchTree: async () => null,
  redrawTasks: () => { log.drawn += 1; }, drawTasks: () => { log.drawn += 1; }, saveSettings: async (next) => { log.saved.push(next.openproject); return true; }, toast: () => null,
  filterCat: (key, label, name, entries) => make("details", {"data-sub": key}, entries.map((entry) => make("label", {"data-pick": `${key}:${entry.value}`, "data-count": entry.count}, []))),
  fetch: async () => { log.fetched += 1; return {ok: true, json: async () => input.view}; },
  Funnel: {PATH: "funnel.widgets", section: (widget, spec) => { log.funnel = [widget, spec]; return () => null; }, items: () => (log.funnel ? log.funnel[1].items().map((item) => ({...item, on: item.switch ? flipped.has(item.id) : !flipped.has(item.id)})) : [])},
  ViewStore: {on: () => null, get: (path) => log.view[path] || "merged", set: (path, value) => { log.view[path] = value; }}, window: {open: (url) => log.opened.push(url)},
  srcSelect: (row) => log.popups.push(row.task), srcDrag: () => () => null, kanban: {dragging: null, known: {operator: new Set(), external: new Set(), agents: new Set()}, helpers: {}, models: {}}, agentKey: String, STORE: {}, stored: (key, fallback) => fallback,
  cloudBoard: {data: {lanes: input.lanes}, at: input.now}, CLOUD_POLL: 60, meta: (pairs) => make("dl", {}, pairs.map((pair) => pair.join(" "))),
};
vm.createContext(context);
vm.runInContext(input.sources.join("\n") + "\nglobalThis.probe = {opView, fetchOpenproject, boardOthers, boardShows, boardSwitch, sourceCard, openprojectMenu, opFilterCats, openprojectGantt, sourceEntries, TaskQuery};", context);
const P = context.probe;
(async () => {
  await P.fetchOpenproject();
  const out = {fetched: log.fetched, registered: P.TaskQuery.registered()};
  const rows = P.boardOthers();
  out.rows = rows.map((row) => [row.task, row.source, row.column, Boolean(row.collector)]);
  out.funnel = [log.funnel[0], log.funnel[1].kind, log.funnel[1].items().map((item) => item.id)];
  out.agentShown = P.boardShows(context.state.tasks[0]);
  const switcher = P.boardSwitch();
  out.choices = walk(switcher).filter((node) => node.tag === "option").map((node) => node.attrs.value);
  walk(switcher).find((node) => node.tag === "select").listeners.change({target: {value: "op:board:4"}});
  out.board = P.boardOthers().map((row) => row.task);
  out.stored = log.view["kanban.board"];
  log.view["kanban.board"] = "merged";
  P.opView.view = "merged";
  const collector = rows.find((row) => row.task === "OP#124");
  const card = P.sourceCard(collector, "all", collector.column);
  out.card = [card.attrs["data-source"], card.attrs["data-source-task"], card.attrs["data-collector"], walk(card).filter((node) => node.attrs["data-member"]).map((node) => [node.attrs["data-member"], node.attrs["data-column"]])];
  walk(card).find((node) => node.tag === "button" && textOf(node) === "Edit").listeners.click();
  out.opened = log.opened;
  out.popups = log.popups;
  out.draggable = card.attrs.draggable;
  const menu = P.openprojectMenu();
  out.menu = {
    sources: walk(menu).filter((node) => node.attrs["data-op-source"]).map((node) => [node.attrs["data-op-source"], node.attrs["data-error"]]),
    picks: walk(menu).filter((node) => node.attrs["data-op-pick"]).map((node) => node.attrs["data-op-pick"]),
    command: textOf(walk(menu).find((node) => node.attrs.id === "op-pick-command")),
    mapping: walk(menu).filter((node) => node.attrs["data-status-column"]).map((node) => [node.attrs["data-status-column"], walk(node).find((option) => option.tag === "option" && option.attrs.selected).attrs.value]),
    text: JSON.stringify(walk(menu).map((node) => node.attrs)), words: textOf(menu),
  };
  const projectTwo = walk(menu).find((node) => node.attrs["data-op-pick"] === "projects:2");
  projectTwo.children[0].listeners.change({target: {checked: false}});
  out.menu.after = textOf(walk(menu).find((node) => node.attrs.id === "op-pick-command"));
  const select = walk(menu).find((node) => node.attrs["data-status-column"] === "1");
  await select.listeners.change({target: {value: "queued"}});
  out.saved = log.saved;
  out.subs = P.opFilterCats().map((sub) => [sub.attrs["data-sub"], sub.children.map((pick) => `${pick.attrs["data-pick"]}=${pick.attrs["data-count"]}`)]);
  out.sources = P.sourceEntries().map((entry) => [entry.value, entry.count]);
  out.gantt = walk(P.openprojectGantt()).filter((node) => node.attrs["data-op"] && node.tag !== "text").map((node) => node.attrs["data-op"]);
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error.stack); process.exit(1); });
"""


def probed(out: list[str], q: str, failing: tuple[str, ...] = ()) -> dict:
    """Args:
        out: the funnel items flipped from their default: board ticks out of the merged view, members on.
        q: the Tasks filter.
        failing: API paths the second client run finds failing.
    """
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        client.sample(folder, write_config(folder / "host.json", [1, 2], [4]), keyring, Stub(), NOW)
        if failing:
            client.sample(folder, write_config(folder / "host.json", [1, 2], [4]), keyring, Stub(failing=failing), NOW + 300)
        view = instances.served(folder)
    github = [{"task": "o/r#4", "source": "github", "kind": "pr", "title": "Fix OP#124 docs", "url": "https://github.com/o/r/pull/4", "draft": True, "state": "OPEN", "branch": "feature/4", "worker": "dev", "repo": "o/r", "created": NOW - 60}]
    payload = {"sources": [(TEMPLATES / name).read_text(encoding="utf-8") for name in MODULES], "dir": str(TEMPLATES), "now": NOW, "view": view, "github": github, "lanes": [LANE], "out": out, "q": q}
    done = subprocess.run(["node", "-e", PROBE], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestOpenProjectPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed([], "")

    def test_the_file_is_read_once_and_its_schema_registers_the_op_keys(self):
        self.assertEqual(self.data["fetched"], 1)
        self.assertIn("op.risk_level", self.data["registered"])

    def test_the_merged_board_holds_every_source_with_the_collector_and_without_its_member(self):
        rows = {task: (source, column, collector) for task, source, column, collector in self.data["rows"]}
        self.assertNotIn("o/r#4", rows)
        self.assertEqual(rows["OP#124"], ("openproject", "draft", True))
        self.assertEqual(rows["OP#201"], ("openproject", "review", False))
        self.assertEqual(rows["OP-version#5"][0], "gantt")
        self.assertEqual(rows["other-machine"], ("remote", "remote", False))
        self.assertTrue(self.data["agentShown"])

    def test_the_funnel_offers_a_tick_per_board_and_show_members(self):
        widget, kind, ids = self.data["funnel"]
        self.assertEqual((widget, kind), ("tasks/board", "show"))
        self.assertEqual(ids[-1], "members")
        self.assertTrue({"board:agent", "board:github", "board:openproject", "board:op:board:4", "board:op:project:1", "board:op:project:2"} <= set(ids))

    def test_the_switcher_lists_the_boards_and_shows_one(self):
        self.assertEqual(self.data["choices"][0], "merged")
        self.assertIn("op:board:4", self.data["choices"])
        self.assertEqual(sorted(self.data["board"]), ["OP#124", "OP#300"])

    def test_the_switchers_choice_is_kept_in_the_view_store(self):
        self.assertEqual(self.data["stored"], "op:board:4")

    def test_the_collector_card_names_its_members_with_their_state_and_opens_the_task_popup(self):
        self.assertEqual(self.data["card"], ["openproject", "OP#124", "1", [["o/r#4", "draft"]]])
        self.assertEqual((self.data["opened"], self.data["popups"], self.data["draggable"]), ([], ["OP#124"], "true"))

    def test_the_menu_shows_sources_discovery_ticks_a_pick_row_and_the_mapping_without_the_token(self):
        menu = self.data["menu"]
        self.assertEqual(menu["sources"], [["project:1", "false"], ["project:2", "false"], ["board:4", "false"]])
        self.assertEqual(menu["picks"], ["projects:1", "projects:2", "boards:4"])
        self.assertTrue(menu["command"].endswith("pick --file ~/.config/kvb-orchestrator/openproject.json --url https://op.example.org --projects 1 2 --boards 4"))
        self.assertTrue(menu["after"].endswith("--projects 1 --boards 4"))
        self.assertEqual(menu["mapping"], [["1", "open"], ["7", "running"], ["9", "review"], ["12", "done"]])
        self.assertNotIn(TOKEN, menu["text"] + menu["words"])
        self.assertEqual(self.data["saved"], [{"statuses": {"9": "review", "1": "queued"}}])

    def test_each_op_field_with_values_gets_a_category_with_counts(self):
        subs = dict(self.data["subs"])
        self.assertEqual(subs["op.risk_level"], ["op.risk_level:Critical=0", "op.risk_level:High=5", "op.risk_level:Low=0"])
        self.assertIn("op.quarter:Q4=5", subs["op.quarter"])
        self.assertEqual(self.data["sources"], [["openproject", 5], ["gantt", 1]])

    def test_the_gantt_draws_dated_work_packages_and_versions(self):
        self.assertEqual(sorted(set(self.data["gantt"])), ["OP#123", "OP#124", "OP#125", "OP#201", "OP#300", "OP-version#5"])

    def test_a_ticked_out_board_and_show_members_change_the_merged_rows(self):
        found = probed(["board:op:project:2", "members"], "")
        tasks = [task for task, _, _, _ in found["rows"]]
        self.assertNotIn("OP#201", tasks)
        self.assertIn("o/r#4", tasks)

    def test_a_failing_source_shows_its_stored_error_in_the_source_list_and_keeps_its_items(self):
        found = probed([], "", ("/projects/2/work_packages",))
        self.assertEqual(found["menu"]["sources"], [["project:1", "false"], ["project:2", "true"], ["board:4", "false"]])
        self.assertIn("GET /projects/2/work_packages: HTTP 500", found["menu"]["words"])
        self.assertIn("OP#201", [task for task, _, _, _ in found["rows"]])

    def test_an_op_filter_narrows_the_rows(self):
        found = probed([], "op.status:new")
        self.assertEqual(sorted(task for task, source, _, _ in found["rows"] if source == "openproject"), ["OP#124", "OP#300"])


if __name__ == "__main__":
    unittest.main()
