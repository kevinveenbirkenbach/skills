from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
FILES = ["branchlights.js", "ancestry.js", "glossary.js", "page-cleanup.js", "page-ancestry.js", "page-tree.js"]
REPO = "/r/inventory"
ACTIONS = ["commit", "merge", "push", "pr"]
BRANCHES = ["master", "upgrade/v16", "feature/xwiki-auth-oidc", "feature/gone"]
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const files = JSON.parse(process.argv[1]);
const data = JSON.parse(process.argv[2]);
class El {
  constructor(tag, attrs, kids) {
    Object.assign(this, {tag, attrs, kids, on: {}});
    this.style = {setProperty: () => null};
  }
  get cls() { return String(this.attrs.class || "").split(/\s+/).filter(Boolean); }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  text() { return this.kids.map((kid) => (kid instanceof El ? kid.text() : String(kid))).join(""); }
  addEventListener(name, run) { this.on[name] = run; }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const named = (label, hint) => ({title: hint || label, "aria-label": label});
const context = vm.createContext({
  h, s: h, named, icon: (name) => h("svg", {"data-icon": name}), revealed: (text) => String(text), revealedLines: (text) => String(text), artifactRef: (id) => id,
  iconBtn: (name, label) => h("button", {"aria-label": label}), counter: (value) => h("span", {class: "count"}, String(value)), pill: (words) => h("span", {class: "pill"}, words),
  status: (value) => value, copyButton: () => h("button", {class: "copy"}), flowLine: () => null, agentLink: (name) => h("a", {}, name), WORK_CHIPS: {}, ARTEFACT_ICONS: {},
  deleteDialog: () => null, whyOff: () => ({root: null, set: () => null}), toast: () => null, sendJson: () => null, fail: () => [],
  RepoLinks: {ordered: (repos) => repos.map((repo) => ({repo, depth: 0, fork: null}))}, tree: {data, open: new Set()}, document: {addEventListener: () => null},
});
vm.runInContext(`${files.map((file) => fs.readFileSync(file, "utf8")).join("\n")}
globalThis.probe = {treeCards};`, context);
const [card] = context.probe.treeCards("", true, "repos").nodes;
const rows = card.all().filter((node) => node.cls.includes("branch-row"));
console.log(JSON.stringify({
  graph: card.all().filter((node) => node.cls.includes("ancestry") || node.cls.includes("ancestry-frame")).length,
  rows: rows.map((row) => {
    const head = row.kids.find((kid) => kid.cls.includes("branch-name"));
    const lights = head.kids.find((kid) => kid.cls.includes("lights")) || null;
    return {
      name: head.kids.find((kid) => kid.tag === "strong").text(),
      first: head.kids[0] === lights,
      lights: lights ? lights.all().filter((node) => node.cls.includes("light")).map((node) => [node.attrs["data-light"], node.attrs["data-tone"]]) : [],
      chips: row.all().filter((node) => node.cls.includes("gate-mark")).map((node) => [node.attrs["data-action"], node.attrs["data-level"], node.cls.includes("inherited"), node.cls.includes("pending"), node.attrs["data-source"], Boolean(node.attrs["aria-label"] && node.attrs.title)]),
      worktrees: row.kids.filter((kid) => kid instanceof El && kid.cls.includes("wt")).map((wt) => {
        const sub = wt.kids.find((kid) => kid.cls.includes("wt-head"));
        const first = sub.kids[0];
        return {
          path: sub.kids.find((kid) => kid.tag === "code").text(), first: first.cls.includes("lights"),
          lights: wt.all().filter((node) => node.cls.includes("light")).map((node) => [node.attrs["data-light"], node.attrs["data-tone"]]),
        };
      }),
    };
  }),
}));
"""


def branch(name: str, **extra: object) -> dict:
    return {"name": name, "head": "0123456789abcdef0123", "upstream": f"origin/{name}", "ahead": 0, "behind": 0, "gone": False, "state": "unmerged", "worktrees": [], **extra}


def worktree(path: str, state: str, staged: int) -> dict:
    return {"path": path, "head": "fedcba9876543210fedc", "workers": [], "open_work": [], "state": state, "staged": staged, "unstaged": 0, "untracked": 0, "artefacts": [], "flow": None, "review": None, "branch": None}


DATA = {
    "delete_ready": True, "cleanups": [], "tasks": [],
    "repos": [{"name": "example.org/me/inventory", "path": REPO, "detached": [worktree("/w/inventory-bisect", "changed", 2)], "branches": [
        branch("master", state="protected", upstream_merged=True, worktrees=[worktree("/w/inventory", "clean", 0)]),
        branch("upgrade/v16", ahead=2, upstream_merged=False),
        branch("feature/xwiki-auth-oidc", upstream=None, worktrees=[worktree("/w/inventory-xwiki", "changed", 1), worktree("/w/inventory-xwiki-notes", "changed", 0), worktree("/w/inventory-xwiki-clean", "clean", 0)]),
        branch("feature/gone", gone=True, worktrees=[worktree("/w/inventory-gone", "clean", 0)]),
    ]}],
    "gates": {REPO: {
        "master": {"resolved": {"commit": {"level": "test", "source": "master"}}, "rules": {"commit": "test"}, "parents": []},
        "feature/xwiki-auth-oidc": {"resolved": {"commit": {"level": "test", "source": "master"}}, "rules": {}, "parents": [{"parent": "master", "source": "derived"}]},
    }},
}


@unittest.skipUnless(shutil.which("node"), "no node")
class TestBranchRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, json.dumps([str(TEMPLATES / name) for name in FILES]), json.dumps(DATA)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.found = json.loads(done.stdout)
        cls.rows = {row["name"]: row for row in cls.found["rows"]}

    def test_every_branch_row_starts_with_its_four_lights_read_from_its_own_branch(self):
        self.assertEqual(list(self.rows), [*BRANCHES, "detached HEAD"])
        self.assertTrue(all(self.rows[name]["first"] for name in BRANCHES), self.rows)
        self.assertEqual({name: row["lights"] for name, row in self.rows.items()}, {
            "master": [["tree", "ok"], ["merge", "neutral"], ["remote", "ok"], ["upstream", "ok"]],
            "upgrade/v16": [["tree", "neutral"], ["merge", "bad"], ["remote", "warn"], ["upstream", "bad"]],
            "feature/xwiki-auth-oidc": [["tree", "bad"], ["merge", "bad"], ["remote", "bad"], ["upstream", "neutral"]],
            "feature/gone": [["tree", "ok"], ["merge", "bad"], ["remote", "bad"], ["upstream", "neutral"]],
            "detached HEAD": [],
        })

    def test_a_branch_with_an_own_rule_shows_it_solid_and_the_unset_actions_at_none(self):
        chips = self.rows["master"]["chips"]
        self.assertEqual(chips, [["commit", "test", False, False, "master", True], *[[action, "none", True, False, "", True] for action in ACTIONS[1:]]])

    def test_a_branch_without_any_rule_keeps_one_none_chip_per_action_so_a_rule_can_still_be_set(self):
        chips = self.rows["upgrade/v16"]["chips"]
        self.assertEqual(chips, [[action, "none", True, False, "", True] for action in ACTIONS])

    def test_an_inherited_level_shows_faint_with_the_branch_it_comes_from(self):
        chips = self.rows["feature/xwiki-auth-oidc"]["chips"]
        self.assertEqual(chips[0], ["commit", "test", True, False, "master", True])

    def test_the_repository_card_draws_no_branch_graph(self):
        self.assertEqual(self.found["graph"], 0)

    def test_every_worktree_sub_row_starts_with_its_own_tree_light_not_its_branchs(self):
        self.assertEqual({name: row["worktrees"] for name, row in self.rows.items()}, {
            "master": [{"path": "/w/inventory", "first": True, "lights": [["tree", "ok"]]}],
            "upgrade/v16": [],
            "feature/xwiki-auth-oidc": [
                {"path": "/w/inventory-xwiki", "first": True, "lights": [["tree", "bad"]]},
                {"path": "/w/inventory-xwiki-notes", "first": True, "lights": [["tree", "warn"]]},
                {"path": "/w/inventory-xwiki-clean", "first": True, "lights": [["tree", "ok"]]},
            ],
            "feature/gone": [{"path": "/w/inventory-gone", "first": True, "lights": [["tree", "ok"]]}],
            "detached HEAD": [{"path": "/w/inventory-bisect", "first": True, "lights": [["tree", "bad"]]}],
        })


if __name__ == "__main__":
    unittest.main()
