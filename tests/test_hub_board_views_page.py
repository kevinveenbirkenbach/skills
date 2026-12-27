"""Exercise requirement 127 on the page: the board head, a GitHub card, the List sort, the Timeline, the graph and a matrix click."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MODULES = ("kanban-marks.js", "kanban.js", "github.js", "taskquery.js", "boardviews.js", "humanagents.js", "page-humans.js", "page-tasks-views.js")
BOARD = {"columns": ["queued", "running", "done"], "lanes": "priority"}
PROBE = r"""
const vm = require("vm");
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const make = (tag, attrs, children) => {
  const node = {tag, attrs: attrs || {}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false), listeners: (attrs && attrs.on) || {}};
  node.append = (...more) => node.children.push(...more);
  return node;
};
const walk = (node) => (node && typeof node === "object" ? [node, ...node.children.flatMap(walk)] : []);
const textOf = (node) => (node && typeof node === "object" ? node.children.map(textOf).join("") : String(node));
const log = {saved: [], adopted: [], went: [], opened: [], popups: [], drawn: 0};
const now = 1000 * 86400;
const context = {
  console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, encodeURIComponent, URLSearchParams,
  require: (name) => require(require("path").join(input.dir, name)),
  h: (tag, attrs, ...children) => make(tag, attrs, children), s: (tag, attrs, ...children) => make(tag, attrs, children),
  icon: (name) => make("svg", {"data-icon": name}, []), named: (label, hint) => ({title: hint || label, "aria-label": label}),
  keyAttrs: (id, attrs) => ({...attrs, "data-shortcut": id}), counter: (value) => make("span", {class: "count"}, [String(value)]), caret: () => make("i", {}, []),
  pill: (text, tone) => make("span", {class: "pill", "data-tone": tone}, [text]), revealed: String, emptyState: (title, text) => make("div", {class: "empty"}, [title, text]),
  stateTint: (node) => node, KANBAN_STATES: [{key: "running"}, {key: "queued"}, {key: "blocked"}, {key: "ended"}],
  GANTT: {label: 240, right: 28, top: 34, lane: 30, width: 1180, bar: 16}, ganttAxis: () => null, cut: (text) => text, fixed: (value) => value.toFixed(1),
  absolute: {format: () => "d"}, stampOf: (t) => new Date(t * 1000), nowSeconds: () => now, state: {task_edges: []},
  settings: {board: input.board}, kanban: {reveal: false, hiddenOnly: false, eye: null, only: ""}, taskView: {q: "status:open", sig: "x"},
  hiddenEye: (page, on, countAttrs) => ({page, on, countAttrs, root: make("span", {class: "hidden-eye"}, [])}),
  saveSettings: async (next) => { log.saved.push(next.board); return true; }, toast: () => null, drawTasks: () => { log.drawn += 1; },
  adoptTaskQuery: (text) => log.adopted.push(text), go: (screen, view) => log.went.push([screen, view]),
  githubSection: (rows) => make("section", {class: "gh-rows"}, rows.map((row) => make("li", {"data-github": row.task}, []))),
  needGithub: () => null, githubView: {data: {}}, shownGithub: () => [], taskSelect: () => null, document: {querySelectorAll: () => []},
  window: {open: (url) => log.opened.push(url)}, boardSwitch: () => null, openprojectMenu: () => null,
  srcSelect: (row) => log.popups.push(row.task), srcDrag: () => () => null, faceArts: [],
};
vm.createContext(context);
vm.runInContext(input.sources.join("\n") + "\nglobalThis.probe = {Kanban, GitHubInbox, boardPick, boardViewBar, boardEye, githubBoardCard, githubList, githubTimeline, taskGraph, repoMatrix, githubSort};", context);
const P = context.probe;
const iso = (t) => new Date(t * 1000).toISOString();
const url = (n) => `https://github.com/o/r/pull/${n}`;
const github = [
  P.GitHubInbox.rowOf({kind: "pr", repo: "o/r", number: 1, url: url(1), title: "Draft", draft: true, created: iso(now - 3600), closes: [{repo: "o/r", number: 9, url: url(9)}]}),
  P.GitHubInbox.rowOf({kind: "pr", repo: "o/r", number: 2, url: url(2), title: "Review", created: iso(now - 7200)}),
  P.GitHubInbox.rowOf({kind: "issue", repo: "o/r", number: 9, url: url(9), title: "Bug", created: iso(now - 9000)}),
];
const out = {};
const pick = P.boardPick();
out.pick = pick;
const bar = P.boardViewBar(pick, null);
const eye = P.boardEye();
out.eye = [eye.page, eye.countAttrs.id, eye.countAttrs["data-shortcut"], P.boardEye() === eye];
eye.on.only(true);
out.only = [context.kanban.hiddenOnly, log.drawn];
eye.on.reveal(true);
out.reveal = [context.kanban.reveal, context.kanban.hiddenOnly, log.drawn];
out.placed = [walk(bar).some((node) => node.attrs.class === "hidden-eye"), walk(P.boardViewBar(pick, eye.root)).some((node) => node.attrs.class === "hidden-eye")];
const presets = walk(bar).filter((node) => node.attrs["data-preset"]);
out.presets = presets.map((node) => [node.attrs["data-preset"], node.attrs["aria-pressed"]]);
presets.find((node) => node.attrs["data-preset"] === "prs").listeners.click();
out.repicked = context.kanban.reveal;
const lanes = walk(bar).find((node) => node.attrs.id === "kanban-lanes");
lanes.listeners.change({target: {value: "repo"}});
out.shortcuts = walk(bar).map((node) => node.attrs["data-shortcut"]).filter(Boolean);
const card = P.githubBoardCard(github[0], "unpinned", "draft");
out.card = [card.attrs["data-github"], card.attrs["data-column"], card.attrs.draggable || null, card.attrs.class.includes("is-working")];
card.listeners.click();
const list = P.githubList(github);
out.list = walk(list).filter((node) => node.attrs["data-github"]).map((node) => node.attrs["data-github"]);
walk(list).find((node) => node.attrs.id === "gh-sort-flip").listeners.click();
out.flipped = walk(P.githubList(github)).filter((node) => node.attrs["data-github"]).map((node) => node.attrs["data-github"]);
const timeline = P.githubTimeline(github);
out.bars = walk(timeline).filter((node) => node.tag === "rect" && node.attrs["data-github"]).map((node) => [node.attrs["data-github"], node.attrs["data-column"], node.attrs["data-start"]]);
const graph = P.taskGraph([], github);
out.edges = walk(graph).filter((node) => node.attrs.class && String(node.attrs.class).startsWith("dep-edge ") && node.attrs["data-from"]).map((node) => [node.attrs["data-from"], node.attrs["data-to"], node.attrs["data-kind"]]);
out.nodes = walk(graph).filter((node) => node.attrs["data-node"]).map((node) => node.attrs["data-node"]);
const matrix = P.repoMatrix([], github);
const review = walk(matrix).find((node) => node.tag === "button" && node.attrs["data-repo"] === "o/r" && node.attrs["data-column"] === "review");
out.cell = textOf(review);
review.listeners.click();
out.after = {only: context.kanban.only, adopted: log.adopted, went: log.went};
setTimeout(() => {
  out.saved = log.saved;
  out.opened = log.opened;
  out.popups = log.popups;
  console.log(JSON.stringify(out));
}, 0);
"""


def probed(board: dict, changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        board: the board section of the hub settings the page reads.
        changes: per module file an (old, new) replacement applied once, a negative control.

    Returns:
        What PROBE found driving the board head and the views.
    """
    if not shutil.which("node"):
        raise unittest.SkipTest("no node")

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    payload = {"sources": [read(name) for name in MODULES], "dir": str(TEMPLATES), "board": board}
    done = subprocess.run(["node", "-e", PROBE], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestBoardViewsPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed(BOARD, {})

    def test_the_hidden_eye_shows_only_the_hidden_columns_or_unhides_them_until_the_next_columns_pick(self):
        self.assertEqual(self.data["eye"], ["tasks", "kanban-hidden", "kanban-hidden", True])
        self.assertEqual(self.data["only"], [True, 1])
        self.assertEqual(self.data["reveal"], [True, False, 2])
        self.assertFalse(self.data["repicked"])

    def test_the_eye_sits_in_the_board_head_only_off_the_tasks_screen(self):
        self.assertEqual(self.data["placed"], [False, True])
        self.assertEqual(sorted(self.data["shortcuts"]), ["kanban-columns", "kanban-lanes"])

    def test_presets_and_lanes_save_to_the_hub_settings(self):
        self.assertEqual(self.data["pick"], {"columns": ["queued", "running", "done"], "lanes": "priority"})
        self.assertEqual(self.data["presets"], [["agents", "true"], ["prs", "false"], ["issues", "false"], ["all", "false"]])
        self.assertEqual(self.data["saved"], [
            {"columns": ["draft", "review", "changes", "queued", "ready", "done"], "lanes": "priority"},
            {"columns": ["queued", "running", "done"], "lanes": "repo"},
        ])

    def test_a_github_card_opens_the_task_popup_drags_and_never_glows(self):
        self.assertEqual(self.data["card"], ["o/r#1", "draft", "true", False])
        self.assertEqual(self.data["popups"], ["o/r#1"])
        self.assertNotIn("https://github.com/o/r/pull/1", self.data["opened"])

    def test_the_list_sorts_by_age_and_flips(self):
        self.assertEqual(self.data["list"], ["o/r#1", "o/r#2", "o/r#9"])
        self.assertEqual(self.data["flipped"], ["o/r#9", "o/r#2", "o/r#1"])

    def test_the_timeline_graph_and_matrix_draw_the_items(self):
        self.assertEqual([bar[:2] for bar in self.data["bars"]], [["o/r#9", "open"], ["o/r#2", "review"], ["o/r#1", "draft"]])
        self.assertEqual(self.data["edges"], [["o/r#1", "o/r#9", "closes"]])
        self.assertEqual(sorted(self.data["nodes"]), ["o/r#1", "o/r#2", "o/r#9"])
        self.assertEqual(self.data["cell"], "1")
        self.assertEqual(self.data["after"], {"only": "review", "adopted": ["status:open repo:o/r"], "went": [["tasks", "board"]]})

    def test_a_broken_hidden_count_sort_flip_or_matrix_filter_fails_the_checks(self):
        cases = {
            "hidden": ("        kanban.reveal = true;", "        kanban.reveal = false;", lambda data: data["reveal"][0] is True),
            "flip": ("githubSort.descending = !githubSort.descending;", "githubSort.descending = false;", lambda data: data["flipped"] == ["o/r#9", "o/r#2", "o/r#1"]),
            "only": ("    kanban.only = column;", "    kanban.only = \"\";", lambda data: data["after"]["only"] == "review"),
            "lanes": ("saveBoard({columns: pick.columns, lanes: event.target.value}", "saveBoard({columns: pick.columns, lanes: pick.lanes}", lambda data: data["saved"][-1]["lanes"] == "repo"),
        }
        for name, (old, new, holds) in cases.items():
            with self.subTest(name=name):
                self.assertTrue(holds(self.data))
                self.assertFalse(holds(probed(BOARD, {"page-tasks-views.js": (old, new)})))


if __name__ == "__main__":
    unittest.main()
