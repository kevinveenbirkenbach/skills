from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import GIT_ENV, HUB, signing
from kvb_orchestrator import tree
from reclaim_support import DONE_TIP, FAKE_PKGMGR, KEPT_PATCH, OTHER_TIP, host

__all__ = ["FAKE_PKGMGR"]

INSTALLED_PKGMGR = shutil.which("pkgmgr")
RECORDED = Path(__file__).parent / "branch-cleanup-local.json"
RECORDED_REPO = "@REPO@"
CAPTURE_DATE = "2026-11-14T12:00:00+00:00"


def capture_local_plan(base: Path, pkgmgr: Path) -> tuple[Path, dict]:
    """Args:
        base: an empty directory for the origin and the repository.
        pkgmgr: the pkgmgr to plan with.

    Returns:
        The repository and the plan pkgmgr prints for `branch cleanup
        --local --json` in it, built with fixed dates so every sha repeats:
        side merged by ancestry; squashed squash-merged, so its tip is no
        ancestor of main; topic, whose local tip is an ancestor of main
        while its remote tip was cherry-picked onto main.
    """
    env = {**os.environ, **GIT_ENV, "GIT_AUTHOR_DATE": CAPTURE_DATE, "GIT_COMMITTER_DATE": CAPTURE_DATE}

    def git(cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(repo: Path, name: str) -> str:
        (repo / f"{name}.txt").write_text(name, encoding="utf-8")
        git(repo, "add", f"{name}.txt")
        git(repo, "commit", "-q", "-m", name)
        return git(repo, "rev-parse", "HEAD")

    origin, repo = base / "origin.git", base / "repo"
    git(base, "init", "-q", "--bare", "-b", "main", str(origin))
    git(base, "init", "-q", "-b", "main", str(repo))
    git(repo, "remote", "add", "origin", origin.as_uri())
    git(repo, "commit", "-q", "--allow-empty", "-m", "one")
    for name in ("side", "squashed", "topic"):
        git(repo, "checkout", "-q", "-b", name, "main")
        commit(repo, name)
    git(repo, "checkout", "-q", "topic")
    remote_tip = commit(repo, "topic-remote")
    git(repo, "push", "-q", "origin", "topic:topic")
    git(repo, "reset", "-q", "--hard", "topic~1")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "merge side and topic", "side", "topic")
    git(repo, "merge", "-q", "--squash", "squashed")
    git(repo, "commit", "-q", "-m", "squashed as one commit")
    git(repo, "cherry-pick", remote_tip)
    git(repo, "push", "-q", "origin", "main:main")
    git(repo, "fetch", "-q", "origin")
    git(repo, "remote", "set-head", "origin", "main")
    code, stdout, stderr = host.run(pkgmgr, ["branch", "cleanup", "--local", "--json"], str(repo), host.TIMEOUT)
    if code != 0:
        raise AssertionError(stderr)
    return repo, json.loads(stdout)


def recorded_plan(repo: str) -> dict:
    """Returns:
        The plan the installed pkgmgr printed for capture_local_plan(),
        recorded in branch-cleanup-local.json, its repository named repo.
    """
    return json.loads(RECORDED.read_text(encoding="utf-8").replace(RECORDED_REPO, repo))


TREE_FILES = ["branchlights.js", "ancestry.js", "glossary.js", "page-cleanup.js", "page-ancestry.js", "page-tree.js"]
ROW_PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const files = JSON.parse(process.argv[1]);
const entry = JSON.parse(process.argv[2]);
class El {
  constructor(tag, attrs, kids) {
    Object.assign(this, {tag, attrs, kids, on: {}});
    this.style = {setProperty: () => null};
  }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  addEventListener(name, run) { this.on[name] = run; }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const named = (label, hint) => ({title: hint || label, "aria-label": label});
const context = vm.createContext({
  h, s: h, named, icon: (name) => h("svg", {"data-icon": name}), revealed: (text) => String(text), revealedLines: (text) => String(text), artifactRef: (id) => id,
  iconBtn: (name, label) => h("button", {"aria-label": label}), counter: (value) => h("span", {class: "count"}, String(value)), pill: (words) => h("span", {class: "pill"}, words),
  status: (value) => value, copyButton: () => h("button", {class: "copy"}), flowLine: () => null, agentLink: (name) => h("a", {}, name), WORK_CHIPS: {}, ARTEFACT_ICONS: {},
  deleteDialog: () => null, whyOff: () => ({root: null, set: () => null}), toast: () => null, sendJson: () => null, fail: () => [],
  RepoLinks: {ordered: (repos) => repos.map((repo) => ({repo, depth: 0, fork: null}))}, tree: {data: {delete_ready: true, repos: []}, open: new Set()}, document: {addEventListener: () => null},
});
vm.runInContext(`${files.map((file) => fs.readFileSync(file, "utf8")).join("\n")}
globalThis.probe = {deleteButton};`, context);
const shown = context.probe.deleteButton(entry);
const nodes = shown ? [shown, ...shown.all()] : [];
console.log(JSON.stringify({
  hint: shown ? shown.attrs.class : null, title: shown ? shown.attrs.title : null,
  chips: nodes.filter((node) => node.attrs.role === "img").map((node) => node.attrs["aria-label"]),
  buttons: nodes.filter((node) => node.tag === "button").length,
}));
"""


def tree_row(entry: dict) -> dict:
    """Args:
        entry: a branch as /api/tree serves it.

    Returns:
        what the tree row's delete slot renders for it: the hint's class and title, the labels of its chips and the
        count of its buttons.
    """
    done = subprocess.run(["node", "-e", ROW_PROBE, json.dumps([str(HUB / "templates" / name) for name in TREE_FILES]), json.dumps(entry)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class TestHubCleanup(HubCase):
    def ready(self, ready: bool, held: bool, merged_by: str, local: dict[str, dict]) -> dict:
        """Args:
            ready: delete_ready of the tree file.
            held: keep feature/done in its worktree; otherwise it is a local
                branch without one.
            merged_by: what merged feature/done over all its tips, as pkgmgr
                gc.py _merged_by names it: ancestor, pr#N, line:X or patch.
            local: branch -> fields of its `--local` dry run item that
                replace the ones HubCase.write_local_plan models.
        """
        root = self.write_tree()
        data = json.loads(self.tree_file.read_text(encoding="utf-8"))
        data["delete_ready"], data["delete_reason"] = ready, "" if ready else "Secret Service locked"
        done = next(item for item in data["repos"][0]["items"] if item["branch"] == "feature/done")
        done["merged_by"] = merged_by
        if not held:
            done.update(worktree=None, worktree_state=None, actions=["local-branch", "remote-branch"], remotes={"origin": DONE_TIP}, compose_projects=[], images=[])
        self.tree_file.write_text(json.dumps(data), encoding="utf-8")
        self.write_local_plan(data, local)
        return signing.cleanup_item(f"{root}/repos/github.com/me/demo", "feature/done", done["worktree"] or "", DONE_TIP)

    def refusal(self, item: dict) -> str:
        return f"{item['branch']} in {item['repository']} is no merged-clean branch without skip reason that the --local dry run removes at that tip\n"

    def branches(self) -> dict:
        status, _, body = self.get("/api/tree")
        self.assertEqual(status, 200, body)
        demo = next(repo for repo in json.loads(body)["repos"] if repo["name"] == "github.com/me/demo")
        return {entry["name"]: entry for entry in demo["branches"]}

    def sign(self, items: list[dict]) -> tuple[int, bytes]:
        status, _, body = self.post_json("/api/sign", {"items": items}, self.guard(self.host))
        return status, body

    def test_the_tree_offers_a_delete_only_for_merged_clean_branches_without_skip_reason(self):
        item = self.ready(False, False, "ancestor", {})
        branches = self.branches()
        done = branches["feature/done"]
        self.assertEqual((done["cleanup"], done["held"], done["kept"]), (item, "", ""))
        self.assertEqual(done["plan"], [
            "feature/done @ 5b1e6fd3a7c0: merged-clean, merged by ancestor",
            "deletes the local branch feature/done",
            "stays: remote-branch (local only; the host refuses a plan that deletes it)",
        ])
        self.assertEqual((done["merged_by"], done["merged_into"], done["gone"]), ("ancestor", "main", True))
        self.assertEqual({name: entry["cleanup"] for name, entry in branches.items() if name != "feature/done"}, {"feature": None, "feature/kept": None, "main": None})
        self.assertEqual(branches["feature/kept"]["skip"], "ignored files beyond known caches: notes.txt")

    def test_the_local_dry_run_decides_by_its_actions_not_by_what_merged_the_branch(self):
        deletes = {"state": "merged-clean", "merged_by": "ancestor", "skip": None, "actions": ["local-branch"]}
        cases = (
            ("ancestry", deletes, ""),
            ("local tip an ancestor, remote tip patch-merged", {**deletes, "merged_by": "patch"}, ""),
            ("tip no ancestor", {**deletes, "merged_by": "patch", "skip": KEPT_PATCH, "actions": []}, KEPT_PATCH),
            ("not merged", {**deletes, "state": "unmerged", "actions": []}, "state is unmerged, not merged-clean"),
            ("no state", {"actions": ["local-branch"]}, "state is None, not merged-clean"),
            ("remote delete", {**deletes, "actions": ["local-branch", "remote-branch:origin"]}, "the plan also deletes remote-branch:origin; a signed delete is local only"),
            ("nothing planned", {**deletes, "actions": []}, "the dry run plans no delete, not exactly the local branch"),
            ("no actions", {key: value for key, value in deletes.items() if key != "actions"}, "the dry run plans no delete, not exactly the local branch"),
            ("worktree too", {**deletes, "actions": ["worktree", "local-branch"]}, "the dry run plans worktree, local-branch, not exactly the local branch"),
        )
        for name, entry, kept in cases:
            with self.subTest(name=name):
                self.assertEqual(tree.pruning.local_keeps(entry), kept)

    def test_a_branch_the_local_dry_run_keeps_offers_no_delete_and_its_dry_run_says_why_from_that_dry_run(self):
        for merged_by in ("pr#12", "patch"):
            with self.subTest(merged_by=merged_by):
                item = self.ready(True, False, merged_by, {})
                done = self.branches()["feature/done"]
                kept = f"pkgmgr branch cleanup --local keeps it: merged by {merged_by}, tip is no ancestor of refs/remotes/origin/main; use branch gc (kvb-pkgmgr-gc, pkgmgr gc)"
                self.assertEqual((done["cleanup"], done["held"], done["kept"], done["token_free"]), (None, "", kept, False))
                self.assertEqual(done["plan"], [
                    f"feature/done @ 5b1e6fd3a7c0: merged-clean, merged by {merged_by}",
                    kept,
                    "branch gc would delete the local branch feature/done",
                    "branch gc would delete remote-branch",
                ])
                status, body = self.sign([item])
                self.assertEqual((status, body.decode()), (400, self.refusal(item)))

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_tree_row_of_a_kept_branch_shows_the_kept_chip_and_no_delete_control(self):
        item = self.ready(True, False, "patch", {})
        done = self.branches()["feature/done"]
        self.assertEqual(tree_row(done), {"hint": "hint kept", "title": done["kept"], "chips": [done["kept"]], "buttons": 0})
        self.assertEqual(tree_row({**done, "kept": "", "cleanup": item})["buttons"], 1)

    def test_a_branch_whose_local_tip_the_local_dry_run_deletes_is_offered_although_its_remote_tip_was_patch_merged(self):
        item = self.ready(True, False, "patch", {"feature/done": {"skip": None, "actions": ["local-branch"]}})
        done = self.branches()["feature/done"]
        self.assertEqual((done["cleanup"], done["kept"], done["merged_by"]), (item, "", "patch"))
        self.assertEqual(done["plan"][1], "deletes the local branch feature/done")
        status, body = self.sign([item])
        self.assertEqual(status, 200, body)

    def test_a_branch_another_branch_tracks_as_local_upstream_is_kept_as_pkgmgr_keeps_it_when_the_host_chooses_it_alone(self):
        kept = "pkgmgr branch cleanup --local keeps it: kept: local upstream of feature; use branch gc (kvb-pkgmgr-gc, pkgmgr gc)"
        cases = (
            ("local upstream", {"feature": {"upstream": "feature/done"}}, kept),
            ("local upstream git shortens with heads/", {"feature": {"upstream": "heads/feature/done"}}, kept),
            ("remote upstream of the same name", {"feature": {"upstream": "origin/feature/done"}}, ""),
            ("its own upstream", {"feature/done": {"upstream": "feature/done"}}, ""),
        )
        for name, local, expected in cases:
            with self.subTest(name=name):
                item = self.ready(True, False, "ancestor", local)
                done = self.branches()["feature/done"]
                self.assertEqual((done["cleanup"], done["kept"]), (None, expected) if expected else (item, ""))
                if expected:
                    self.assertEqual(done["plan"][1], expected)
                    self.assertEqual(self.sign([item]), (400, self.refusal(item).encode()))

    def test_a_repository_whose_replan_did_not_finish_offers_no_delete_and_says_why(self):
        item = self.ready(True, False, "ancestor", {})
        planned = self.tree_file.with_name("local-plan.json")
        data = json.loads(planned.read_text(encoding="utf-8"))
        data["repos"][0]["stale"] = "replan timed out at 2026-11-14T18:00:00+00:00"
        planned.write_text(json.dumps(data), encoding="utf-8")
        done = self.branches()["feature/done"]
        stale = "pkgmgr branch cleanup --local plan stale: replan timed out at 2026-11-14T18:00:00+00:00; use branch gc (kvb-pkgmgr-gc, pkgmgr gc)"
        self.assertEqual((done["cleanup"], done["kept"], done["plan"][1]), (None, stale, stale))
        self.assertEqual(self.sign([item]), (400, self.refusal(item).encode()))

    def test_without_a_local_dry_run_of_the_tip_the_tree_offers_no_delete(self):
        pending = "no pkgmgr branch cleanup --local dry run of 5b1e6fd3a7c0 yet: the tree timer writes local-plan.json within a minute"
        for name, local in (("dry run of another tip", {"feature/done": {"local_sha": OTHER_TIP}}), ("no dry run file", None)):
            with self.subTest(name=name):
                item = self.ready(True, False, "ancestor", local or {})
                if local is None:
                    self.tree_file.with_name("local-plan.json").unlink()
                done = self.branches()["feature/done"]
                self.assertEqual((done["cleanup"], done["kept"], done["plan"][1]), (None, pending, pending))
                self.assertEqual(self.sign([item]), (400, self.refusal(item).encode()))

    def test_signing_a_delete_needs_delete_ready_and_exactly_an_offered_item(self):
        item = self.ready(False, False, "ancestor", {})
        status, body = self.sign([item])
        self.assertEqual((status, body.decode()), (400, "delete blocked: Secret Service locked\n"))
        item = self.ready(True, False, "ancestor", {})
        kept = {**item, "branch": "feature/kept", "worktree": "", "tip": "0c9d8e7f6a5b4c3d2e1f0a9b8c7d6e5f4a3b2c1d"}
        for name, items in (("changed tip", [{**item, "tip": OTHER_TIP}]), ("skip reason", [kept]), ("pattern", [{**item, "branch": "feature/*"}]), ("twice", [item, item]), ("extra key", [{**item, "command": "rm -rf /"}])):
            with self.subTest(name=name):
                self.assertEqual(self.sign(items)[0], 400)
        status, body = self.sign([item])
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["payload"]["items"], [signing.item_hash(item)])

    def test_a_branch_held_by_a_worktree_offers_no_delete_and_names_branch_gc(self):
        item = self.ready(True, True, "pr#12", {})
        done = self.branches()["feature/done"]
        held = f"held by worktree {item['worktree']}: pkgmgr branch cleanup skips it, use branch gc (kvb-pkgmgr-gc, pkgmgr gc)"
        self.assertEqual((done["cleanup"], done["held"], done["kept"], done["plan"][1]), (None, held, "", held))
        status, body = self.sign([item])
        self.assertEqual((status, body.decode()), (400, self.refusal(item)))

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_tree_row_of_a_held_branch_shows_the_held_chip_and_no_delete_control(self):
        item = self.ready(True, True, "pr#12", {})
        done = self.branches()["feature/done"]
        self.assertEqual(tree_row(done), {"hint": "hint held", "title": done["held"], "chips": [done["held"]], "buttons": 0})
        self.assertEqual(tree_row({**done, "held": "", "cleanup": item})["buttons"], 1)

    @unittest.skipUnless(INSTALLED_PKGMGR, "no pkgmgr installed")
    def test_every_volume_text_states_the_compose_down_argv_of_the_installed_pkgmgr(self):
        found = subprocess.run([str(Path(INSTALLED_PKGMGR).parent / "python"), "-I", "-c", "import pkgmgr.actions.branch.gc as gc; print(gc.__file__)"], capture_output=True, text=True, timeout=60, check=True)
        sources = sorted(Path(found.stdout.strip()).parent.rglob("*.py"))
        calls = [node for source in sources for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))) if isinstance(node, ast.Call) and "_docker" in (getattr(node.func, "id", None), getattr(node.func, "attr", None)) and node.args and isinstance(node.args[0], ast.List)]
        downs = [["docker", *(part.value if isinstance(part, ast.Constant) else "{project}" for part in call.args[0].elts)] for call in calls if any(isinstance(part, ast.Constant) and part.value == "down" for part in call.args[0].elts)]
        self.assertEqual(len(downs), 1, downs)
        command = " ".join(downs[0]).format(project="demo-feature-done")
        self.ready(True, True, "pr#12", {})
        plan = self.branches()["feature/done"]["plan"]
        self.assertIn(f"branch gc would run {command}, which deletes the volumes of demo-feature-done", plan)
        self.assertIn("-v", downs[0])
        self.assertFalse([text for text in plan if "without -v" in text])

    def test_a_signed_delete_becomes_a_job_without_any_command(self):
        item = self.ready(True, False, "ancestor", {})
        signer = self.pin()
        proof = signer.proof(self.prepare([item])["payload"], self.origin)
        self.assertEqual(self.post_json("/api/cleanup", {"items": [item], "proof": None}, self.guard(self.host))[0], 400)
        self.assertEqual(self.post_json("/api/cleanup", {"items": [item], "proof": proof}, {"Host": self.host})[0], 403)
        status, _, body = self.post_json("/api/cleanup", {"items": [item], "proof": proof}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        job_id = json.loads(body)["id"]
        written = self.cleanup / "jobs" / f"{job_id}.json"
        job = json.loads(written.read_text(encoding="utf-8"))
        self.assertEqual(sorted(job), ["created", "id", "items", "proof", "v"])
        self.assertEqual(job["items"], [{key_name: item[key_name] for key_name in ("repository", "branch", "worktree", "tip")}])
        self.assertEqual(job["proof"], proof)
        self.assertNotIn("command", written.read_text(encoding="utf-8"))
        self.assertEqual((written.stat().st_mode & 0o777, (self.cleanup / "jobs").stat().st_mode & 0o777), (0o600, 0o700))
        self.assertEqual(json.loads(self.get(f"/api/cleanup/{job_id}")[2])["status"], "queued")
        self.assertEqual(self.get("/api/cleanup/0000000000000000")[0], 404)
        result = {"id": job_id, "finished": time.time(), "items": [{**job["items"][0], "status": "done", "reason": ""}]}
        (self.cleanup / "results" / f"{job_id}.json").write_text(json.dumps(result), encoding="utf-8")
        self.assertEqual(json.loads(self.get(f"/api/cleanup/{job_id}")[2])["status"], "done")
        self.assertEqual(json.loads(self.get("/api/tree")[2])["cleanups"], [result])


@unittest.skipUnless(INSTALLED_PKGMGR, "no pkgmgr installed")
class TestInstalledPkgmgrContract(unittest.TestCase):
    def git(self, cwd: Path, *args: str) -> str:
        return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV}, check=True, capture_output=True, text=True).stdout.strip()

    def test_the_installed_pkgmgr_takes_the_runners_dry_run_argv_and_prints_a_plan_the_runner_parses_and_accepts(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            origin, repo = base / "origin.git", base / "repo"
            self.git(base, "init", "-q", "--bare", "-b", "main", str(origin))
            self.git(base, "init", "-q", "-b", "main", str(repo))
            self.git(repo, "remote", "add", "origin", origin.as_uri())
            self.git(repo, "commit", "-q", "--allow-empty", "-m", "one")
            self.git(repo, "checkout", "-q", "-b", "side")
            self.git(repo, "commit", "-q", "--allow-empty", "-m", "side")
            tip = self.git(repo, "rev-parse", "HEAD")
            self.git(repo, "checkout", "-q", "main")
            self.git(repo, "merge", "-q", "--no-ff", "-m", "merge side", "side")
            self.git(origin, "fetch", "-q", str(repo), "main:main")
            self.git(repo, "fetch", "-q", "origin")
            self.git(repo, "remote", "set-head", "origin", "main")
            code, stdout, stderr = host.run(Path(INSTALLED_PKGMGR), host.plan_argv(["side"], False), str(repo), host.TIMEOUT)
            self.assertEqual(code, 0, stderr)
            plan = host.plan_items(stdout)
            self.assertIsNotNone(plan, stdout[:500])
            self.assertEqual([(entry["branch"], entry["state"], entry["merged_by"], entry["merged_into"], entry["skip"], entry["actions"]) for entry in plan], [("side", "merged-clean", "ancestor", "refs/remotes/origin/main", None, ["local-branch"])])
            self.assertIsNone(host.mismatch(plan[0], {"tip": tip, "worktree": ""}))
            self.assertTrue(tree.pruning.token_free(plan[0], "main"))
            shown = tree.branch(plan[0], str(repo), "main", plan[0], "", "")
            self.assertEqual((shown["cleanup"], shown["kept"]), (signing.cleanup_item(str(repo), "side", "", tip), ""))
            self.assertEqual(self.git(repo, "rev-parse", "refs/heads/side"), tip)
            held = base / "held"
            self.git(repo, "worktree", "add", "-q", str(held), "side")
            code, stdout, stderr = host.run(Path(INSTALLED_PKGMGR), host.plan_argv(["side"], False), str(repo), host.TIMEOUT)
            self.assertEqual(code, 0, stderr)
            plan = host.plan_items(stdout)
            self.assertEqual([(entry["worktree"], entry["actions"], bool(entry["skip"])) for entry in plan], [(os.path.realpath(held), [], True)], plan)
            self.assertIn("pkgmgr branch cleanup --local keeps it", host.mismatch(plan[0], {"tip": tip, "worktree": os.path.realpath(held)}))

    def test_the_hub_keeps_the_local_upstream_of_a_merged_branch_exactly_as_the_hosts_dry_run_of_it_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            origin, repo = base / "origin.git", base / "repo"
            self.git(base, "init", "-q", "--bare", "-b", "main", str(origin))
            self.git(base, "init", "-q", "-b", "main", str(repo))
            self.git(repo, "remote", "add", "origin", origin.as_uri())
            self.git(repo, "commit", "-q", "--allow-empty", "-m", "one")
            self.git(repo, "checkout", "-q", "-b", "base")
            self.git(repo, "commit", "-q", "--allow-empty", "-m", "base")
            tip = self.git(repo, "rev-parse", "HEAD")
            self.git(repo, "checkout", "-q", "main")
            self.git(repo, "merge", "-q", "--no-ff", "-m", "merge base", "base")
            self.git(repo, "branch", "stack", "base")
            self.git(repo, "branch", "-q", "--set-upstream-to=base", "stack")
            self.git(origin, "fetch", "-q", str(repo), "main:main")
            self.git(repo, "fetch", "-q", "origin")
            self.git(repo, "remote", "set-head", "origin", "main")
            code, stdout, stderr = host.run(Path(INSTALLED_PKGMGR), ["branch", "cleanup", "--local", "--json"], str(repo), host.TIMEOUT)
            self.assertEqual(code, 0, stderr)
            planned = base / "local-plan.json"
            planned.write_text(stdout, encoding="utf-8")
            hub = {branch: tree.kept_by(item, tip, child, "") for (_, branch), (item, child) in tree.local_plan(planned)[0].items() if branch in ("base", "stack")}
            refusals = {}
            for name in ("base", "stack"):
                code, stdout, stderr = host.run(Path(INSTALLED_PKGMGR), host.plan_argv([name], False), str(repo), host.TIMEOUT)
                self.assertEqual(code, 0, stderr)
                refusals[name] = host.mismatch(host.plan_items(stdout)[0], {"tip": tip, "worktree": ""})
            self.assertEqual(refusals, {"base": "pkgmgr branch cleanup --local keeps it: kept: local upstream of stack", "stack": None})
            self.assertEqual(hub, {"base": f"{refusals['base']}; use branch gc (kvb-pkgmgr-gc, pkgmgr gc)", "stack": ""})

    def test_the_installed_pkgmgr_plans_the_recorded_fixture_exactly(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, plan = capture_local_plan(Path(tmp), Path(INSTALLED_PKGMGR))
            self.assertEqual(plan["repos"], recorded_plan(str(repo))["repos"])


class TestRecordedLocalPlan(HubCase):
    def setUp(self):
        super().setUp()
        self.repo = "/home/operator-example-01/repos/demo"
        self.items = {entry["branch"]: entry for entry in recorded_plan(self.repo)["repos"][0]["items"]}

    def test_the_runner_and_the_tree_agree_on_every_recorded_branch(self):
        expected = {"side": "", "topic": "", "squashed": f"pkgmgr branch cleanup --local keeps it: {KEPT_PATCH}"}
        self.assertEqual({name: self.items[name]["merged_by"] for name in expected}, {"side": "ancestor", "topic": "patch", "squashed": "patch"})
        for name, refused in expected.items():
            with self.subTest(branch=name):
                entry = self.items[name]
                self.assertEqual(host.mismatch(entry, {"tip": entry["local_sha"], "worktree": ""}), refused or None)
                shown = tree.branch(entry, self.repo, "main", entry, "", "")
                offered = signing.cleanup_item(self.repo, name, "", entry["local_sha"])
                self.assertEqual((shown["cleanup"], shown["kept"]), (None, f"{refused}; use branch gc (kvb-pkgmgr-gc, pkgmgr gc)") if refused else (offered, ""))

    def test_the_tree_offers_the_branch_whose_local_tip_is_an_ancestor_although_its_remote_tip_was_cherry_picked(self):
        plan = recorded_plan(self.repo)
        tree_data = {"generated_at": "2026-11-14T12:00:00+00:00", "delete_ready": True, "delete_reason": "", "repos": [{"path": self.repo, "remote": None, "default": "main", "missing": False, "known": True, "forge": "live", "scanned_at": "2026-11-14T12:00:00+00:00", "warnings": [], "items": [{**entry, "flow": None} for entry in plan["repos"][0]["items"]]}]}
        self.tree_file.write_text(json.dumps(tree_data), encoding="utf-8")
        self.tree_file.with_name("local-plan.json").write_text(json.dumps(plan), encoding="utf-8")
        status, _, body = self.get("/api/tree")
        self.assertEqual(status, 200, body)
        branches = {entry["name"]: entry for entry in json.loads(body)["repos"][0]["branches"]}
        self.assertEqual({name: (entry["cleanup"] is not None, entry["kept"]) for name, entry in branches.items()}, {
            "main": (False, ""), "side": (True, ""), "topic": (True, ""), "squashed": (False, f"pkgmgr branch cleanup --local keeps it: {KEPT_PATCH}; use branch gc (kvb-pkgmgr-gc, pkgmgr gc)"),
        })
        topic = self.items["topic"]
        self.assertEqual(self.post_json("/api/sign", {"items": [signing.cleanup_item(self.repo, "topic", "", topic["local_sha"])]}, self.guard(self.host))[0], 200)


RESULT_VIEW = """
const fs = require("fs");
const vm = require("vm");
const context = {h: (tag, attrs, ...kids) => ({tag, attrs: attrs || {}, kids}), named: (label) => ({"aria-label": label}), icon: (name) => name, pill: (label, tone) => ({pill: label, tone})};
vm.runInNewContext(`${fs.readFileSync(process.argv[1], "utf8")}\\n${fs.readFileSync(process.argv[2], "utf8")}\\nglobalThis.probe = {resultChip, showJob, RESULT_LABELS};`, context);
const statuses = ["done", "gone", "failed", "refused"];
const chips = statuses.map((status) => {
  const chip = context.probe.resultChip({status, reason: "why"});
  return [status, chip.attrs["data-tone"], chip.attrs["aria-label"], chip.kids[0]];
});
const outcome = {replaceChildren: (list) => { outcome.list = list; }};
const shown = context.probe.showJob({items: statuses.map((status) => ({branch: status, status, reason: ""}))}, outcome, "branch", context.probe.RESULT_LABELS);
console.log(JSON.stringify({chips, pills: outcome.list.kids[0].map((row) => [row.attrs["data-result"], row.kids[0].kids[1]]), good: shown.good}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestCleanupResultView(unittest.TestCase):
    def test_the_tree_and_the_delete_sheet_show_a_gone_branch_apart_from_deleted_and_failed(self):
        pages = [str(HUB / "templates" / name) for name in ("page-tree.js", "page-cleanup.js")]
        done = subprocess.run(["node", "-e", RESULT_VIEW, *pages], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        shown = json.loads(done.stdout)
        self.assertEqual(shown["chips"], [
            ["done", "ok", "deleted: why", "bi-check2-all"],
            ["gone", "warn", "gone: why", "bi-question-octagon"],
            ["failed", "bad", "failed: why", "bi-exclamation-triangle"],
            ["refused", "bad", "refused: why", "bi-x-octagon"],
        ])
        self.assertEqual(shown["pills"], [["done", {"pill": "deleted", "tone": "ok"}], ["gone", {"pill": "gone", "tone": "warn"}], ["failed", {"pill": "failed", "tone": "bad"}], ["refused", {"pill": "refused", "tone": "bad"}]])
        self.assertFalse(shown["good"])


if __name__ == "__main__":
    unittest.main()
