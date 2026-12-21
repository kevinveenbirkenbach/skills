from __future__ import annotations

import argparse
import importlib
import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from fixture_rules import rules_dir
from hub_case import HubCase
from hub_support import GIT_ENV, PAGE
from kvb_orchestrator import diffs
from kvb_orchestrator.errors import ToolError
from merge_fixture import URL, approval, committing, signing, staged_diff, staged_tree
from test_hub_operator_tasks import git

hub_limits = importlib.import_module("hub_limits")

BRANCH = "feature/iam"
HEAD = "ab" * 20
BROUGHT = 3001
LINES = 12


class TestUpstreamBranchCard(HubCase):
    def line(self) -> tuple[str, str]:
        """Returns:
            (walle, iam): the commits of a repository whose walle merges
            the line iam, which brings BROUGHT files of LINES lines each,
            past the hub's diff cap as a first-parent diff; the merge is in
            progress with the conflict in conf.txt resolved, walle approved
            in the ledger, BRANCH of URL bound to iam in the allowlist
            beside it.
        """
        root = self.outside / "line"
        home = root / "home"
        home.mkdir(parents=True)
        self.env = {**os.environ, **GIT_ENV, "HOME": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude"), "CLAUDE_PROJECT_DIR": str(root)}
        self.repo, self.rules, self.ledger = root / "repo", rules_dir(root), root / "state" / "commits.json"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "walle")
        (self.repo / "conf.txt").write_text("a\nb\nc\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        git(self.repo, "switch", "-q", "-c", "iam")
        (self.repo / "iam").mkdir()
        for number in range(BROUGHT):
            (self.repo / "iam" / f"role-{number:04d}.yml").write_text("".join(f"line {line} of role {number}: {'x' * 60}\n" for line in range(LINES)), encoding="utf-8")
        (self.repo / "conf.txt").write_text("a\niam\nc\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "iam line")
        iam = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "switch", "-q", "walle")
        (self.repo / "conf.txt").write_text("a\nwalle\nc\n", encoding="utf-8")
        git(self.repo, "commit", "-q", "-am", "walle")
        walle = git(self.repo, "rev-parse", "HEAD").strip()
        subprocess.run(["git", "merge", "-q", "--no-ff", "--no-commit", "iam"], cwd=self.repo, env=self.env, capture_output=True, check=False)
        (self.repo / "conf.txt").write_text("a\nresolved\nc\n", encoding="utf-8")
        git(self.repo, "add", "conf.txt")
        self.ledger.parent.mkdir()
        _, tree, parents = staged_tree.committed(self.repo, walle)
        committing.record_commit(self.ledger, walle, tree, parents, "walle", committing.repository(self.repo), "review 0123456789abcdef", "", "")
        self.ledger.with_name("upstreams.json").write_text(json.dumps([URL, f"{URL} {BRANCH} {iam}"]), encoding="utf-8")
        return walle, iam

    def requested(self, iam: str) -> str:
        """Returns:
            What approval.py request printed for the staged merge with
            --upstream URL --upstream-branch BRANCH, whose head git
            ls-remote names iam, run in the repository.
        """
        message, notes = self.outside / "message.txt", self.outside / "notes.txt"
        message.write_text("Merge IAM into WALL-E\n", encoding="utf-8")
        notes.write_text("🎯 95 💥 3", encoding="utf-8")
        args = argparse.Namespace(port=self.port, title="Merge IAM into WALL-E", page=Path(self.page("line.html", PAGE)), notes=notes, message=message, commit=None,
                                  upstream=URL, upstream_branch=BRANCH, gate="pass", score="🎯 95 💥 3", agent="Skills", row=None)
        here = os.getcwd()
        try:
            with (mock.patch.dict(os.environ, self.env), mock.patch.object(staged_diff, "CACHE", self.outside / "cache.json"),
                  mock.patch.object(staged_tree, "remote_head", lambda url, branch: {(URL, BRANCH): iam}[(url, branch)]),
                  mock.patch.object(staged_tree, "ls_remote", side_effect=AssertionError("git ls-remote ran past the stubbed remote_head"))):
                os.chdir(self.repo)
                return approval.request_review(args, self.rules, self.ledger)
        finally:
            os.chdir(here)

    def test_a_line_merge_bringing_3000_files_from_an_allowlisted_branch_makes_a_card_under_the_cap_in_the_resolution_view(self):
        walle, iam = self.line()
        printed = self.requested(iam)
        self.assertLessEqual(Path(json.loads(printed)["path"]).stat().st_size, hub_limits.DIFF_BODY_LIMIT)
        answer = self.prepared(printed)[0]
        self.assertFalse(answer["isError"], answer)
        review = self.httpd.hub.reviews.get(answer["structuredContent"]["id"])
        self.assertEqual((review["status"], review["view"], review["upstream"], review["parent"]), ("pending", signing.RESOLUTION, f"{URL} {BRANCH} {iam}", f"{walle} {iam}"))
        status, _, body = self.get(f"/api/diffs/review/{review['id']}")
        self.assertEqual(status, 200, body)
        self.assertEqual([(entry["path"], entry["note"]) for entry in json.loads(body)["diff"]], [("conf.txt", "")])
        with mock.patch.dict(os.environ, self.env), mock.patch.object(staged_diff, "CACHE", self.outside / "cache.json"):
            full, _, _ = staged_tree.reviewed_diff(self.repo, review["tree"], review["parent"], "", self.rules)
        self.assertEqual(len(full), BROUGHT + 1)
        self.assertIn(hub_limits.OVER_DIFF, {entry["note"] for entry in full})

    def test_the_hub_takes_an_upstream_branch_only_between_url_and_head_and_beside_a_resolution_view(self):
        for upstream in (f"{URL} {BRANCH} {HEAD}", f"{URL} {HEAD}"):
            with self.subTest(upstream=upstream):
                self.assertEqual(diffs.upstream_of({"upstream": upstream}, signing.RESOLUTION), upstream)
        forms = [f"{URL} {HEAD} {BRANCH}", f"{URL} {BRANCH}", f"{URL} {BRANCH} x {HEAD}", f"{URL}  {HEAD}", f"{URL} {BRANCH}  {HEAD}",
                 *(f"{URL} {branch} {HEAD}" for branch in ("-x", "x*", "x\N{RIGHT-TO-LEFT OVERRIDE}y", "x\ty", "é", ".x", "/x", "a..b", "x.lock", "x/", "a//b", "a/.b", "refs/heads/x", "HEAD"))]
        for upstream in forms:
            with self.subTest(upstream=upstream), self.assertRaises(ToolError):
                diffs.upstream_of({"upstream": upstream}, signing.RESOLUTION)
        with self.assertRaises(ToolError):
            diffs.upstream_of({"upstream": f"{URL} {BRANCH} {HEAD}"}, "")


if __name__ == "__main__":
    unittest.main()
