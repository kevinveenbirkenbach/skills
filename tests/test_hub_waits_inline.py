from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB, template_files

TEMPLATES = HUB / "templates"
MODULES = ("kanban-marks.js", "kanban.js", "cloudboard.js", "boardrules.js", "ambience.js", "github.js", "taskquery.js", "waits.js", "page-waits.js")
PROBE = r"""
const vm = require("vm");
const dir = process.argv[1];
const fs = require("fs");
const W = require(`${dir}/waits.js`);
const K = require(`${dir}/kanban.js`);
const B = require(`${dir}/boardrules.js`);
const Q = require(`${dir}/taskquery.js`);
const D = 86400, now = 1000 * D;
const task = (id, fields) => ({task: id, kind: "task", status: "queued", ended: false, start: null, end: null, prio: null, wsjf: null, after: [], repo: "", branch: "-", worktree_branch: "", workdir: "-", worktree: "",
  title: id, worker: "-", roles: {}, open_work: [], objective: "-", queue: null, ...fields});
const item = (id, fields) => ({kind: "operator", id, title: `run ${id}`, command: `make ${id}\nsecond line`, agent: "", check: "manual", ts: 10, ...fields});
const tasks = [
  task("work/main", {worker: "Main", status: "running", start: now - 60}),
  task("work/follows", {after: ["operator/follow-me"]}),
  task("work/slug"),
  task("work/two-a", {worker: "Two"}),
  task("work/two-b", {worker: "Two"}),
  task("work/done", {worker: "Gone", status: "done", ended: true}),
  task("operator/follow-me", {kind: "command"}),
  task("operator/work/slug/push", {kind: "command"}),
  task("operator/main-step", {kind: "command"}),
  task("operator/lonely", {kind: "command"}),
  task("operator/own-after", {kind: "command", after: ["work/slug"]}),
  task("operator/ended-agent", {kind: "command"}),
  task("operator/old", {kind: "command", status: "done", ended: true}),
  task("queue/q-1", {kind: "queue", worker: "Main"}),
];
const inbox = [
  item("operator/follow-me"), item("operator/work/slug/push"), item("operator/main-step", {agent: "Main"}), item("operator/lonely", {agent: "Nobody"}),
  item("operator/own-after"), item("operator/two-step", {agent: "Two"}), item("operator/ended-agent", {agent: "Gone"}), item("operator/decide", {check: "decision", title: "Merge now?\nToday."}),
  item("operator/settled", {settled: true}), {kind: "review", id: "r-1", title: "review"},
];
const found = W.plan(tasks, inbox);
const every = () => true;
const all = W.arrange(found, tasks, tasks, tasks, every);
const parentless = W.arrange(found, tasks.filter((row) => row.task !== "work/main"), tasks.filter((row) => row.task !== "work/main"), tasks, every);
const query = Q.parse("waits:operator");
const context = {me: "Operator", stale: () => false, running: () => false, waits: (row) => W.holds(found, row)};
const kept = tasks.filter((row) => Q.matches(query, row, context)).map((row) => row.task);
const blind = tasks.filter((row) => Q.matches(query, row, {...context, waits: undefined})).length;
const parents = tasks.filter(K.onBoard);
const laid = W.arrange(found, parents, tasks, tasks, every);
const counted = parents.map((row) => W.withCount(row, (laid.under[row.task] || []).length));
const loose = laid.rows.filter((row) => Object.hasOwn(laid.loose, row.task)).map((row) => W.cardOf(row, laid.loose[row.task]));
const shape = (rows, others) => {
  const flow = B.layout(rows, others, {now, old: false, lanes: "priority", statuses: []});
  return {columns: flow.columns.map(({id}) => id), waits: flow.lanes.flatMap((lane) => lane.cells.waits || []).map((row) => row.task).sort()};
};
const hands = (calm) => [0, 1, 2, 3].map((tick) => W.hand(tick, calm));

const made = [];
const textOf = (node) => (node && typeof node === "object" ? node.children.map(textOf).join("") : String(node));
const make = (tag, attrs, children) => {
  const node = {tag, attrs: {...(attrs || {})}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false), listeners: (attrs && attrs.on) || {}, sets: 0};
  delete node.attrs.on;
  Object.defineProperty(node, "hidden", {get: () => Boolean(node.attrs.hidden), set: (value) => { node.attrs.hidden = value; }});
  Object.defineProperty(node, "textContent", {get: () => textOf(node), set: (value) => { node.children = [String(value)]; node.sets += 1; }});
  node.setAttribute = (key, value) => { node.attrs[key] = value; };
  made.push(node);
  return node;
};
const walk = (node) => (node && typeof node === "object" ? [node, ...node.children.flatMap(walk)] : []);
const went = [];
const page = {
  console, Object, Array, String, Number, Boolean, Map, Set, JSON, Math, require: (name) => require(`${dir}/${name.replace("./", "")}`),
  h: (tag, attrs, ...children) => make(tag, attrs, children), asWritten: (tag, attrs, text) => make(tag, {...attrs, "data-as-written": "yes"}, [text]), strange: (agent) => agent.startsWith("cloud/"), pill: (text, tone) => make("span", {class: "pill", "data-tone": tone}, [text]), revealed: (text) => String(text).replace(/\n/g, "U+000A"), revealedLines: String,
  named: (label, hint) => ({title: hint || label, "aria-label": label}), iconBtn: (name, label, cls, run) => make("button", {class: `${cls} icon-only`, "aria-label": label, on: {click: run}}, []),
  commandChip: (command, cls) => make("code", {class: `cmd-chip ${cls}`, "data-full": command}, [String(command).split("\n").join(" ⏎ ")]),
  go: (screen, view) => went.push([screen, view]), KIND_TONES: {decision: "violet"}, calm: {matches: false}, cliPill: () => null,
  document: {querySelectorAll: (selector) => (selector === ".waits-hand" ? made.filter((node) => String(node.attrs.class).split(" ").includes("waits-hand")) : [])},
  agentKey: (name) => (name === "Older" ? "s-main" : name), nameOf: (key) => (key === "s-main" ? "Main" : key),
  state: {tasks, inbox: inbox.map((row) => (row.agent === "Main" ? {...row, agent: "Older"} : row))}, taskView: {q: "waits:operator"}, taskQueryContext: () => context,
};
vm.createContext(page);
const sources = ["kanban-marks.js", "kanban.js", "github.js", "taskquery.js", "waits.js", "page-waits.js"].map((name) => fs.readFileSync(`${dir}/${name}`, "utf8"));
vm.runInContext(`${sources.join("\n")}\nglobalThis.probe = {waitsEntry, waitsUnder, waveHands, waitsLaid, waitsView};`, page);
const P = page.probe;
const pageLaid = P.waitsLaid(tasks, tasks);
const entry = P.waitsEntry(inbox[3], false);
const decision = P.waitsEntry(inbox[7], false);
const chip = walk(entry).find((node) => String(node.attrs.class).includes("cmd-chip"));
walk(entry).find((node) => node.tag === "button").listeners.click({stopPropagation: () => null});
const first = P.waitsUnder("work/main", pageLaid.under["work/main"]);
const shut = [first.list.hidden, first.badge.attrs["aria-expanded"], first.badge.attrs["data-waits"]];
first.badge.listeners.click({stopPropagation: () => null, currentTarget: first.badge});
const opened = [first.list.hidden, first.badge.attrs["aria-expanded"], walk(first.list).filter((node) => node.attrs["data-operator"]).map((node) => node.attrs["data-operator"])];
const again = P.waitsUnder("work/main", pageLaid.under["work/main"]);
const none = P.waitsUnder("work/slug", []);
const wave = (calm) => {
  page.calm.matches = calm;
  const before = made.filter((node) => String(node.attrs.class).split(" ").includes("waits-hand")).map(textOf);
  P.waveHands();
  const after = made.filter((node) => String(node.attrs.class).split(" ").includes("waits-hand"));
  return {before: [...new Set(before)], after: [...new Set(after.map(textOf))], sets: after.reduce((sum, node) => sum + node.sets, 0)};
};
const moving = wave(false);
const still = [wave(true), wave(true)];
console.log(JSON.stringify({
  ids: found.ids, parent: found.parent,
  rows: all.rows.map((row) => row.task), under: Object.fromEntries(Object.entries(all.under).map(([key, items]) => [key, items.map((entry) => entry.id)])), loose: Object.keys(all.loose).sort(),
  synthetic: all.rows.filter((row) => !tasks.includes(row)).map((row) => [row.task, row.kind, row.title, row.worker]),
  parentless: [Object.keys(parentless.loose).sort(), parentless.rows.map((row) => row.task).includes("operator/main-step")],
  filtered: W.arrange(found, tasks, tasks, tasks, () => false).rows.filter((row) => !tasks.includes(row)).length,
  kept, blind, error: Q.parse("waits:nobody").errors.map((entry) => entry.error),
  board: shape(counted, loose), calmBoard: shape([], []), mapped: [K.flowColumn(counted.find((row) => row.task === "work/main")), K.flowColumn(counted.find((row) => row.task === "work/two-a"))],
  typeLane: B.layout([], [loose[0]], {now, old: false, lanes: "type", statuses: []}).lanes.map((lane) => lane.id),
  hands: hands(false), calmHands: hands(true),
  entry: {cls: entry.attrs.class, operator: entry.attrs["data-operator"], pill: walk(entry).filter((node) => node.attrs.class === "pill").map((node) => [textOf(node), node.attrs["data-tone"]]), chip: chip ? [textOf(chip), chip.attrs["data-full"]] : null, went},
  decision: walk(decision).some((node) => String(node.attrs.class).includes("cmd-chip")) ? "chip" : walk(decision).find((node) => node.attrs.class === "waits-question") ? textOf(walk(decision).find((node) => node.attrs.class === "waits-question")) : "none",
  shut, opened, again: [again.list.hidden, again.badge.attrs["aria-expanded"]], none: [none.badge, none.list],
  moving, still, drawn: ["cloud/walle-tv", "Skills"].map((agent) => walk(P.waitsEntry({...inbox[7], agent}, false)).find((node) => node.attrs.class === "waits-question").attrs["data-as-written"] === "yes"),
}));
"""
BLOCK = re.compile(r'"aria-label": "Waits on Operator"|class: "operator-rows"')
VIEW_SCRIPTS = re.compile(r"^page-(tasks|kanban|waits|home|board|match)[\w-]*\.js$")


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


def blocks(texts: dict[str, str]) -> list[str]:
    """Args:
        texts: template file name to its text.

    Returns:
        "file:line" of every separate Waits on Operator block a task view script builds; the Waits on Operator page of
        page-inbox.js, where the rows are acted on, is no task view.
    """
    return [f"{name}:{index + 1}" for name, text in sorted(texts.items()) if VIEW_SCRIPTS.match(name) for index, line in enumerate(text.splitlines()) if BLOCK.search(line)]


class TestGrouping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_each_open_row_finds_its_task_by_after_own_after_slug_or_its_agents_one_open_task(self):
        self.assertEqual(self.data["ids"], ["operator/follow-me", "operator/work/slug/push", "operator/main-step", "operator/lonely", "operator/own-after", "operator/two-step", "operator/ended-agent", "operator/decide"])
        self.assertEqual(self.data["parent"], {
            "operator/follow-me": "work/follows", "operator/work/slug/push": "work/slug", "operator/main-step": "work/main", "operator/lonely": "",
            "operator/own-after": "work/slug", "operator/two-step": "", "operator/ended-agent": "", "operator/decide": "",
        })

    def test_rows_with_a_shown_task_hang_under_it_and_the_rest_stand_alone_in_place(self):
        self.assertEqual(self.data["under"], {"work/follows": ["operator/follow-me"], "work/slug": ["operator/work/slug/push", "operator/own-after"], "work/main": ["operator/main-step"]})
        self.assertEqual(self.data["loose"], ["operator/decide", "operator/ended-agent", "operator/lonely", "operator/two-step"])
        rows = self.data["rows"]
        for hung in ("operator/follow-me", "operator/work/slug/push", "operator/main-step", "operator/own-after"):
            self.assertNotIn(hung, rows)
        self.assertLess(rows.index("operator/lonely"), rows.index("operator/old"))
        self.assertIn("operator/old", rows)
        self.assertEqual(self.data["synthetic"], [["operator/two-step", "command", "run operator/two-step", "Two"], ["operator/decide", "command", "Merge now?\nToday.", "-"]])

    def test_a_row_whose_task_is_not_shown_stands_alone(self):
        loose, kept = self.data["parentless"]
        self.assertIn("operator/main-step", loose)
        self.assertTrue(kept)

    def test_a_row_the_register_rows_lack_shows_only_when_the_filter_passes_it(self):
        self.assertEqual(self.data["filtered"], 0)


class TestFilter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_waits_operator_keeps_the_waiting_rows_and_their_tasks(self):
        self.assertEqual(sorted(self.data["kept"]), sorted([
            "work/main", "work/follows", "work/slug", "operator/follow-me", "operator/work/slug/push", "operator/main-step", "operator/lonely", "operator/own-after", "operator/ended-agent",
        ]))
        self.assertEqual(self.data["blind"], 0)
        self.assertEqual(self.data["error"], ["waits: operator"])


class TestBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_the_first_column_holds_every_task_with_a_waiting_row_and_every_row_without_one(self):
        board = self.data["board"]
        self.assertEqual(board["columns"], ["waits", "queued", "laptop", "remote", "done"])
        self.assertEqual(board["waits"], sorted(["work/main", "work/follows", "work/slug", "operator/lonely", "operator/two-step", "operator/ended-agent", "operator/decide"]))
        self.assertEqual(self.data["mapped"], ["waits", "queued"])
        self.assertEqual(self.data["typeLane"], ["agents"])

    def test_the_waits_column_stands_first_also_while_nothing_waits(self):
        self.assertEqual((self.data["calmBoard"]["columns"][0], self.data["calmBoard"]["waits"]), ("waits", []))


class TestPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_a_standalone_row_carries_the_hand_the_orange_pill_and_its_command_on_one_line(self):
        entry = self.data["entry"]
        self.assertEqual((entry["cls"], entry["operator"]), ("task-row waits-row", "operator/lonely"))
        self.assertEqual(entry["pill"], [["Waits on you", "warn"]])
        self.assertEqual(entry["chip"], ["make operator/lonely ⏎ second line", "make operator/lonely\nsecond line"])
        self.assertEqual(entry["went"], [["inbox", None]])
        self.assertEqual(self.data["decision"], "Merge now?\nToday.")
        self.assertEqual(self.data["drawn"], [True, False])

    def test_the_badge_counts_the_rows_under_a_task_and_opens_them_on_click(self):
        self.assertEqual(self.data["shut"], [True, "false", "1"])
        self.assertEqual(self.data["opened"], [False, "true", ["operator/main-step"]])
        self.assertEqual(self.data["again"], [False, "true"])
        self.assertEqual(self.data["none"], [None, None])

    def test_the_hand_alternates_and_stands_still_under_reduced_motion(self):
        self.assertEqual(self.data["hands"], ["✋", "👋", "✋", "👋"])
        self.assertEqual(self.data["calmHands"], ["✋"] * 4)
        moving = self.data["moving"]
        self.assertEqual((moving["before"], moving["after"]), (["✋"], ["👋"]))
        self.assertGreater(moving["sets"], 0)
        settled, still = self.data["still"]
        self.assertEqual(settled["after"], ["✋"])
        self.assertEqual((still["before"], still["after"]), (["✋"], ["✋"]))
        self.assertEqual(still["sets"], settled["sets"])


class TestNegativeControls(unittest.TestCase):
    def test_a_broken_grouping_column_filter_or_hand_fails_the_checks(self):
        cases = {
            "after": ({"waits.js": ("    if (follows) {", "    if (false) {")}, lambda data: data["parent"]["operator/follow-me"] == "work/follows"),
            "slug": ({"waits.js": ("    if (named.length) {", "    if (false) {")}, lambda data: data["parent"]["operator/work/slug/push"] == "work/slug"),
            "agent": ({"waits.js": ("return worked.length === 1 ? worked[0].task", "return worked.length > 0 ? worked[0].task")}, lambda data: data["parent"]["operator/two-step"] == ""),
            "column": ({"kanban.js": ("    if (row.waiting > 0) {", "    if (false) {")}, lambda data: data["board"]["waits"] == sorted(["work/main", "work/follows", "work/slug", "operator/lonely", "operator/two-step", "operator/ended-agent", "operator/decide"])),
            "filter": ({"waits.js": ("|| Object.values(found.parent).includes(row.task)", "")}, lambda data: "work/main" in data["kept"]),
            "calm": ({"waits.js": ("(calm ? HANDS[0] :", "(calm ? HANDS[1] :")}, lambda data: data["still"][1]["sets"] == data["still"][0]["sets"] and data["calmHands"] == ["✋"] * 4),
        }
        baseline = probed({})
        for name, (changes, holds) in cases.items():
            with self.subTest(name=name):
                self.assertTrue(holds(baseline))
                self.assertFalse(holds(probed(changes)))


class TestNoBlock(unittest.TestCase):
    def test_no_task_view_builds_a_separate_waits_on_operator_block(self):
        texts = {name: path.read_text(encoding="utf-8") for name, path in template_files(TEMPLATES, ".js")}
        self.assertEqual(blocks(texts), [])

    def test_negative_control_the_old_block_render_is_found(self):
        old = '    return h("section", {class: "operator-rows", "aria-label": "Waits on Operator"},\n      h("h3", {class: "group-title"}, "Waits on Operator"));\n'
        source = (TEMPLATES / "page-tasks.js").read_text(encoding="utf-8")
        self.assertEqual(len(blocks({"page-tasks.js": source + old})), 1)
        self.assertEqual(blocks({"page-inbox.js": old}), [])


if __name__ == "__main__":
    unittest.main()
