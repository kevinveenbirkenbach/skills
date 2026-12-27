from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PROBE = """
const fs = require("fs");
const vm = require("vm");
const [linksFile, filterFile, treeFile, listsFile, lightsFile] = process.argv.slice(1);
const read = (file) => fs.readFileSync(file, "utf8");
const NOW = 1800000000;
const DAY = 86400;
const branch = (name, extra) => ({name, head: "0123456789abcdef", upstream: `origin/${name}`, ahead: 0, behind: 0, gone: false, state: "unmerged", merged_by: null, events: [], worktrees: [], ...extra});
const wt = (path, extra) => ({path, head: "fedcba9876543210", workers: [], tasks: [], open_work: [], state: "clean", staged: 0, unstaged: 0, untracked: 0, artefacts: [], flow: null, review: null, ...extra});
const data = {delete_ready: true, cleanups: [], tasks: [], repos: [
  {name: "github.com/me/web", path: "/r/web", remotes: {origin: "https://github.com/me/web.git"}, detached: [wt("/w/web/loose", {state: "changed", workers: ["Store"]})], branches: [
    branch("main", {state: "protected", behind: 2, events: [{ts: NOW - 3600}], worktrees: [wt("/w/web/main", {review: {status: "approved", gate: "pass", title: "main"}})]}),
    branch("topic/zeta", {ahead: 3, events: [{ts: NOW - 3 * DAY}], worktrees: [wt("/w/web/zeta", {state: "changed", staged: 1, workers: ["Skills"], tasks: ["t1"], open_work: ["dirty", "task"],
      artefacts: [{task: "t1", ref: "image:web:zeta", kind: "image", name: "web:zeta", ended: false}, {task: "t1", ref: "volume:web_data", kind: "volume", name: "web_data", ended: false}],
      review: {status: "pending", gate: "fail", title: "zeta"}})]}),
    branch("done", {state: "merged-clean", merged_by: "ancestor"}),
  ]},
  {name: "git.example.org/you/notes", path: "/r/notes", remotes: {origin: "git@git.example.org:you/notes.git", upstream: "https://github.com/me/web.git"}, detached: [], branches: [
    branch("master", {gone: true, events: [{ts: NOW - 40 * DAY}], worktrees: [wt("/w/notes/master", {workers: ["Store"], tasks: ["t2"], artefacts: [{task: "t2", ref: "cache:pip", kind: "cache", name: "pip", ended: false}]})]}),
  ]},
  {name: "lab.local/team/tool", path: "/r/tool", remote: "/srv/git/tool.git", detached: [], branches: [branch("feature")]},
]};
const context = {now: NOW, sessions: {Skills: ["aaaa1111bbbb"], Store: ["cccc2222dddd", "eeee3333ffff"]}};
const flowContext = {...context, flows: [{id: "flow:1", repo: "/r/web", red: true}, {id: "flow:2", repo: "/r/notes", red: false}]};
const box = vm.createContext({});
vm.runInContext(`${read(linksFile)}\\n${read(filterFile)}\\nglobalThis.ArtFilter = ArtFilter;`, box);
const F = box.ArtFilter;
const plain = (value) => JSON.parse(JSON.stringify(value));
const countsOf = (type, ctx) => Object.fromEntries(F.categories(data, type, {}, ctx).flatMap((cat) => cat.groups).map((group) => [group.key, Object.fromEntries(group.options.map((option) => [option.value, option.count]))]));
const offsOf = (type, ctx) => Object.fromEntries(F.categories(data, type, {}, ctx).map((cat) => [cat.id, {off: cat.off, options: Object.fromEntries(cat.groups.flatMap((group) => group.options.filter((option) => option.off).map((option) => [`${group.key}:${option.value}`, option.off])))}]));
const kept = (type, filter, ctx = context, test = F.matches) => F.rows(data, type, ctx).filter((row) => test(row, F.clean(filter), type, ctx)).map((row) => row.id);
const ignoring = (key) => (row, filter, type, ctx) => F.matches(row, {...filter, [key]: []}, type, ctx);
const PICKS = {
  repo: ["github.com/me/web"], owner: ["you"], forge: ["lab.local"], fork: ["fork"], state: ["dirty"], worker: ["Store"], task: ["t1"], session: ["aaaa1111bbbb"], age: ["week"], kind: ["cache"],
};
const TYPES = ["repos", "branches", "worktrees"];
const picks = Object.fromEntries(Object.entries(PICKS).map(([key, values]) => [key, Object.fromEntries(TYPES.map((type) => [type, {real: kept(type, {[key]: values}), ignored: kept(type, {[key]: values}, context, ignoring(key))}]))]));
const page = vm.createContext({
  h: (tag, attrs, ...kids) => ({tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false), style: {setProperty: () => null}, addEventListener: () => null}),
  icon: () => "", named: (label) => ({"aria-label": label}), counter: (value) => String(value), emptyState: (title) => ({tag: "empty", attrs: {"data-title": title}, kids: []}),
  artifactRef: (id) => id, lightCell: () => "", gateChips: () => "", commandChip: (value) => value, flowLine: () => null, copyButton: () => "",
  agentLink: (name) => name, status: (value) => value, pill: (words) => words, WORK_CHIPS: {}, ARTEFACT_ICONS: {}, iconBtn: () => "",
  whyOff: () => ({root: null, set: () => null}), toast: () => null, sendJson: () => null, deleteDialog: () => null,
  ART_LISTS: [["repos", "Repos", "bi-git"], ["branches", "Branches", "bi-diagram-2"], ["worktrees", "Worktrees", "bi-folder2-open"]],
  tree: {data, open: new Set()},
});
vm.runInContext(`${[linksFile, lightsFile, listsFile, treeFile].map(read).join("\\n")}\\nglobalThis.probe = {treeCards};`, page);
const items = (node) => (node && typeof node === "object" ? [node.attrs && node.attrs["data-item"], ...(node.kids || []).flatMap(items)] : []).filter((item) => /^artifact:(wt|branch|repo):/.test(item || ""));
const listed = (q, kind, filter) => {
  const only = filter ? new Set(F.passing(data, filter, context)) : null;
  return items({kids: page.probe.treeCards(q, true, kind, only).nodes});
};
console.log(JSON.stringify({
  counts: Object.fromEntries([...TYPES.map((type) => [type, countsOf(type, context)]), ["flows", countsOf("flows", flowContext)]]),
  offs: {worktrees: offsOf("worktrees", context), flows: offsOf("flows", flowContext), withFlows: offsOf("worktrees", flowContext)},
  labels: F.categories(data, "worktrees", {}, context)[2].groups[2].options.map((option) => option.label),
  picks,
  held: Object.fromEntries(TYPES.map((type) => [type, kept(type, {state: ["dirty"], worker: ["Skills"]})])),
  anyOf: kept("worktrees", {state: ["dirty", "gone"]}),
  flows: {red: kept("flows", {state: ["flow-red"]}, flowContext), held: kept("flows", {state: ["flow-red"], worker: ["Skills"]}, flowContext)},
  active: {worktrees: F.active({state: ["dirty"], worker: ["Skills"], fork: ["fork"]}, "worktrees", context), redOnTrees: F.active({state: ["flow-red"]}, "worktrees", flowContext),
    redOnFlows: F.active({state: ["flow-red"], worker: ["Skills"]}, "flows", flowContext)},
  tabs: Object.fromEntries(F.categories(data, "branches", {state: ["dirty"], worker: ["Skills"], age: ["day", "week"]}, context).map((cat) => [cat.id, cat.count])),
  clean: [F.clean({state: ["dirty", "bogus", "dirty"], repo: ["", 7, "x".repeat(301), "ok"], nope: ["x"]}), F.clean(null), F.clean(["state"]), F.clean("text")],
  toggled: (() => {
    const start = {state: ["dirty"]};
    const on = F.toggled(start, "worker", "Skills", true);
    const off = F.toggled(on, "state", "dirty", false);
    return {start, on: plain(on), off: plain(off)};
  })(),
  passing: [...F.passing(data, {state: ["dirty"]}, context)].sort(),
  lists: {
    filterOnly: listed("", "worktrees", {state: ["gone"]}),
    textOnly: listed("zeta", "worktrees", null),
    both: listed("zeta", "worktrees", {state: ["gone"]}),
    bothMatch: listed("notes", "worktrees", {state: ["gone"]}),
    branches: listed("", "branches", {state: ["dirty"], worker: ["Skills"]}),
    repos: listed("", "repos", {state: ["dirty"]}),
    reposAll: listed("", "repos", null),
  },
}));
"""
KEPT = {
    "repo": {"repos": ["repo:/r/web"], "branches": ["branch:/r/web\u0000main", "branch:/r/web\u0000topic/zeta", "branch:/r/web\u0000done"], "worktrees": ["wt:/w/web/main", "wt:/w/web/zeta"]},
    "owner": {"repos": ["repo:/r/notes"], "branches": ["branch:/r/notes\u0000master"], "worktrees": ["wt:/w/notes/master"]},
    "forge": {"repos": ["repo:/r/tool"], "branches": ["branch:/r/tool\u0000feature"], "worktrees": []},
    "fork": {"repos": ["repo:/r/notes"], "branches": ["branch:/r/notes\u0000master"], "worktrees": ["wt:/w/notes/master"]},
    "state": {"repos": ["repo:/r/web"], "branches": ["branch:/r/web\u0000topic/zeta"], "worktrees": ["wt:/w/web/zeta"]},
    "worker": {"repos": ["repo:/r/web", "repo:/r/notes"], "branches": ["branch:/r/notes\u0000master"], "worktrees": ["wt:/w/notes/master"]},
    "task": {"repos": ["repo:/r/web"], "branches": ["branch:/r/web\u0000topic/zeta"], "worktrees": ["wt:/w/web/zeta"]},
    "session": {"repos": ["repo:/r/web"], "branches": ["branch:/r/web\u0000topic/zeta"], "worktrees": ["wt:/w/web/zeta"]},
    "age": {"repos": [], "branches": ["branch:/r/web\u0000topic/zeta"], "worktrees": ["wt:/w/web/zeta"]},
    "kind": {"repos": ["repo:/r/notes"], "branches": ["branch:/r/notes\u0000master"], "worktrees": ["wt:/w/notes/master"]},
}
TOTALS = {"repos": 3, "branches": 5, "worktrees": 3}


@unittest.skipUnless(shutil.which("node"), "no node")
class TestArtFilter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = [str(TEMPLATES / name) for name in ("repolinks.js", "artfilter.js", "page-tree.js", "artlists.js", "branchlights.js")]
        done = subprocess.run(["node", "-e", PROBE, *files], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.found = json.loads(done.stdout)

    def test_each_category_keeps_exactly_the_rows_carrying_its_option_in_every_type(self):
        for key, types in KEPT.items():
            for kind, ids in types.items():
                with self.subTest(key=key, type=kind):
                    self.assertEqual(self.found["picks"][key][kind]["real"], ids)

    def test_negative_control_a_predicate_ignoring_its_option_keeps_every_row_so_each_pick_narrows(self):
        for key, types in KEPT.items():
            for kind in types:
                with self.subTest(key=key, type=kind):
                    ignored = self.found["picks"][key][kind]["ignored"]
                    self.assertEqual(len(ignored), TOTALS[kind])
                    self.assertNotEqual(ignored, self.found["picks"][key][kind]["real"])

    def test_counts_per_option_follow_the_active_type(self):
        counts = self.found["counts"]
        self.assertEqual({kind: counts[kind]["state"]["dirty"] for kind in TOTALS}, {"repos": 1, "branches": 1, "worktrees": 1})
        self.assertEqual({kind: counts[kind]["state"]["merged"] for kind in TOTALS}, {"repos": 1, "branches": 1, "worktrees": 0})
        self.assertEqual({kind: counts[kind]["state"]["behind"] for kind in TOTALS}, {"repos": 1, "branches": 1, "worktrees": 1})
        self.assertEqual({kind: counts[kind]["state"]["gate-green"] for kind in TOTALS}, {"repos": 1, "branches": 1, "worktrees": 1})
        self.assertEqual({kind: counts[kind]["worker"]["Store"] for kind in TOTALS}, {"repos": 2, "branches": 1, "worktrees": 1})
        self.assertEqual({kind: counts[kind]["forge"]["github.com"] for kind in TOTALS}, {"repos": 1, "branches": 3, "worktrees": 2})
        self.assertEqual({kind: counts[kind]["fork"]["source"] for kind in TOTALS}, {"repos": 2, "branches": 4, "worktrees": 2})
        self.assertEqual(counts["branches"]["age"], {"day": 1, "week": 1, "month": 0, "older": 1})
        self.assertEqual(counts["repos"]["age"], {"day": 1, "week": 0, "month": 0, "older": 1})
        self.assertEqual(counts["worktrees"]["kind"], {"cache": 1, "image": 1, "volume": 1})
        self.assertEqual(counts["flows"]["state"]["flow-red"], 1)
        self.assertEqual(counts["flows"]["repo"], {"git.example.org/you/notes": 1, "github.com/me/web": 1})

    def test_options_without_data_or_for_another_type_grey_out_with_a_reason_and_no_count(self):
        offs = self.found["offs"]["worktrees"]
        self.assertEqual([cat["off"] for cat in offs.values()], ["", "", "", ""])
        self.assertIn("none are read yet", offs["state"]["options"]["state:flow-red"])
        self.assertIn("no size per worktree", offs["age"]["options"]["size:size"])
        self.assertIsNone(self.found["counts"]["worktrees"]["state"]["flow-red"])
        self.assertIsNone(self.found["counts"]["worktrees"]["size"]["size"])
        self.assertIn("Flow type only", self.found["offs"]["withFlows"]["state"]["options"]["state:flow-red"])

    def test_on_the_flow_type_agent_and_age_grey_out_and_only_flow_edge_red_narrows(self):
        offs = self.found["offs"]["flows"]
        self.assertEqual((offs["forge"]["off"], offs["state"]["off"]), ("", ""))
        self.assertIn("does not apply to flow edges", offs["agent"]["off"])
        self.assertIn("does not apply to flow edges", offs["age"]["off"])
        self.assertIn("not to flow edges", offs["state"]["options"]["state:dirty"])
        self.assertEqual(self.found["flows"], {"red": ["flow:1"], "held": ["flow:1"]})

    def test_a_filter_set_under_worktrees_holds_under_branches_and_repos(self):
        self.assertEqual(self.found["held"], {"repos": ["repo:/r/web"], "branches": ["branch:/r/web\u0000topic/zeta"], "worktrees": ["wt:/w/web/zeta"]})
        self.assertEqual(self.found["tabs"], {"forge": 0, "state": 1, "agent": 1, "age": 2})

    def test_options_of_one_key_combine_with_or_keys_with_and(self):
        self.assertEqual(self.found["anyOf"], ["wt:/w/web/zeta", "wt:/w/notes/master"])

    def test_the_badge_counts_only_picks_that_narrow_the_active_type(self):
        self.assertEqual(self.found["active"], {"worktrees": 3, "redOnTrees": 0, "redOnFlows": 1})

    def test_session_options_name_their_agent(self):
        self.assertEqual(self.found["labels"], ["Skills · aaaa1111", "Store · cccc2222", "Store · eeee3333"])

    def test_clean_keeps_only_known_keys_and_valid_values_and_toggled_copies(self):
        self.assertEqual(self.found["clean"], [{"repo": ["ok"], "state": ["dirty"]}, {}, {}, {}])
        toggled = self.found["toggled"]
        self.assertEqual(toggled["start"], {"state": ["dirty"]})
        self.assertEqual(toggled["on"], {"state": ["dirty"], "worker": ["Skills"]})
        self.assertEqual(toggled["off"], {"worker": ["Skills"]})

    def test_passing_tests_detached_worktrees_as_worktrees(self):
        self.assertEqual(self.found["passing"], ["branch:/r/web\u0000topic/zeta", "repo:/r/web", "wt:/w/web/loose", "wt:/w/web/zeta"])

    def test_the_list_shows_what_the_filter_and_the_text_search_both_keep(self):
        lists = self.found["lists"]
        self.assertEqual(lists["filterOnly"], ["artifact:wt:/w/notes/master"])
        self.assertEqual(lists["textOnly"], ["artifact:wt:/w/web/zeta"])
        self.assertEqual(lists["both"], [])
        self.assertEqual(lists["bothMatch"], ["artifact:wt:/w/notes/master"])
        self.assertEqual(lists["branches"], ["artifact:branch:/r/web\u0000topic/zeta"])
        self.assertEqual([item for item in lists["repos"] if item.startswith("artifact:repo:")], ["artifact:repo:/r/web"])
        self.assertNotIn("artifact:branch:/r/web\u0000main", lists["repos"])
        self.assertIn("artifact:wt:/w/web/loose", lists["repos"])
        self.assertEqual(len([item for item in lists["reposAll"] if item.startswith("artifact:repo:")]), 3)


if __name__ == "__main__":
    unittest.main()
