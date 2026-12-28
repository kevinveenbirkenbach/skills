"""Exercise requirements 145 and 146 in the page modules: OpenProject rows, the status mapping and generated op.<field>: filters, rows by source, the merged board with its switcher and ticks, link detection and collector cards."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from github_support import ALL_ON, Recorded, sampler, write_settings
from hub_support import HUB
from kvb_orchestrator import github, openproject
from openproject_support import SCHEMA, Stub, client, keyring, write_config

TEMPLATES = HUB / "templates"
NOW = 1_800_000_000
PROBE = r"""
const input = JSON.parse(require("fs").readFileSync(0, "utf8"));
const dir = input.dir;
const K = require(`${dir}/kanban.js`);
const G = require(`${dir}/github.js`);
const Q = require(`${dir}/taskquery.js`);
const O = require(`${dir}/openproject.js`);
const B = require(`${dir}/boardsources.js`);
const R = require(`${dir}/boardrules.js`);
const out = {};
const now = input.now;
const task = (id, fields) => ({task: id, kind: "task", status: "queued", ended: false, start: null, end: null, prio: null, wsjf: null, after: [], repo: "", branch: "-", worktree_branch: "", workdir: "-", worktree: "", title: id, open_work: [], roles: {}, ...fields});
const url = (repo, number) => `https://github.com/${repo}/pull/${number}`;
const pr = (repo, number, fields) => G.rowOf({kind: "pr", repo, number, url: url(repo, number), title: `PR ${number}`, author: "dev", ...fields});
const statuses = [{id: 1, name: "New", closed: false, default: true}, {id: 7, name: "In progress", closed: false, default: false}, {id: 9, name: "On hold", closed: false, default: false},
  {id: 11, name: "In review", closed: false, default: false}, {id: 12, name: "Closed", closed: true, default: false}, {id: 13, name: "Specified", closed: false, default: false}];
out.generated = O.mapping(statuses, {});
out.edited = O.mapping(statuses, {"9": "review", "13": "nowhere"});

const keys = (schema) => O.filterKeys(schema).map((entry) => [entry.key, entry.field, entry.custom, entry.values]);
out.keys = keys(input.schema);
out.keysAgain = keys(JSON.parse(JSON.stringify(input.schema)));
out.clash = O.filterKeys({customField1: {name: "Status"}, status: {name: "Status"}, customField2: {name: "!!!"}}).map((entry) => entry.key);
const wpRaw = {id: 123, subject: "Hub login loop", status: {id: 7, name: "In progress"}, project: {id: 1, name: "Hub"}, assignee: {id: 7, name: "Ada"}, start: "2026-11-20", due: "2026-12-05",
  url: "https://op.example.org/work_packages/123", fields: {customField3: ["High"], status: ["In progress"]}, github: [], description: "", boards: [4], lock_version: 3};
const wp = O.rowOf(wpRaw, out.edited);
out.row = {task: wp.task, source: wp.source, kind: wp.kind, column: wp.column, worker: wp.worker, repo: wp.repo, start: wp.start, due: wp.due, ref: wp.ref, ended: wp.ended, boards: wp.boards};
const context = {me: "Operator", viewer: "", now, stale: () => false, running: () => false};
Q.define(O.PREFIX, O.filterKeys(input.schema));
out.registered = Q.registered();
const hits = (text) => [Q.parse(text).errors.map((error) => error.error), Q.matches(Q.parse(text), wp, context)];
out.filter = {risk: hits("op.risk_level:high"), riskLow: hits("op.risk_level:low"), glob: hits("op.status:in*"), notRisk: hits("-op.risk_level:high"), from: hits("from:openproject"), agents: hits("from:agents")};
Q.define(O.PREFIX, O.filterKeys(input.dropped));
out.dropped = {registered: Q.registered(), risk: hits("op.risk_level:high"), mixed: hits("from:openproject op.risk_level:high")};
Q.define(O.PREFIX, O.filterKeys(input.schema));
out.outside = (() => {
  Q.define("op.", [{key: "agent", holds: () => true}, {key: "x.y", holds: () => true}]);
  const found = Q.registered();
  Q.define(O.PREFIX, O.filterKeys(input.schema));
  return found;
})();

const version = O.versionRow({id: 5, name: "Sprint 48", project: 1, start: "2026-11-23", due: "2026-12-06", status: "open", url: ""}, Date.UTC(2026, 10, 30) / 1000);
const artifacts = B.artifactRows({repos: [{name: "skills", branches: [
  {name: "feature/x", state: "dirty", worktrees: [{path: "/r/skills/.worktrees/feature/x", workers: ["Main"], artefacts: [{task: "work/x", ref: "image:hub:1", name: "hub:1", kind: "image", ended: false}]}]},
  {name: "feature/old", state: "merged-clean", worktrees: [{path: "/r/skills/.worktrees/feature/old", workers: [], artefacts: []}]},
  {name: "feature/idea", state: "dirty", worktrees: []},
  {name: "feature/merged", state: "merged-clean", worktrees: []},
]}], tasks: []});
out.artifacts = artifacts.map((row) => [row.task, row.kind, K.flowColumn(row)]);
const typeLanes = (rows) => R.layout([], rows, {now, old: false, lanes: "type", statuses: []}).lanes.map((lane) => lane.id);
const agent = task("work/run", {status: "running", start: now - 60});
const draft = pr("o/r", 1, {draft: true});
out.columns = Object.fromEntries([agent, draft, wp, version, ...artifacts.slice(0, 1)].map((row) => [row.task, [K.sourceOf(row), K.flowColumn(row)]]));
out.legacy = [K.sourceOf({task: "a"}), K.flowColumn(task("work/legacy", {status: "done", ended: true, end: now}))];
out.lanes = Object.fromEntries([agent, draft, wp, version].map((row) => [row.task, [R.laneName(row), typeLanes([row])[0]]]));
out.typeLanes = [typeLanes([agent]), typeLanes([agent, wp, version])];
out.from = Object.fromEntries(["agents", "github", "openproject", "gantt", "artifacts"].map((value) => [value, [agent, draft, wp, version, artifacts[0]].filter((row) => G.fromHolds(value, row)).map((row) => row.task)]));

out.boards = Object.fromEntries([agent, draft, wp, version, artifacts[0]].map((row) => [row.task, B.boardsOf(row)]));
const all = [agent, draft, wp, version, artifacts[0]];
const viewOf = (view, out) => all.filter((row) => B.inView(row, view, new Set(out))).map((row) => row.task);
out.views = {merged: viewOf("merged", []), noBoard: viewOf("merged", ["op:board:4"]), noGithub: viewOf("merged", ["github"]), board: viewOf("op:board:4", ["op:board:4"]), github: viewOf("github", ["github"]), agents: viewOf("agent", [])};
out.choices = B.choices(all, {projects: [{id: 1, name: "Hub"}], boards: [{id: 4, name: "Sprint board"}]}).map((choice) => [choice.id, choice.label]);

const wpRow = (id, fields) => O.rowOf({...wpRaw, id, subject: `WP ${id}`, url: `https://op.example.org/work_packages/${id}`, boards: [], ...fields}, out.edited);
const linkWps = [wpRow(123, {github: [{repo: "o/r", number: 2, url: url("o/r", 2)}]}), wpRow(124, {description: "Fix tracked in o/r#3 and see notes."}), wpRow(125, {}), wpRow(126, {}), wpRow(127, {description: "mail me at x/y#z or o/r#"})];
const linkGh = [pr("o/r", 2, {review_decision: "APPROVED", checks: "SUCCESS"}), pr("o/r", 3, {state: "MERGED"}), pr("o/r", 4, {title: "Fix OP#125 login", draft: true}), pr("o/r", 5, {head: "wp/126-cache"}),
  pr("o/r", 6, {title: "Mentions OP#999 and OP#12x"}), pr("o/r", 7, {head: "feature/wp/1260"})];
const links = B.linksOf(linkWps, linkGh);
out.links = Object.fromEntries([...links].map(([id, tasks]) => [id, [...tasks].sort()]));
const twoMembers = [wpRow(123, {github: [{repo: "o/r", number: 2, url: url("o/r", 2)}, {repo: "o/r", number: 4, url: url("o/r", 4)}, {repo: "o/r", number: 99, url: url("o/r", 99)}]})];
const collected = B.collect(twoMembers, linkGh, true);
out.collector = {column: collected.rows[0].column, own: collected.rows[0].own_column, members: collected.rows[0].members.map((m) => [m.task, m.column, m.present]), held: [...collected.members].sort()};
out.slowest = [B.slowest(["done", "review", "ready"]), B.slowest(["done", "nope"]), B.slowest([])];
out.noDetect = B.collect(linkWps, linkGh, false).rows.filter((row) => row.collector).length;
const groups = {remote: [], github: linkGh, openproject: linkWps, gantt: [version], artifact: []};
const shown = (options) => B.merge(groups, options).map((row) => `${row.task}${row.collector ? "*" : ""}`);
out.merge = {
  hidden: shown({view: "merged", out: new Set(), members: false}), members: shown({view: "merged", out: new Set(), members: true}),
  githubView: shown({view: "github", out: new Set(), members: false}), noDetect: shown({view: "merged", out: new Set(), members: false, detect: false}),
  unticked: shown({view: "merged", out: new Set(["op:project:1"]), members: false}),
};

const ghView = input.github;
const opView = input.openproject;
const seededGh = G.rowsOf(ghView);
const seededOp = O.rowsOf(opView, {}, now);
const seeded = B.collect(seededOp.rows, seededGh, true);
out.seeded = seeded.rows.filter((row) => row.collector).map((row) => ({task: row.task, column: row.column, members: row.members.map((m) => [m.task, m.column, m.present])}));
out.seededColumns = Object.fromEntries(seededGh.map((row) => [row.task, K.flowColumn(row)]));
out.seededBoard = B.merge({remote: [], github: seededGh, openproject: seededOp.rows, gantt: seededOp.versions, artifact: []}, {view: "merged", out: new Set(), members: false}).map((row) => row.task);
out.gantt = O.ganttBars([wp, version, {...wp, task: "OP#9", start: null, due: wp.due}]).map((bar) => [bar.task, bar.start, bar.end, bar.dot]);
out.pick = O.pickCommand({script: "~/s.py", file: "~/c.json"}, "https://op.example.org", {projects: new Set([2, 1]), boards: new Set()});
console.log(JSON.stringify(out));
"""


def probed(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: per template file an (old, new) text swap applied to a copy
            before the probe loads it, for the negative controls.

    Returns:
        What PROBE found over the page modules, the stubbed OpenProject file
        and the recorded GitHub sample, both served by the hub.
    """
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        modules = base / "templates"
        modules.mkdir()
        for name in ("kanban-marks.js", "kanban.js", "cloudboard.js", "boardrules.js", "github.js", "taskquery.js", "openproject.js", "boardsources.js"):
            text = (TEMPLATES / name).read_text(encoding="utf-8")
            old, new = (changes or {}).get(name, ("", ""))
            if old:
                if old not in text:
                    raise AssertionError(f"{name} lost {old!r}")
                text = text.replace(old, new, 1)
            (modules / name).write_text(text, encoding="utf-8")
        gh_folder = base / "github"
        gh_folder.mkdir()
        config = base / "github-sources.json"
        write_settings(config, ALL_ON)
        sampler.sample(gh_folder, config, Recorded(0, ""), NOW)
        op_folder = base / "openproject"
        op_folder.mkdir()
        client.sample(op_folder, write_config(base / "op.json", [1, 2], [4]), keyring, Stub(), NOW)
        schema = client.schema_fields(SCHEMA)
        dropped = {key: value for key, value in schema.items() if key != "customField3"}
        payload = {"dir": str(modules), "now": NOW, "schema": schema, "dropped": dropped, "github": github.served(gh_folder, ""), "openproject": openproject.served(op_folder)}
        done = subprocess.run(["node", "-e", PROBE], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestOpenProjectRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_generated_mapping_maps_every_status_and_an_edit_overrides_it(self):
        self.assertEqual(self.data["generated"], {"1": "open", "7": "running", "9": "queued", "11": "review", "12": "done", "13": "open"})
        self.assertEqual(self.data["edited"], {**self.data["generated"], "9": "review"})

    def test_schema_fields_become_sorted_op_keys_custom_fields_included_the_same_every_time(self):
        keys = [entry[0] for entry in self.data["keys"]]
        self.assertEqual(keys, ["op.assignee", "op.priority", "op.quarter", "op.risk_level", "op.status", "op.subject"])
        self.assertEqual(self.data["keys"], self.data["keysAgain"])
        risk = next(entry for entry in self.data["keys"] if entry[0] == "op.risk_level")
        self.assertEqual(risk, ["op.risk_level", "customField3", True, ["High", "Low"]])
        self.assertEqual(self.data["clash"], ["op.customfield2", "op.status", "op.status_status"])

    def test_a_work_package_becomes_a_row_in_its_mapped_column_with_its_dates(self):
        row = self.data["row"]
        self.assertEqual((row["task"], row["source"], row["kind"], row["column"], row["worker"], row["repo"], row["boards"]), ("OP#123", "openproject", "wp", "running", "Ada", "Hub", [4]))
        self.assertEqual((row["start"], row["due"]), (1795132800, 1796428800))
        self.assertEqual(row["ref"], {"source": "openproject", "id": 123, "lock_version": 3, "project": 1})

    def test_op_keys_filter_by_field_values(self):
        found = self.data["filter"]
        self.assertEqual(found["risk"], [[], True])
        self.assertEqual(found["riskLow"], [[], False])
        self.assertEqual(found["glob"], [[], True])
        self.assertEqual(found["notRisk"], [[], False])
        self.assertEqual((found["from"], found["agents"]), ([[], True], [[], False]))

    def test_negative_control_a_dropped_custom_field_takes_its_key_away(self):
        self.assertNotIn("op.risk_level", self.data["dropped"]["registered"])
        self.assertEqual(self.data["dropped"]["risk"], [[], False])
        errors, _ = self.data["dropped"]["mixed"]
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith("unknown key op.risk_level"))

    def test_the_registry_takes_keys_of_its_prefix_only(self):
        self.assertEqual(self.data["outside"], [])

    def test_gantt_bars_run_from_start_to_the_end_of_the_due_day(self):
        self.assertEqual(self.data["gantt"], [["OP#123", 1795132800, 1796515200, False], ["OP-version#5", 1795392000, 1796601600, False], ["OP#9", 1796428800, 1796515200, True]])

    def test_the_pick_row_lists_the_ticks_in_order(self):
        self.assertEqual(self.data["pick"], "python3 ~/s.py pick --file ~/c.json --url https://op.example.org --projects 1 2")


class TestSources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_every_source_maps_onto_the_shared_columns(self):
        self.assertEqual(self.data["columns"], {
            "work/run": ["agent", "running"], "o/r#1": ["github", "draft"], "OP#123": ["openproject", "running"], "OP-version#5": ["gantt", "running"], "worktree:/r/skills/.worktrees/feature/x": ["artifact", "running"],
        })
        self.assertEqual(self.data["legacy"], ["agent", "done"])

    def test_artifacts_cover_worktrees_open_branches_and_register_artefacts(self):
        self.assertEqual(self.data["artifacts"], [
            ["worktree:/r/skills/.worktrees/feature/x", "worktree", "running"], ["artefact:work/x:image:hub:1", "image", "running"],
            ["worktree:/r/skills/.worktrees/feature/old", "worktree", "done"], ["branch:skills:feature/idea", "branch", "open"],
        ])

    def test_lanes_and_from_values_follow_the_source(self):
        self.assertEqual(self.data["lanes"], {"work/run": ["regular", "agents"], "o/r#1": ["regular", "pr"], "OP#123": ["regular", "openproject"], "OP-version#5": ["regular", "gantt"]})
        self.assertEqual(self.data["typeLanes"], [["agents"], ["agents", "openproject", "gantt"]])
        self.assertEqual(self.data["from"], {"agents": ["work/run"], "github": ["o/r#1"], "openproject": ["OP#123"], "gantt": ["OP-version#5"], "artifacts": ["worktree:/r/skills/.worktrees/feature/x"]})

    def test_the_switcher_and_the_ticks_pick_boards(self):
        views = self.data["views"]
        everything = ["work/run", "o/r#1", "OP#123", "OP-version#5", "worktree:/r/skills/.worktrees/feature/x"]
        self.assertEqual(views["merged"], everything)
        self.assertEqual(views["noBoard"], [task for task in everything if task != "OP#123"])
        self.assertEqual(views["noGithub"], [task for task in everything if task != "o/r#1"])
        self.assertEqual((views["board"], views["github"], views["agents"]), (["OP#123"], ["o/r#1"], ["work/run"]))
        self.assertEqual(self.data["boards"]["OP-version#5"], ["gantt", "op:project:1"])
        self.assertEqual([choice[0] for choice in self.data["choices"]], ["merged", "agent", "remote", "github", "openproject", "gantt", "artifact", "op:board:4", "op:project:1"])
        self.assertEqual(self.data["choices"][-1], ["op:project:1", "Project: Hub"])


class TestCollectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_both_link_rules_find_their_links(self):
        self.assertEqual(self.data["links"], {"123": ["o/r#2"], "124": ["o/r#3"], "125": ["o/r#4"], "126": ["o/r#5"]})

    def test_a_collector_takes_its_slowest_members_column_and_lists_every_member(self):
        found = self.data["collector"]
        self.assertEqual(found["members"], [["o/r#2", "ready", True], ["o/r#4", "draft", True], ["o/r#99", "", False]])
        self.assertEqual((found["column"], found["own"]), ("draft", "running"))
        self.assertEqual(found["held"], ["o/r#2", "o/r#4", "o/r#99"])
        self.assertEqual(self.data["slowest"], ["review", "done", None])

    def test_members_hide_on_the_merged_board_until_show_members_and_stay_in_their_source_view(self):
        merge = self.data["merge"]
        self.assertEqual(merge["hidden"], ["o/r#6", "o/r#7", "OP#123*", "OP#124*", "OP#125*", "OP#126*", "OP#127", "OP-version#5"])
        self.assertEqual(merge["members"], ["o/r#2", "o/r#3", "o/r#4", "o/r#5", "o/r#6", "o/r#7", "OP#123*", "OP#124*", "OP#125*", "OP#126*", "OP#127", "OP-version#5"])
        self.assertEqual(merge["githubView"], ["o/r#2", "o/r#3", "o/r#4", "o/r#5", "o/r#6", "o/r#7"])
        self.assertEqual(merge["unticked"], ["o/r#6", "o/r#7"])

    def test_negative_control_without_link_detection_there_is_no_collector(self):
        self.assertEqual(self.data["noDetect"], 0)
        self.assertEqual(self.data["merge"]["noDetect"], ["o/r#2", "o/r#3", "o/r#4", "o/r#5", "o/r#6", "o/r#7", "OP#123", "OP#124", "OP#125", "OP#126", "OP#127", "OP-version#5"])

    def test_negative_control_a_broken_op_ref_rule_misses_the_title_link(self):
        found = probed({"boardsources.js": ("const OP_REF = /\\bOP#([0-9]{1,9})\\b/g;", "const OP_REF = /\\bNOPE#([0-9]{1,9})\\b/g;")})
        self.assertNotIn("125", found["links"])

    def test_seeded_github_and_openproject_data_produce_the_expected_collectors(self):
        seeded = self.data["seeded"]
        self.assertEqual([entry["task"] for entry in seeded], ["OP#123"])
        members = seeded[0]["members"]
        self.assertEqual([member[0] for member in members], ["infinito-nexus/core#101", "kevinveenbirkenbach/skills#55"])
        self.assertTrue(all(present for _, _, present in members))
        columns = self.data["seededColumns"]
        self.assertEqual([member[1] for member in members], [columns["infinito-nexus/core#101"], columns["kevinveenbirkenbach/skills#55"]])
        flow = ["open", "draft", "review", "changes", "queued", "running", "ready", "done"]
        self.assertEqual(seeded[0]["column"], min((member[1] for member in members), key=flow.index))
        board = self.data["seededBoard"]
        self.assertNotIn("infinito-nexus/core#101", board)
        self.assertNotIn("kevinveenbirkenbach/skills#55", board)
        self.assertIn("OP#123", board)


if __name__ == "__main__":
    unittest.main()
