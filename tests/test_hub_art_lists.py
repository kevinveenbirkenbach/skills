from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
ROWS = [
    {"repo": "github.com/me/web", "key": "/w/web/zeta", "tone": "ok"},
    {"repo": "git.example.org/me/notes", "key": "/w/notes/b", "tone": "warn"},
    {"repo": "github.com/me/web", "key": "/w/web/beta", "tone": "bad"},
    {"repo": "github.com/me/web", "key": "/w/web/alpha", "tone": "neutral"},
    {"repo": "git.example.org/me/notes", "key": "/w/notes/a", "tone": "mystery"},
    {"repo": "github.com/me/web", "key": "/w/web/gamma", "tone": "bad"},
]
SORT_PROBE = """
const lists = require(process.argv[1]);
const lights = require(process.argv[2]);
const rows = JSON.parse(process.argv[3]);
const before = JSON.stringify(rows);
const groups = lists.grouped(rows, lights.RANK);
console.log(JSON.stringify({
  groups: groups.map((group) => [group.repo, group.rows.map((row) => row.key)]),
  untouched: JSON.stringify(rows) === before,
  byPath: [...rows].sort((a, b) => (a.key < b.key ? -1 : 1)).filter((row) => row.repo === "github.com/me/web").map((row) => row.key),
}));
"""
DOM_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [treeFile, listsFile, lightsFile] = process.argv.slice(1);
class El {
  constructor(tag, attrs, kids) { this.tag = tag; this.attrs = attrs; this.kids = kids; }
  get cls() { return String(this.attrs.class || "").split(/\\s+/); }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  text() { return this.kids.map((kid) => (kid instanceof El ? kid.text() : String(kid))).join(""); }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const branch = (name, extra) => ({name, head: "0123456789abcdef", upstream: `origin/${name}`, ahead: 0, behind: 0, gone: false, state: "unmerged", worktrees: [], ...extra});
const wt = (path, extra) => ({path, head: "fedcba9876543210", workers: [], open_work: [], state: "clean", staged: 0, unstaged: 0, untracked: 0, artefacts: [], flow: null, review: null, ...extra});
const data = {delete_ready: true, cleanups: [], repos: [
  {name: "github.com/me/web", path: "/r/web", detached: [], branches: [
    branch("main", {state: "protected", upstream_merged: true, worktrees: [wt("/w/web/main")]}),
    branch("topic/zeta", {worktrees: [wt("/w/web/zeta", {state: "changed", staged: 1, unstaged: 0, untracked: 0, workers: ["Skills"],
      artefacts: [{task: "t1", ref: "image:web:zeta", kind: "image", name: "web:zeta", ended: false}, {task: "t1", ref: "volume:web_data", kind: "volume", name: "web_data", ended: true}]})]}),
  ]},
  {name: "git.example.org/me/notes", path: "/r/notes", detached: [], branches: [branch("master", {state: "merged-clean", merged_by: "ancestor", upstream_merged: true, worktrees: [wt("/w/notes/master")]})]},
]};
const context = vm.createContext({
  h, icon: () => "", named: (label) => ({"aria-label": label}), counter: (value) => String(value), emptyState: (title) => h("div", {"data-title": title}),
  artifactRef: (id) => id, lightCell: (light) => h("span", {class: "light", "data-tone": light.tone}), gateChips: () => h("span", {class: "gates"}),
  commandChip: (value, cls) => h("code", {class: `cmd-chip ${cls}`}, value), flowLine: () => null, copyButton: () => h("button", {class: "copy"}),
  agentLink: (name) => h("a", {}, name), status: (value) => value, pill: (words) => words, WORK_CHIPS: {}, ARTEFACT_ICONS: {}, iconBtn: () => h("button", {}),
  whyOff: () => ({root: null, set: () => null}), toast: () => null, sendJson: () => null, deleteDialog: () => null,
  ART_LISTS: [["repos", "Repos", "bi-git"], ["branches", "Branches", "bi-diagram-2"], ["worktrees", "Worktrees", "bi-folder2-open"]],
  RepoLinks: {ordered: (repos) => repos.map((repo) => ({repo, depth: 0, fork: null}))}, tree: {data},
});
vm.runInContext(`${[lightsFile, listsFile, treeFile].map((file) => fs.readFileSync(file, "utf8")).join("\\n")}
globalThis.probe = {treeCards};`, context);
const read = (kind) => {
  const [card] = context.probe.treeCards("", true, kind).nodes;
  const groups = card.all().filter((node) => node.cls.includes("art-group"));
  return {
    card: card.cls,
    groups: groups.map((group) => {
      const lines = group.all().filter((node) => node.cls.includes("art-line"));
      return {
        repo: group.attrs["data-repo"],
        labels: group.all().filter((node) => node.cls.includes("art-group-label")).map((node) => node.text()),
        lines: lines.map((line) => ({
          item: line.attrs["data-item"],
          cells: line.kids.filter((kid) => kid.cls.includes("art-cell")).map((kid) => kid.cls[1]),
          ref: line.kids.find((kid) => kid.cls.includes("art-ref")).text(),
          path: line.kids.find((kid) => kid.cls.includes("art-path")).all().map((node) => node.cls.join(" ")),
          sub: line.kids.filter((kid) => kid.cls.includes("art-sub")).map((kid) => kid.all().filter((node) => node.cls.includes("leaf")).length),
        })),
      };
    }),
  };
};
console.log(JSON.stringify({worktrees: read("worktrees"), branches: read("branches")}));
"""
COLUMNS = ["art-light", "art-ref", "art-counters", "art-path", "art-commit", "art-owner", "art-actions"]


def node(probe: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", probe, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def repeats_repo(found: dict) -> list[str]:
    return [line["item"] for group in found["groups"] for line in group["lines"] if group["repo"] in line["ref"]]


@unittest.skipUnless(shutil.which("node"), "no node")
class TestGrouped(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node(SORT_PROBE, str(TEMPLATES / "artlists.js"), str(TEMPLATES / "branchlights.js"), json.dumps(ROWS))

    def test_groups_follow_the_repository_name_and_rows_the_worst_light_then_the_path(self):
        self.assertEqual(self.found["groups"], [
            ["git.example.org/me/notes", ["/w/notes/b", "/w/notes/a"]],
            ["github.com/me/web", ["/w/web/beta", "/w/web/gamma", "/w/web/alpha", "/w/web/zeta"]],
        ])

    def test_the_input_rows_stay_untouched(self):
        self.assertTrue(self.found["untouched"])

    def test_negative_control_a_path_only_sort_differs_so_the_order_comes_from_the_lights(self):
        self.assertEqual(self.found["byPath"], ["/w/web/alpha", "/w/web/beta", "/w/web/gamma", "/w/web/zeta"])
        self.assertNotEqual(self.found["byPath"], self.found["groups"][1][1])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestFlatLists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node(DOM_PROBE, str(TEMPLATES / "page-tree.js"), str(TEMPLATES / "artlists.js"), str(TEMPLATES / "branchlights.js"))

    def test_each_list_groups_under_one_label_per_repository(self):
        for kind in ("worktrees", "branches"):
            with self.subTest(kind=kind):
                found = self.found[kind]
                self.assertIn(f"art-{kind}", found["card"])
                self.assertEqual([group["repo"] for group in found["groups"]], ["git.example.org/me/notes", "github.com/me/web"])
                self.assertEqual([len(group["labels"]) for group in found["groups"]], [1, 1])
                self.assertTrue(all(group["labels"][0].startswith(group["repo"]) for group in found["groups"]), found)

    def test_every_line_lays_out_the_same_seven_columns_and_no_line_repeats_its_repository(self):
        for kind in ("worktrees", "branches"):
            with self.subTest(kind=kind):
                lines = [line for group in self.found[kind]["groups"] for line in group["lines"]]
                self.assertEqual({tuple(line["cells"]) for line in lines}, {tuple(COLUMNS)})
                self.assertEqual(repeats_repo(self.found[kind]), [])

    def test_worktrees_sort_worst_light_first_show_the_path_as_a_chip_and_indent_their_artefacts(self):
        web = self.found["worktrees"]["groups"][1]["lines"]
        self.assertEqual([line["item"] for line in web], ["artifact:wt:/w/web/zeta", "artifact:wt:/w/web/main"])
        self.assertEqual([line["ref"] for line in web], ["topic/zeta", "main"])
        self.assertIn("cmd-chip art-path", web[0]["path"])
        self.assertEqual([line["sub"] for line in web], [[2], []])

    def test_branches_sort_worst_light_first_then_the_name(self):
        web = self.found["branches"]["groups"][1]["lines"]
        self.assertEqual([line["ref"] for line in web], ["topic/zeta", "main"])

    def test_negative_control_a_row_that_names_its_repository_is_found(self):
        found = json.loads(json.dumps(self.found["branches"]))
        found["groups"][0]["lines"][0]["ref"] = f"{found['groups'][0]['repo']} · master"
        self.assertEqual(repeats_repo(found), [found["groups"][0]["lines"][0]["item"]])


if __name__ == "__main__":
    unittest.main()
