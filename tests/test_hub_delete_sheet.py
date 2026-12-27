from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB, signing

TEMPLATES = HUB / "templates"
SHEET_SOURCES = ("branchlights.js", "signitems.js", "page-tree.js", "page-cleanup.js")
COLOURS = [("feature/green", "green"), ("feature/yellow", "yellow"), ("feature/red", "red"), ("feature/unknown", "unknown"), ("feature/malformed", "malformed")]
SHEET_CONTEXT = """
const fs = require("fs");
const vm = require("vm");
const [shown, clicked, ...sources] = process.argv.slice(1);
const h = (tag, attrs, ...kids) => {
  const node = {tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false), listeners: {}, disabled: false};
  node.addEventListener = (type, run) => {
    node.listeners[type] = run;
  };
  node.replaceChildren = (...kids) => {
    node.kids = kids.flat(Infinity);
  };
  return node;
};
const named = (label, hint) => ({title: hint || label, "aria-label": label});
const nodes = (root) => (root && typeof root === "object" ? [root, ...root.kids.flatMap(nodes)] : []);
const text = (root) => (typeof root === "string" ? root : root && typeof root === "object" ? root.kids.map(text).join("") : "");
const sheets = [];
const signed = [];
const context = {
  tree: {data: JSON.parse(fs.readFileSync(shown, "utf8"))},
  h, named,
  icon: (name) => h("svg", {"data-icon": name}),
  pill: (label, tone) => h("span", {class: "pill", "data-tone": tone}, label),
  counter: (value) => h("span", {class: "count"}, String(value)),
  revealed: (value) => String(value),
  iconBtn: (name, label, cls, run, hint) => h("button", {type: "button", class: cls, ...named(label, hint), on: {click: run}}, h("svg", {"data-icon": name})),
  btn: (label, cls, run) => h("button", {type: "button", class: cls, on: {click: run}}, label),
  whyOff: (button) => ({root: h("span", {class: "why-off"}, button), set: (why) => {
    button.disabled = Boolean(why);
  }}),
  openSheet: (title, body) => sheets.push({title, body}),
  closeSheet: () => null,
  proofFor: async (items, label, handled, expected) => {
    signed.push({items, expected});
    return null;
  },
  sendJson: async (path) => {
    throw new Error(`${path}: nothing unsigned leaves the page`);
  },
  toast: () => null,
  fail: () => [],
};
vm.createContext(context);
vm.runInContext(`${sources.map((file) => fs.readFileSync(file, "utf8")).join("\\n")}\\nglobalThis.deleteAll = deleteAll;\\nglobalThis.dryRow = dryRow;`, context);
"""
SHEET_PROBE = SHEET_CONTEXT + """
(async () => {
  const bar = context.deleteAll();
  context.tree.data = JSON.parse(fs.readFileSync(clicked, "utf8"));
  nodes(bar).find((node) => node.attrs["aria-label"] === "Delete all merged").attrs.on.click();
  const all = sheets[0].body.flatMap(nodes);
  const confirm = all.find((node) => node.tag === "button" && node.attrs["aria-label"] === "Delete");
  const rows = all.filter((node) => node.tag === "tr" && String(node.attrs.class).startsWith("dry-run")).map((row) => {
    const inner = nodes(row);
    const state = inner.find((node) => node.attrs.class === "state");
    return {
      branch: text(inner.find((node) => node.tag === "code")),
      tone: row.attrs["data-tone"],
      lights: Object.fromEntries(inner.filter((node) => node.attrs.class === "light").map((node) => [node.attrs["data-light"], node.attrs["data-tone"]])),
      state: state ? state.attrs["aria-label"] : null,
      controls: inner.filter((node) => node.tag === "button" || node.tag === "input").length,
    };
  });
  const summary = all.find((node) => node.attrs.class === "dry-summary row").kids.map(text);
  const shownConfirm = [text(confirm), confirm.disabled];
  await confirm.listeners.click();
  console.log(JSON.stringify({summary, rows, confirm: shownConfirm, signed}));
})();
"""
ROW_PROBE = SHEET_CONTEXT + """
const offered = context.tree.data.repos.flatMap((repo) => repo.branches).filter((entry) => entry.cleanup).map((entry) => entry.cleanup);
const rowsOn = (file) => {
  context.tree.data = JSON.parse(fs.readFileSync(file, "utf8"));
  return Object.fromEntries(offered.map((item) => context.dryRow(item, "")).map((row) => [row.item.branch, {tone: row.tone, deletable: row.deletable}]));
};
console.log(JSON.stringify({shown: rowsOn(shown), clicked: rowsOn(clicked)}));
"""


def sheet_item(repo: str, branch: str, colour: str) -> dict:
    """Args:
        repo: the path of the repository the branch lives in.
        branch: the branch name.
        colour: green, a local branch merged by ancestry, on its upstream and
            in upstream/<default>; yellow, the same only in origin/<default>;
            red, the same held by a worktree with staged and changed files;
            unknown, the same without the upstream field, as a pkgmgr that
            does not report it yet writes the tree; malformed, the same with
            an upstream field that is no boolean.

    Returns:
        The branch's item of a pkgmgr branch tree.
    """
    tip = hashlib.sha256(f"{repo}\0{branch}".encode()).hexdigest()[:40]
    item = {
        "branch": branch, "worktree": None, "head": tip, "detached": False, "locked": None, "worktree_state": "none", "staged": None, "unstaged": None, "untracked": None,
        "upstream": f"origin/{branch}", "ahead": 0, "behind": 0, "gone": False, "local_sha": tip, "remotes": {}, "compose_projects": [], "images": [],
        "state": "merged-clean", "merged_by": "ancestor", "merged_into": "main", "size_bytes": None, "skip": None, "actions": ["local-branch"],
        "reason": "merged into main", "result": None, "flow": None, "upstream_merged": colour != "yellow",
    }
    if colour == "red":
        item.update(worktree=f"{repo}/.worktrees/{branch.replace('/', '-')}", worktree_state="changed", staged=1, unstaged=2, untracked=0, actions=["worktree", "local-branch"])
    if colour == "unknown":
        del item["upstream_merged"]
    if colour == "malformed":
        item["upstream_merged"] = "yes"
    return item


def write_sheet_tree(case: HubCase, rows: list[tuple[str, str]]) -> str:
    """Args:
        case: the hub whose tree file and local dry run it writes, delete
            ready.
        rows: (branch, colour) of every branch as sheet_item() takes them, in
            tree order.

    Returns:
        The path of the one repository holding them.
    """
    root = case.write_tree()
    data = json.loads(case.tree_file.read_text(encoding="utf-8"))
    repo = f"{root}/repos/github.com/me/sheet"
    data["delete_ready"], data["delete_reason"] = True, ""
    data["repos"] = [{**data["repos"][0], "path": repo, "items": [sheet_item(repo, branch, colour) for branch, colour in rows]}]
    case.tree_file.write_text(json.dumps(data), encoding="utf-8")
    case.write_local_plan(data, {})
    return repo


@unittest.skipUnless(shutil.which("node"), "no node")
class TestDeleteSheet(HubCase):
    def served_tree(self, rows: list[tuple[str, str]]) -> dict:
        self.repo = write_sheet_tree(self, rows)
        status, _, body = self.get("/api/tree")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def probe(self, script: str, shown: dict, clicked: dict) -> dict:
        """Args:
            script: SHEET_PROBE, whose output is {"summary", "rows", "confirm",
                "signed"}: the summary pills, each row's branch, tone, lights,
                state chip and controls, the confirm button's label and
                disabled flag before its click, and what that click handed to
                the passkey; or ROW_PROBE, whose output is {"shown",
                "clicked"}: for every branch the shown tree offers, the tone
                and deletable flag of its unflagged dry-run row drawn against
                each tree.
            shown: the tree the page drew its Delete all merged button from.
            clicked: the tree the page holds when the operator clicks it.

        Returns:
            The script's output, parsed.
        """
        with tempfile.TemporaryDirectory() as scratch:
            trees = []
            for name, data in (("shown.json", shown), ("clicked.json", clicked)):
                path = Path(scratch) / name
                path.write_text(json.dumps(data), encoding="utf-8")
                trees.append(str(path))
            sources = [str(TEMPLATES / name) for name in SHEET_SOURCES]
            done = subprocess.run(["node", "-e", script, *trees, *sources], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        return json.loads(done.stdout)

    def signed_branches(self, seen: dict) -> list[str]:
        [handed] = seen["signed"]
        self.assertEqual([item["branch"] for item in handed["expected"]], [item["branch"] for item in handed["items"]])
        return sorted(item["branch"] for item in handed["items"])

    def test_one_branch_per_colour_shows_its_lights_worst_first_and_signs_every_row_but_the_red_one(self):
        tree = self.served_tree(COLOURS)
        seen = self.probe(SHEET_PROBE, tree, tree)
        self.assertEqual([(row["branch"], row["tone"]) for row in seen["rows"]], [
            ("feature/red", "bad"), ("feature/yellow", "warn"), ("feature/green", "ok"), ("feature/unknown", "ok"), ("feature/malformed", "ok"),
        ])
        quiet = {"tree": "neutral", "merge": "ok", "remote": "ok"}
        self.assertEqual({row["branch"]: row["lights"] for row in seen["rows"]}, {
            "feature/red": {"tree": "bad", "merge": "ok", "remote": "ok", "upstream": "ok"},
            "feature/yellow": {**quiet, "upstream": "warn"},
            "feature/green": {**quiet, "upstream": "ok"},
            "feature/unknown": {**quiet, "upstream": "neutral"},
            "feature/malformed": {**quiet, "upstream": "neutral"},
        })
        self.assertEqual([int(pill.split()[-1]) for pill in seen["summary"]], [3, 1, 1])
        red = seen["rows"][0]
        self.assertTrue(red["state"], red)
        self.assertEqual(red["controls"], 0, red)
        self.assertEqual((seen["confirm"][0].split()[-1], seen["confirm"][1]), ("4", False))
        self.assertEqual(self.signed_branches(seen), ["feature/green", "feature/malformed", "feature/unknown", "feature/yellow"])

    def test_the_hub_signs_and_spools_exactly_the_rows_the_sheet_handed_over_and_refuses_the_red_one(self):
        tree = self.served_tree(COLOURS)
        [handed] = self.probe(SHEET_PROBE, tree, tree)["signed"]
        red = next(entry for entry in next(repo for repo in tree["repos"] if repo["path"] == self.repo)["branches"] if entry["name"] == "feature/red")
        held = signing.cleanup_item(self.repo, "feature/red", red["worktrees"][0]["path"], red["head"])
        status, _, refusal = self.post_json("/api/sign", {"items": [*handed["items"], held]}, self.guard(self.host))
        reason = refusal.decode("utf-8")
        self.assertEqual(status, 400, reason)
        self.assertIn("feature/red", reason)
        self.assertIn(self.repo, reason)
        self.assertEqual([item["branch"] for item in handed["items"] if item["branch"] in reason], [], reason)
        proof = self.pin().proof(self.prepare(handed["items"])["payload"], self.origin)
        status, _, body = self.post_json("/api/cleanup", {"items": handed["items"], "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        job = json.loads((self.cleanup / "jobs" / f"{json.loads(body)['id']}.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(item["branch"] for item in job["items"]), ["feature/green", "feature/malformed", "feature/unknown", "feature/yellow"])

    def test_a_row_that_turned_red_after_the_button_was_drawn_is_shown_with_its_reason_and_never_signed(self):
        shown = self.served_tree([("feature/green", "green"), ("feature/stale", "green")])
        clicked = self.served_tree([("feature/green", "green"), ("feature/stale", "red")])
        seen = self.probe(SHEET_PROBE, shown, clicked)
        stale = next(row for row in seen["rows"] if row["branch"] == "feature/stale")
        self.assertEqual((stale["tone"], stale["lights"]["tree"], stale["controls"]), ("bad", "bad", 0))
        self.assertIn(f"{self.repo}/.worktrees/feature-stale", stale["state"])
        self.assertEqual((seen["confirm"][0].split()[-1], self.signed_branches(seen)), ("1", ["feature/green"]))

    def test_negative_control_the_same_unflagged_row_is_deletable_in_a_good_tone_and_not_once_it_turned_red(self):
        shown = self.served_tree([("feature/green", "green"), ("feature/stale", "green")])
        clicked = self.served_tree([("feature/green", "green"), ("feature/stale", "red")])
        rows = self.probe(ROW_PROBE, shown, clicked)
        self.assertEqual(rows["shown"]["feature/stale"], {"tone": "ok", "deletable": True})
        self.assertEqual(rows["clicked"]["feature/stale"], {"tone": "bad", "deletable": False})
        self.assertEqual(rows["clicked"]["feature/green"], {"tone": "ok", "deletable": True})


if __name__ == "__main__":
    unittest.main()
