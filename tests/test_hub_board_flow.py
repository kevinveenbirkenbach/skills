"""Exercise requirement 127: one column set for tasks, PRs and issues, the picker presets, hidden counts, lanes and the extra views."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB
from kvb_orchestrator import settings
from kvb_orchestrator.errors import ToolError

TEMPLATES = HUB / "templates"
MODULES = ("kanban-marks.js", "kanban.js", "github.js", "boardviews.js")
PROBE = r"""
const dir = process.argv[1];
const K = require(`${dir}/kanban.js`);
const G = require(`${dir}/github.js`);
const V = require(`${dir}/boardviews.js`);
const H = 3600, D = 86400, now = 1000 * D;
const iso = (t) => new Date(t * 1000).toISOString();
const task = (id, fields) => ({task: id, kind: "task", status: "queued", ended: false, start: null, end: null, prio: null, wsjf: null, after: [], repo: "", branch: "-", worktree_branch: "", workdir: "-", worktree: "", title: id, ...fields});
const url = (repo, number) => `https://github.com/${repo}/pull/${number}`;
const pr = (repo, number, fields) => G.rowOf({kind: "pr", repo, number, url: url(repo, number), title: `PR ${number}`, author: "dev", created: iso(now - number * H), updated: iso(now - H), ...fields});
const issue = (repo, number, fields) => G.rowOf({kind: "issue", repo, number, url: url(repo, number), title: `Issue ${number}`, author: "ops", created: iso(now - number * H), ...fields});
const tasks = [
  task("work/run", {prio: 1, status: "running", start: now - H, repo: "o/r"}),
  task("work/wait", {branch: "feature/x"}),
  task("work/old", {status: "done", ended: true, end: now - D - 1}),
  task("operator/cmd", {kind: "command"}),
];
const github = [
  pr("o/r", 1, {draft: true}),
  pr("o/r", 2, {review_decision: "CHANGES_REQUESTED"}),
  pr("o/r", 3, {state: "MERGED", updated: iso(now - 2 * H)}),
  pr("o/r", 4, {checks: "PENDING"}),
  pr("o/r", 5, {review_decision: "APPROVED", checks: "SUCCESS"}),
  pr("o/r", 6, {head: "feature/x", closes: [{repo: "o/r", number: 10, url: url("o/r", 10)}]}),
  pr("x/y", 7, {review_decision: "APPROVED", checks: "FAILURE"}),
  issue("o/r", 10, {prs: [{repo: "o/r", number: 6, url: url("o/r", 6)}]}),
  issue("o/r", 11, {}),
  issue("x/y", 12, {state: "closed"}),
];
const board = (columns, lanes, reveal, hiddenOnly = false) => {
  const found = K.flowBoard(tasks.filter(K.onBoard), github, {now, old: false, columns, lanes, reveal, hiddenOnly});
  return {columns: found.columns.map(([id]) => id), hidden: found.hidden, folded: found.folded,
    lanes: found.lanes.map((lane) => [lane.id, lane.label, lane.count, Object.fromEntries(Object.entries(lane.cells).filter(([, rows]) => rows.length).map(([column, rows]) => [column, rows.map((row) => row.task)]))])};
};
const all = K.FLOW.map(([id]) => id);
const noDraft = all.filter((id) => id !== "draft");
const graph = V.graph(tasks.filter(K.onBoard), github, [{from: "work/run", to: "work/wait", kind: "after"}, {from: "work/run", to: "gone", kind: "after"}]);
const layout = V.layered(graph.nodes, graph.edges);
const cyclic = V.layered([{id: "a"}, {id: "b"}], [{from: "a", to: "b"}, {from: "b", to: "a"}]);
const matrix = V.matrix([...tasks.filter(K.onBoard), ...github]);
console.log(JSON.stringify({
  flow: K.FLOW.map(([id]) => id), lanes: K.LANE_MODES.map(([id]) => id),
  columns: Object.fromEntries([...tasks, ...github].map((row) => [row.task, K.flowColumn(row)])),
  presets: Object.fromEntries(K.PRESETS.map(([id, , ids]) => [id, ids])),
  presetOf: [K.presetOf(K.PRESETS[1][2]), K.presetOf(["queued", "done", "running"]), K.presetOf(["review"])],
  shown: [K.shownColumns(["done", "open", "nope", "open"]), K.shownColumns([]).length],
  prs: board(K.PRESETS[1][2], "priority", false),
  hiddenDraft: board(noDraft, "none", false),
  revealed: board(noDraft, "none", true),
  hiddenOnly: board(noDraft, "none", false, true),
  repo: board(all, "repo", false),
  none: board(all, "none", false),
  account: board(all, "account", false).lanes.map(([id, label, count]) => [id, label, count]),
  type: board(all, "type", false).lanes.map(([id, , count]) => [id, count]),
  priority: board(all, "priority", false).lanes.map(([id, , count, cells]) => [id, count, cells]),
  accounts: [K.accountOf({repo: "o/r"}), K.accountOf({repo: "skills", worktree: "/home/u/Repositories/github.com/acme/skills/.worktrees/x"}), K.accountOf({repo: "/abs/path", workdir: "-"})],
  edges: graph.edges.map((edge) => [edge.from, edge.to, edge.kind]),
  refs: graph.nodes.filter((node) => node.kind === "ref").map((node) => node.id),
  layers: Object.fromEntries(layout.nodes.map((node) => [node.id, node.layer])),
  size: [layout.width > 0, layout.height > 0, new Set(layout.nodes.map((node) => `${node.x},${node.y}`)).size === layout.nodes.length],
  cyclic: cyclic.nodes.map((node) => [node.id, node.layer]),
  matrix: {repos: matrix.repos, review: matrix.cells["o/r"].review, ready: matrix.cells["o/r"].ready, running: matrix.cells["o/r"].running, total: matrix.total, none: matrix.cells[""].queued},
  timeline: V.timeline(github, now).map((bar) => [bar.task, bar.column, bar.start, bar.end]),
  byAge: V.sortGithub(github, "age", false, now).map((row) => row.task),
  byStatus: V.sortGithub(github, "status", false, now).map((row) => row.task).slice(0, 3),
  byChecks: V.sortGithub(github.filter((row) => row.kind === "pr"), "checks", true, now).map((row) => row.task)[0],
  states: [G.rowOf({kind: "pr", repo: "a/b", number: 1, url: url("a/b", 1)}).state, G.rowOf({kind: "issue", repo: "a/b", number: 2, url: url("a/b", 2), state: "weird"}).state],
  now,
}));
"""


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: per module file an (old, new) replacement applied once, a negative control; old must be in the file.

    Returns:
        What PROBE found over the modules.
    """
    if not shutil.which("node"):
        raise unittest.SkipTest("no node")
    with tempfile.TemporaryDirectory() as scratch:
        for name in MODULES:
            text = (TEMPLATES / name).read_text(encoding="utf-8")
            if name in changes:
                old, new = changes[name]
                if old not in text:
                    raise AssertionError(f"{name} lost {old!r}")
                text = text.replace(old, new, 1)
            (Path(scratch) / name).write_text(text, encoding="utf-8")
        done = subprocess.run(["node", "-e", PROBE, scratch], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestBoardFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_each_type_maps_into_the_one_column_set(self):
        self.assertEqual(self.data["flow"], ["open", "draft", "review", "changes", "queued", "running", "ready", "done"])
        self.assertEqual(self.data["columns"], {
            "work/run": "running", "work/wait": "queued", "work/old": "done", "operator/cmd": "queued",
            "o/r#1": "draft", "o/r#2": "changes", "o/r#3": "done", "o/r#4": "queued", "o/r#5": "ready", "o/r#6": "review", "x/y#7": "review",
            "o/r#10": "running", "o/r#11": "open", "x/y#12": "done",
        })
        self.assertEqual(self.data["states"], ["OPEN", "OPEN"])

    def test_the_presets_set_their_columns_and_a_hand_picked_set_names_none(self):
        presets = self.data["presets"]
        self.assertEqual(presets["prs"], ["draft", "review", "changes", "queued", "ready", "done"])
        self.assertEqual((presets["agents"], presets["issues"], presets["all"]), (["queued", "running", "done"], ["open", "running", "done"], self.data["flow"]))
        self.assertEqual(self.data["presetOf"], ["prs", "agents", ""])
        self.assertEqual(self.data["shown"], [["open", "done"], 8])
        self.assertEqual(self.data["prs"]["columns"], ["waits", *presets["prs"]])

    def test_a_hidden_column_counts_its_cards_and_reveal_draws_them(self):
        hidden = self.data["hiddenDraft"]
        self.assertEqual((hidden["folded"], "draft" in hidden["columns"]), (1, False))
        self.assertNotIn("draft", hidden["lanes"][0][3])
        shown = self.data["revealed"]
        self.assertEqual((shown["folded"], shown["columns"]), (1, ["waits", *self.data["flow"]]))
        self.assertEqual(shown["lanes"][0][3]["draft"], ["o/r#1"])
        self.assertEqual(self.data["prs"]["folded"], 3)

    def test_hidden_only_draws_just_the_hidden_columns_that_hold_a_card(self):
        only = self.data["hiddenOnly"]
        self.assertEqual((only["folded"], only["columns"]), (1, ["draft"]))
        self.assertEqual([lane[3] for lane in only["lanes"]], [{"draft": ["o/r#1"]}])

    def test_lanes_group_by_repository_account_type_priority_or_none(self):
        self.assertEqual([lane[:3] for lane in self.data["repo"]["lanes"]], [["o/r", "o/r", 9], ["x/y", "x/y", 2], ["-", "No repository", 1]])
        self.assertEqual(len(self.data["none"]["lanes"]), 1)
        self.assertEqual(self.data["none"]["lanes"][0][2], 12)
        self.assertEqual(self.data["none"]["hidden"], 1)
        self.assertEqual(self.data["account"], [["o", "o", 9], ["x", "x", 2], ["-", "No account", 1]])
        self.assertEqual(self.data["type"], [["agents", 2], ["pr", 7], ["issue", 3]])
        priority = {lane: (count, cells) for lane, count, cells in self.data["priority"]}
        self.assertEqual(priority["p1"], (1, {"running": ["work/run"]}))
        self.assertEqual(priority["unpinned"][0], 11)
        self.assertEqual(self.data["accounts"], ["o", "acme", ""])

    def test_the_graph_links_a_pr_to_the_issue_it_closes_and_a_task_to_the_pr_of_its_branch(self):
        self.assertEqual(self.data["edges"], [["o/r#6", "o/r#10", "closes"], ["work/wait", "o/r#6", "branch"], ["work/run", "work/wait", "after"]])
        self.assertEqual(self.data["refs"], [])
        layers = self.data["layers"]
        self.assertLess(layers["work/run"], layers["work/wait"])
        self.assertLess(layers["work/wait"], layers["o/r#6"])
        self.assertLess(layers["o/r#6"], layers["o/r#10"])
        self.assertEqual(self.data["size"], [True, True, True])
        self.assertEqual(self.data["cyclic"], [["a", 0], ["b", 1]])

    def test_the_matrix_counts_each_repository_and_column(self):
        self.assertEqual(self.data["matrix"], {"repos": ["o/r", "x/y", ""], "review": 1, "ready": 1, "running": 2, "total": 13, "none": 1})

    def test_the_timeline_draws_a_bar_per_item_from_its_opening_and_the_list_sorts_by_age(self):
        now = self.data["now"]
        bars = {task: (column, start, end) for task, column, start, end in self.data["timeline"]}
        self.assertEqual(bars["o/r#1"], ("draft", now - 3600, now))
        self.assertEqual(bars["o/r#3"], ("done", now - 3 * 3600, now - 2 * 3600))
        self.assertEqual(len(bars), 10)
        self.assertEqual(self.data["byAge"][:3], ["o/r#1", "o/r#2", "o/r#3"])
        self.assertEqual(self.data["byAge"][-1], "x/y#12")
        self.assertEqual(self.data["byStatus"], ["o/r#11", "o/r#1", "o/r#6"])
        self.assertEqual(self.data["byChecks"], "o/r#1")


class TestBoardFlowNegativeControls(unittest.TestCase):
    def test_a_broken_mapping_preset_hidden_count_lane_or_edge_fails_the_checks(self):
        cases = {
            "draft": ({"kanban.js": ("    if (row.draft) {", "    if (false) {")}, lambda data: data["columns"]["o/r#1"] == "draft"),
            "issue": ({"kanban.js": ('return (row.prs || []).length ? "running" : "open";', 'return "open";')}, lambda data: data["columns"]["o/r#10"] == "running"),
            "preset": ({"kanban.js": ('["prs", "PRs", ["draft", "review", "changes", "queued", "ready", "done"]]', '["prs", "PRs", ["draft", "review", "changes", "ready", "done"]]')}, lambda data: data["presets"]["prs"] == ["draft", "review", "changes", "queued", "ready", "done"]),
            "folded": ({"kanban.js": ("folded: folded.length}", "folded: 0}")}, lambda data: data["hiddenDraft"]["folded"] == 1),
            "lanes": ({"kanban.js": ('repo: () => String(row.repo || "") || "-",', 'repo: () => "-",')}, lambda data: data["repo"]["lanes"][0][2] == 9),
            "closes": ({"boardviews.js": ('add(row.task, ref(link), "closes");', "ref(link);")}, lambda data: ["o/r#6", "o/r#10", "closes"] in data["edges"]),
            "age": ({"boardviews.js": ("age(a) - age(b)),", "age(b) - age(a)),")}, lambda data: data["byAge"][:3] == ["o/r#1", "o/r#2", "o/r#3"]),
        }
        baseline = probed({})
        for name, (changes, holds) in cases.items():
            with self.subTest(name=name):
                self.assertTrue(holds(baseline))
                self.assertFalse(holds(probed(changes)))


class TestBoardSetting(unittest.TestCase):
    def test_the_page_and_the_hub_name_the_same_columns_and_lane_modes(self):
        data = probed({})
        self.assertEqual(list(settings.BOARD_COLUMNS), data["flow"])
        self.assertEqual(list(settings.BOARD_LANES), data["lanes"])
        self.assertEqual(settings.SETTINGS["board"], {"columns": data["flow"], "lanes": "priority"})
        self.assertIn("board", settings.LATE)

    def test_the_board_setting_is_checked_and_kept_in_column_order(self):
        self.assertEqual(settings.board_setting({"columns": ["done", "draft"], "lanes": "repo"}), {"columns": ["draft", "done"], "lanes": "repo"})
        for raw in ({"columns": [], "lanes": "none"}, {"columns": ["mars"], "lanes": "none"}, {"columns": ["done", "done"], "lanes": "none"}, {"columns": ["done"], "lanes": "owner"},
                    {"columns": "done", "lanes": "none"}, {"columns": ["done"]}, {"columns": ["done"], "lanes": "none", "extra": 1}):
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                settings.board_setting(raw)

    def test_a_saved_board_choice_survives_a_reload_and_an_old_file_takes_the_default(self):
        with tempfile.TemporaryDirectory() as scratch:
            file = Path(scratch) / "settings.json"
            store = settings.Settings(file)
            self.assertEqual(store.get()["board"], settings.SETTINGS["board"])
            picked = {"columns": ["draft", "review", "changes", "queued", "ready", "done"], "lanes": "repo"}
            store.put({**store.get(), "board": picked}, store.get())
            self.assertEqual(settings.Settings(file).get()["board"], picked)
            stored = json.loads(file.read_text(encoding="utf-8"))
            stored.pop("board")
            file.write_text(json.dumps(stored), encoding="utf-8")
            self.assertEqual(settings.Settings(file).get()["board"], settings.SETTINGS["board"])
            self.assertEqual(settings.completed({key: value for key, value in store.get().items() if key != "board"}, store.get())["board"], picked)


if __name__ == "__main__":
    unittest.main()
