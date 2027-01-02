from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
HUB = REPO_ROOT / "orchestrator"
sys.path.insert(0, str(HUB))
from _git_witness import nested, program, witness
from kvb_orchestrator import flows, sqlitedb
from stubs import stub

FLOW = REPO_ROOT / "skills" / "kvb-git-flow" / "scripts" / "flow.py"
IDENTITY = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
}
FAKE_PKGMGR = """#!/usr/bin/env python3
import json, pathlib, sys
state = pathlib.Path(sys.argv[0]).with_name("flows.json")
data = json.loads(state.read_text()) if state.exists() else {}
args = sys.argv[1:]
if args[:3] == ["worktree", "flow", "set"]:
    rest = args[4:]
    data[args[3]] = {kind: [rest[n + 1] for n, flag in enumerate(rest) if flag == "--" + kind] for kind in ("pull", "push")}
    state.write_text(json.dumps(data))
    print("{}")
else:
    flow = data.get(args[2], {"pull": [], "push": []})
    print(json.dumps({**flow, "source": "file" if args[2] in data else "none"}))
"""


def load_flow() -> object:
    spec = importlib.util.spec_from_file_location("kvb_git_flow", FLOW)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def edge(edge_id: int, source: str, target: str, repo: str = "/r") -> dict:
    return {"id": edge_id, "repo": repo, "from": source, "to": target}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True, env={**os.environ, **IDENTITY}).stdout.strip()


class TestEdgeValidation(unittest.TestCase):
    def setUp(self):
        self.edges = [edge(1, "iam", "store"), edge(2, "store", "further")]

    def test_a_self_edge_a_duplicate_and_a_closing_edge_are_refused(self):
        self.assertIn("itself", flows.refusal(self.edges, "/r", "iam", "iam"))
        self.assertIn("already flows", flows.refusal(self.edges, "/r", "iam", "store"))
        self.assertIn("cycle", flows.refusal(self.edges, "/r", "store", "iam"))
        self.assertIn("cycle", flows.refusal(self.edges, "/r", "further", "iam"))

    def test_a_new_branch_another_repository_and_a_parallel_path_pass(self):
        self.assertIsNone(flows.refusal(self.edges, "/r", "ha", "further"))
        self.assertIsNone(flows.refusal(self.edges, "/r", "iam", "further"))
        self.assertIsNone(flows.refusal(self.edges, "/other", "further", "iam"))

    def test_negative_control_a_direct_only_cycle_check_lets_the_indirect_cycle_in(self):
        def direct_only(edges: list[dict], start: str, goal: str) -> bool:
            return start == goal or any(e["from"] == start and e["to"] == goal for e in edges)

        with mock.patch.object(flows, "reaches", direct_only):
            self.assertIsNone(flows.refusal(self.edges, "/r", "further", "iam"))
            self.assertIsNotNone(flows.refusal(self.edges, "/r", "store", "iam"))
        self.assertIsNotNone(flows.refusal(self.edges, "/r", "further", "iam"))

    def test_shapes_are_refused_before_any_graph_check(self):
        for repo, source, target in (("relative", "a", "b"), ("/r", "-a", "b"), ("/r", "a", "b..c"), ("/r", "a", "b c"), ("/r", "a", 3)):
            with self.subTest(repo=repo, source=source, target=target):
                self.assertIsNotNone(flows.refusal([], repo, source, target))
        self.assertIsNone(flows.item_problem(flows.item("add", "/r", "feature/a", "fix/b")))
        self.assertIsNotNone(flows.item_problem(flows.item("merge", "/r", "a", "b")))
        self.assertIsNotNone(flows.item_problem({**flows.item("add", "/r", "a", "b"), "extra": 1}))


class TestOrder(unittest.TestCase):
    def test_every_edge_into_a_branch_comes_before_the_edges_out_of_it(self):
        stored = [edge(1, "store", "further"), edge(2, "ha", "further"), edge(3, "iam", "store"), edge(4, "iam", "ha"), edge(5, "x", "y", "/other")]
        result = flows.ordered(stored)
        self.assertEqual(sorted(e["id"] for e in result), [1, 2, 3, 4, 5])
        position = {e["id"]: n for n, e in enumerate(result)}
        for later in stored:
            for earlier in stored:
                if earlier["repo"] == later["repo"] and earlier["to"] == later["from"]:
                    self.assertLess(position[earlier["id"]], position[later["id"]])

    def test_a_cycle_in_the_input_is_refused(self):
        with self.assertRaises(flows.Refused):
            flows.ordered([edge(1, "a", "b"), edge(2, "b", "a")])


class TestStore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = flows.Flows(Path(tmp.name) / flows.FLOWS_DB)

    def test_the_store_uses_the_shared_sqlite_module_and_refuses_under_its_transaction(self):
        self.assertIsInstance(self.store, sqlitedb.Database)
        self.store.add(flows.NewEdge("/r", "iam", "store", "host", None, 1.0))
        self.store.add(flows.NewEdge("/r", "store", "further", "host", None, 2.0))
        for source, target in (("iam", "store"), ("further", "iam"), ("iam", "iam")):
            with self.subTest(source=source, target=target), self.assertRaises(flows.Refused):
                self.store.add(flows.NewEdge("/r", source, target, "host", None, 3.0))
        self.assertEqual([(e["from"], e["to"]) for e in self.store.listed()], [("iam", "store"), ("store", "further")])

    def test_a_record_keeps_result_files_and_heads(self):
        stored = self.store.add(flows.NewEdge("/r", "iam", "store", "host", None, 1.0))
        self.store.record(flows.Run(stored["id"], "conflict", "why", ["a.txt"], 2, "s t", 5.0))
        self.assertEqual({k: self.store.get(stored["id"])[k] for k in ("result", "reason", "files", "behind", "heads", "last_run")},
                         {"result": "conflict", "reason": "why", "files": ["a.txt"], "behind": 2, "heads": "s t", "last_run": 5.0})
        with self.assertRaises(flows.Refused):
            self.store.record(flows.Run(stored["id"], "green", "", [], 0, None, 6.0))
        self.assertEqual(self.store.remove("/r", "iam", "store")["id"], stored["id"])
        with self.assertRaises(flows.Refused):
            self.store.remove("/r", "iam", "store")


class FixtureCase(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, IDENTITY)
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.flow = load_flow()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "--quiet", "--initial-branch", "main")
        (self.repo / "shared.txt").write_text("base\n", encoding="utf-8")
        git(self.repo, "add", "shared.txt")
        git(self.repo, "commit", "--quiet", "-m", "base")
        for branch in ("iam", "store", "ha", "further"):
            git(self.repo, "branch", branch)
        self.store_tree = self.base / "store"
        self.further_tree = self.base / "further"
        git(self.repo, "worktree", "add", "--quiet", str(self.store_tree), "store")
        git(self.repo, "worktree", "add", "--quiet", str(self.further_tree), "further")
        self.state = self.base / "state"
        self.state.mkdir()
        self.pkgmgr = self.base / "bin" / "pkgmgr"
        self.pkgmgr.parent.mkdir()
        self.pkgmgr.write_text(FAKE_PKGMGR, encoding="utf-8")
        self.pkgmgr.chmod(0o755)
        self.edges = flows.Flows(self.state / flows.FLOWS_DB)
        self.ran: list[list[str]] = []
        self.jobs: list[dict] = []
        self.host = self.flow.Host(jobs=lambda: self.jobs, workers=lambda worktree: ["Store Agent"] if worktree == self.further_tree else [],
                                   run=self.record, pkgmgr=str(self.pkgmgr))

    def record(self, argv: list[str]) -> tuple[int, str]:
        self.ran.append(argv)
        return 0, ""

    def commit(self, branch: str, name: str, text: str) -> str:
        place = {"store": self.store_tree, "further": self.further_tree}.get(branch)
        if place is None:
            git(self.repo, "checkout", "--quiet", branch)
            place = self.repo
        (place / name).write_text(text, encoding="utf-8")
        git(place, "add", name)
        git(place, "commit", "--quiet", "-m", f"{branch} {name}")
        if place == self.repo:
            git(self.repo, "checkout", "--quiet", "main")
        return git(self.repo, "rev-parse", branch)

    def link(self, *pairs: tuple[str, str]) -> None:
        for source, target in pairs:
            self.edges.add(flows.NewEdge(str(self.repo), source, target, "test", None, 1.0))

    def apply(self) -> dict:
        return self.flow.apply(flows, self.edges, self.host, 10.0)

    def results(self) -> dict[tuple[str, str], str]:
        return {(e["from"], e["to"]): e["result"] for e in self.edges.listed()}

    def contains(self, branch: str, sha: str) -> bool:
        return subprocess.run(["git", "merge-base", "--is-ancestor", sha, branch], cwd=self.repo, check=False).returncode == 0

    def cli(self, *argv: str) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.flow.main([*argv, "--state", str(self.state), "--hub", str(HUB), "--pkgmgr", str(self.pkgmgr)])
        return code, out.getvalue() + err.getvalue()


class TestBusy(FixtureCase):
    def test_a_free_worktree_passes_and_each_busy_kind_names_its_reason(self):
        self.assertIsNone(self.flow.merging.busy(self.store_tree, []))
        self.assertIn("queue job q-1", self.flow.merging.busy(self.store_tree, [{"id": "q-1", "workdir": str(self.store_tree / "sub")}]))
        self.assertIsNone(self.flow.merging.busy(self.store_tree, [{"id": "q-2", "workdir": str(self.further_tree)}]))
        self.assertIn("queue unknown", self.flow.merging.busy(self.store_tree, "queue.py list failed"))
        git_dir = Path(git(self.store_tree, "rev-parse", "--absolute-git-dir"))
        (git_dir / "MERGE_HEAD").write_text(git(self.repo, "rev-parse", "iam") + "\n", encoding="utf-8")
        self.assertIn("unfinished MERGE_HEAD", self.flow.merging.busy(self.store_tree, []))
        (git_dir / "MERGE_HEAD").unlink()
        (self.store_tree / "shared.txt").write_text("edited\n", encoding="utf-8")
        self.assertIn("uncommitted changes", self.flow.merging.busy(self.store_tree, []))
        (self.store_tree / "untracked.txt").write_text("x\n", encoding="utf-8")
        (self.store_tree / "shared.txt").write_text("base\n", encoding="utf-8")
        self.assertIsNone(self.flow.merging.busy(self.store_tree, []))


class TestApply(FixtureCase):
    def test_one_run_merges_iam_through_store_and_ha_into_further_and_pushes_nothing(self):
        remote = self.base / "origin.git"
        git(self.base, "init", "--quiet", "--bare", str(remote))
        git(self.repo, "remote", "add", "origin", str(remote))
        git(self.repo, "push", "--quiet", "origin", "main", "iam", "store", "ha", "further")
        before = git(remote, "for-each-ref", "--format=%(refname) %(objectname)")
        self.link(("store", "further"), ("ha", "further"), ("iam", "store"), ("iam", "ha"))
        self.commit("ha", "ha.txt", "ha\n")
        sha = self.commit("iam", "iam.txt", "iam\n")
        done = self.apply()
        self.assertEqual(self.results(), {(s, t): "merged" for s, t in (("store", "further"), ("ha", "further"), ("iam", "store"), ("iam", "ha"))})
        self.assertEqual([(e["from"], e["to"]) for e in done["edges"]], [("iam", "store"), ("iam", "ha"), ("store", "further"), ("ha", "further")])
        for branch in ("store", "ha", "further"):
            self.assertTrue(self.contains(branch, sha), branch)
        self.assertEqual((self.further_tree / "iam.txt").read_text(encoding="utf-8"), "iam\n")
        self.assertEqual(git(remote, "for-each-ref", "--format=%(refname) %(objectname)"), before)
        self.assertEqual(len(git(self.repo, "worktree", "list", "--porcelain").split("\n\n")), 3)
        self.assertEqual(self.ran, [])
        self.assertEqual(self.apply()["edges"][0]["result"], "up-to-date")

    def test_a_dirty_target_waits_and_merges_once_clean(self):
        self.link(("iam", "store"))
        sha = self.commit("iam", "iam.txt", "iam\n")
        (self.store_tree / "shared.txt").write_text("work in progress\n", encoding="utf-8")
        tip = git(self.repo, "rev-parse", "store")
        self.apply()
        stored = self.edges.listed()[0]
        self.assertEqual((stored["result"], stored["behind"]), ("waiting", 1))
        self.assertIn("uncommitted changes", stored["reason"])
        self.assertEqual(git(self.repo, "rev-parse", "store"), tip)
        self.jobs = [{"id": "gate-1", "workdir": str(self.store_tree)}]
        (self.store_tree / "shared.txt").write_text("base\n", encoding="utf-8")
        self.apply()
        self.assertIn("queue job gate-1", self.edges.listed()[0]["reason"])
        self.jobs = []
        self.apply()
        self.assertTrue(self.contains("store", sha))

    def test_a_conflict_leaves_the_target_unchanged_turns_the_edge_red_and_raises_card_and_call_once(self):
        self.link(("iam", "further"))
        self.commit("iam", "shared.txt", "iam side\n")
        tip = self.commit("further", "shared.txt", "further side\n")
        done = self.apply()
        stored = self.edges.listed()[0]
        self.assertEqual((stored["result"], stored["files"]), ("conflict", ["shared.txt"]))
        self.assertEqual(git(self.repo, "rev-parse", "further"), tip)
        self.assertEqual(git(self.further_tree, "status", "--porcelain"), "")
        self.assertEqual(subprocess.run(["git", "rev-parse", "--quiet", "--verify", "MERGE_HEAD"], cwd=self.further_tree, check=False).returncode, 1)
        card, call = self.ran
        self.assertEqual(card[1:4], [str(self.flow.OPERATOR), "add", f"flow-{stored['id']}"])
        self.assertEqual(card[card.index("--check") + 1], "decision")
        self.assertIn("shared.txt", card[card.index("--command") + 1])
        self.assertEqual(call[1:4] + call[-4:], [str(self.flow.RADIO), "send", "call", "--to", "Store Agent", "--session", self.flow.SENDER])
        self.assertEqual(done["notices"], [])
        self.apply()
        self.assertEqual(len(self.ran), 2)
        self.assertEqual(self.edges.listed()[0]["result"], "conflict")
        self.commit("further", "shared.txt", "iam side\n")
        git(self.further_tree, "merge", "--quiet", "--no-edit", "-X", "ours", "iam")
        self.apply()
        self.assertEqual(self.edges.listed()[0]["result"], "up-to-date")
        self.assertEqual(self.ran[-1][2:4], ["done", f"flow-{stored['id']}"])

    def test_a_merge_starts_no_program_the_repository_names(self):
        self.link(("iam", "store"), ("iam", "ha"))
        self.commit("iam", "iam.txt", "iam\n")
        seen = witness(self.repo, self.base)
        git(self.repo, "config", "--unset", "gpg.program")
        for hook in ("post-merge", "post-checkout", "prepare-commit-msg"):
            (self.repo / ".git" / "hooks" / hook).symlink_to(program(self.base))
        self.apply()
        self.assertEqual(self.results(), {("iam", "store"): "merged", ("iam", "ha"): "merged"})
        self.assertFalse(seen.exists())

    def linked(self, tree: Path) -> None:
        """Commits in tree the repository that nested() made in the store worktree as a link."""
        head = git(self.store_tree / "inner", "rev-parse", "HEAD")
        git(tree, "update-index", "--add", "--cacheinfo", f"160000,{head},inner")
        git(tree, "commit", "--quiet", "-m", "link")

    def test_a_target_that_lists_a_repository_of_its_own_waits_and_keeps_it(self):
        self.link(("iam", "store"))
        self.commit("iam", "inner", "a file in its place\n")
        seen = nested(self.store_tree, self.base)
        self.linked(self.store_tree)
        seen.unlink(missing_ok=True)
        self.apply()
        stored = self.edges.listed()[0]
        self.assertEqual((stored["result"], "merge there by hand: inner" in stored["reason"]), ("waiting", True))
        self.assertEqual((self.store_tree / "inner" / "a.txt").read_text(encoding="utf-8"), "b\n")
        self.assertFalse(seen.exists())

    def test_a_link_somebody_just_took_out_of_the_index_makes_the_target_wait(self):
        nested(self.store_tree, self.base)
        self.linked(self.store_tree)
        git(self.store_tree, "rm", "--quiet", "--cached", "inner")
        self.assertIn("uncommitted changes", self.flow.merging.busy(self.store_tree, []))

    def test_a_conflict_starts_no_program_of_a_repository_the_source_links(self):
        self.link(("further", "store"))
        seen = nested(self.store_tree, self.base)
        self.linked(self.further_tree)
        self.commit("further", "shared.txt", "further side\n")
        tip = self.commit("store", "shared.txt", "store side\n")
        git(self.repo, "config", "submodule.recurse", "true")
        seen.unlink(missing_ok=True)
        self.apply()
        stored = self.edges.listed()[0]
        self.assertEqual((stored["result"], stored["files"]), ("conflict", ["shared.txt"]))
        self.assertEqual(git(self.repo, "rev-parse", "store"), tip)
        self.assertEqual((self.store_tree / "inner" / "a.txt").read_text(encoding="utf-8"), "b\n")
        self.assertFalse(seen.exists())

    def test_settings_that_name_a_program_or_another_folder_make_every_target_wait(self):
        self.link(("iam", "store"), ("iam", "ha"))
        self.commit("iam", "iam.txt", "iam\n")
        for name in ("filter.probe.smudge", "merge.probe.driver", "hook.probe.command", "gpg.program", "gpg.ssh.program", "core.worktree"):
            with self.subTest(name=name):
                git(self.repo, "config", name, ".." if name == "core.worktree" else "true")
                self.apply()
                self.assertEqual({(e["result"], name in e["reason"]) for e in self.edges.listed()}, {("waiting", True)})
                git(self.repo, "config", "--unset", name)
        self.apply()
        self.assertEqual(set(self.results().values()), {"merged"})

    def test_a_listed_worktree_of_another_repository_is_left_alone(self):
        self.link(("iam", "store"))
        self.commit("iam", "iam.txt", "iam\n")
        other = self.base / "other"
        git(self.base, "clone", "--quiet", "--branch", "store", str(self.repo), str(other))
        git(other, "branch", "iam", "origin/iam")
        entry = Path(git(self.store_tree, "rev-parse", "--absolute-git-dir")) / "gitdir"
        entry.write_text(f"{other / '.git'}\n", encoding="utf-8")
        before = git(other, "rev-parse", "HEAD")
        self.apply()
        self.assertEqual(self.results(), {("iam", "store"): "waiting"})
        self.assertEqual(git(other, "rev-parse", "HEAD"), before)

    def test_a_temporary_worktree_is_removed_after_a_merge_and_after_a_failure(self):
        self.link(("iam", "ha"))
        self.commit("iam", "iam.txt", "iam\n")
        scratch = self.base / "scratch"
        scratch.mkdir()
        listed = git(self.repo, "worktree", "list", "--porcelain")
        with mock.patch.object(tempfile, "tempdir", str(scratch)), mock.patch.object(self.flow.merging, "merge_in", side_effect=RuntimeError("boom")), self.assertRaises(RuntimeError):
            self.apply()
        self.assertEqual(list(scratch.iterdir()), [])
        self.assertEqual(git(self.repo, "worktree", "list", "--porcelain"), listed)
        with mock.patch.object(tempfile, "tempdir", str(scratch)):
            self.apply()
        self.assertEqual(self.results(), {("iam", "ha"): "merged"})
        self.assertEqual(list(scratch.iterdir()), [])
        self.assertEqual(git(self.repo, "worktree", "list", "--porcelain"), listed)

    def test_a_conflict_in_a_temporary_worktree_is_aborted_and_cleaned_up(self):
        self.link(("iam", "ha"))
        self.commit("iam", "shared.txt", "iam side\n")
        tip = self.commit("ha", "shared.txt", "ha side\n")
        listed = git(self.repo, "worktree", "list", "--porcelain")
        self.apply()
        self.assertEqual(self.edges.listed()[0]["files"], ["shared.txt"])
        self.assertEqual(git(self.repo, "rev-parse", "ha"), tip)
        self.assertEqual(git(self.repo, "worktree", "list", "--porcelain"), listed)
        self.assertEqual(len(self.ran), 1)


class TestScript(FixtureCase):
    def test_add_refuses_with_exit_2_and_mirrors_the_pull_list(self):
        self.assertEqual(self.cli("add", "--repo", str(self.further_tree), "--from", "iam", "--to", "store")[0], 0)
        self.assertEqual(self.cli("add", "--repo", str(self.repo), "--from", "store", "--to", "further")[0], 0)
        for source, target in (("iam", "store"), ("further", "iam"), ("ha", "ha")):
            with self.subTest(source=source, target=target):
                code, output = self.cli("add", "--repo", str(self.repo), "--from", source, "--to", target)
                self.assertEqual(code, 2, output)
        mirrored = json.loads((self.pkgmgr.parent / "flows.json").read_text(encoding="utf-8"))
        self.assertEqual(mirrored, {str(self.store_tree): {"pull": ["iam"], "push": []}, str(self.further_tree): {"pull": ["store"], "push": []}})
        code, output = self.cli("list", "--json")
        listed = json.loads(output)["edges"]
        self.assertEqual([(e["repo"], e["from"], e["to"], e["mirrored"], e["result"], e["files"]) for e in listed],
                         [(str(self.repo), "iam", "store", True, None, []), (str(self.repo), "store", "further", True, None, [])])
        self.commit("iam", "iam.txt", "iam\n")
        with mock.patch.object(self.flow, "queue_jobs", lambda: [{"id": "q-1", "workdir": str(self.store_tree)}]):
            code, output = self.cli("status", "--json")
        live = [row["live"] for row in json.loads(output)["edges"]]
        self.assertEqual([(row["behind"], row["worktree"]) for row in live], [(1, str(self.store_tree)), (0, str(self.further_tree))])
        self.assertIn("queue job q-1", live[0]["busy"])
        self.assertEqual(self.cli("remove", "--repo", str(self.repo), "--from", "iam", "--to", "store")[0], 0)
        self.assertEqual(json.loads((self.pkgmgr.parent / "flows.json").read_text(encoding="utf-8"))[str(self.store_tree)]["pull"], [])
        self.assertEqual(self.cli("remove", "--repo", str(self.repo), "--from", "iam", "--to", "store")[0], 2)

    def test_the_hook_nudges_only_for_a_source_branch_and_never_replaces_a_hook_of_the_repository(self):
        code, output = self.cli("add", "--repo", str(self.repo), "--from", "iam", "--to", "store")
        self.assertEqual(code, 0, output)
        self.assertIn("installed:", output)
        hook = self.repo / ".git" / "hooks" / self.flow.HOOK
        self.assertTrue(os.access(hook, os.X_OK))
        self.assertEqual((self.repo / ".git" / self.flow.SOURCES).read_text(encoding="utf-8"), "iam\n")
        fake = self.base / "fake-bin"
        stub("skills/flow-systemctl.sh", fake / "systemctl")
        with mock.patch.dict(os.environ, {"PATH": f"{fake}:{os.environ['PATH']}"}):
            self.commit("ha", "ha.txt", "ha\n")
            self.assertFalse((fake / "nudged").exists())
            self.commit("iam", "iam.txt", "iam\n")
        self.assertEqual((fake / "nudged").read_text(encoding="utf-8").split(), ["--user", "start", "--no-block", self.flow.UNIT])
        foreign = stub("exit/0.sh", hook).read_bytes()
        self.assertIn("kept:", self.flow.hook_state(self.repo, self.edges.listed()))
        self.assertEqual(hook.read_bytes(), foreign)
        hook.unlink()
        git(self.repo, "config", "core.hooksPath", ".githooks")
        self.assertIn("core.hooksPath", self.flow.hook_state(self.repo, self.edges.listed()))
        self.assertFalse(hook.exists())
        self.assertFalse((self.repo / ".githooks").exists())

    def test_apply_consumes_run_now_jobs_and_refuses_a_second_run(self):
        jobs = self.state / flows.FLOWS_SPOOL / "jobs"
        jobs.mkdir(parents=True)
        (jobs / "a.json").write_text("{}", encoding="utf-8")
        with mock.patch.object(self.flow, "host_of", lambda args: self.host):
            code, output = self.cli("apply", "--json", "--jobs", str(jobs))
            self.assertEqual((code, json.loads(output)["requested"]), (0, 1), output)
            self.assertEqual(list(jobs.iterdir()), [])
            with (self.state / self.flow.LOCK).open("a", encoding="utf-8") as held:
                self.flow.fcntl.flock(held, self.flow.fcntl.LOCK_EX)
                self.assertEqual(self.cli("apply")[0], self.flow.BUSY)

    def test_a_hub_older_than_the_skill_is_refused_before_anything_merges(self):
        self.link(("iam", "further"))
        self.commit("iam", "iam.txt", "iam\n")
        tip = git(self.repo, "rev-parse", "further")
        older = self.base / "hub"
        shutil.copytree(HUB / "kvb_orchestrator", older / "kvb_orchestrator", ignore=shutil.ignore_patterns("__pycache__"))
        module = older / "kvb_orchestrator" / "flows.py"
        module.write_text(module.read_text(encoding="utf-8").replace("class Run:", "class Former:"), encoding="utf-8")
        err = io.StringIO()
        with mock.patch.dict(sys.modules), mock.patch.object(sys, "path", list(sys.path)), mock.patch.object(self.flow, "host_of", lambda args: self.host):
            for name in [name for name in sys.modules if name.partition(".")[0] == "kvb_orchestrator"]:
                del sys.modules[name]
            with contextlib.redirect_stderr(err), contextlib.suppress(AttributeError):
                self.assertEqual(self.flow.main(["apply", "--state", str(self.state), "--hub", str(older), "--pkgmgr", str(self.pkgmgr)]), 1)
        self.assertEqual(git(self.repo, "rev-parse", "further"), tip)
        self.assertEqual(err.getvalue(), f"flow: {older} holds an older kvb_orchestrator/flows.py than this script; run 'make install'\n")

    def test_a_missing_state_directory_is_named_not_created(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.flow.main(["list", "--state", str(self.base / "absent"), "--hub", str(HUB)])
        self.assertEqual(code, 1)
        self.assertIn("does not exist", err.getvalue())
        self.assertFalse((self.base / "absent").exists())


if __name__ == "__main__":
    unittest.main()
