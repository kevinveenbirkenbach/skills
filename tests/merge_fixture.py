from __future__ import annotations

import argparse
import importlib
import json
import os
import secrets
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fixture_rules import rules_dir
from hub_support import GIT_ENV, ORIGIN, key
from test_hub_operator_tasks import git

approval = importlib.import_module("approval")
committing = importlib.import_module("committing")
signing = importlib.import_module("signing")
staged_diff = importlib.import_module("staged_diff")
staged_tree = importlib.import_module("staged_tree")

PORT = 8737
MERGED = "Merge side"
URL = "https://github.com/example-owner/example-repo"
IDENTITY = {"user.name": "Operator", "user.email": "operator@example.invalid"}


def config(name: str) -> str:
    return IDENTITY.get(name, "")


class MergeFixture(unittest.TestCase):
    """Attributes:
        repo: the working directory, a repository whose main merges side,
            the merge in progress with conf.txt resolved and staged as tree.
        ledger, allowlist: an empty commit ledger and the upstream
            allowlist beside it, which lists URL alone.
    """

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="merge-resolution-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(os.path.realpath(scratch.name))
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.write("conf.txt", "a\nb\nc\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        git(self.repo, "switch", "-q", "-c", "side")
        self.write("conf.txt", "a\nside\nc\n")
        self.write("side.txt", "brought by side\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "side")
        self.side = self.head()
        git(self.repo, "switch", "-q", "main")
        self.write("conf.txt", "a\nmain\nc\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "main")
        self.main = self.head()
        self.parents = f"{self.main} {self.side}"
        subprocess.run(["git", "merge", "-q", "--no-ff", "--no-commit", "side"], cwd=self.repo, env={**os.environ, **GIT_ENV}, capture_output=True, check=False)
        self.write("conf.txt", "a\nresolved\nc\n")
        git(self.repo, "add", "conf.txt")
        self.tree = git(self.repo, "write-tree").strip()
        self.ledger = self.root / "state" / "commits.json"
        self.allowlist = self.ledger.with_name("upstreams.json")
        self.ledger.parent.mkdir()
        self.allowlist.write_text(json.dumps([URL]), encoding="utf-8")
        self.signer, self.approvers = key(-7, "main"), self.root / "approvers.json"
        self.signer.pin(self.approvers, ORIGIN)
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.repo)
        self.masking = rules_dir(self.root)
        for patch in (mock.patch.object(approval, "APPROVERS_ROOT", self.root), mock.patch.object(approval, "REPLAY_ROOT", self.root / "approvals"),
                      mock.patch.object(staged_diff, "CACHE", self.root / "rules-cache.json")):
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, name: str, text: str) -> None:
        (self.repo / name).write_text(text, encoding="utf-8")

    def head(self) -> str:
        return git(self.repo, "rev-parse", "HEAD").strip()

    def approve(self, *commits: str) -> None:
        for commit in commits:
            self.approved_in("", commit)

    def approved_in(self, view: str, commit: str) -> None:
        _, tree, parents = staged_tree.committed(self.repo, commit)
        committing.record_commit(self.ledger, commit, tree, parents, "main", committing.repository(self.repo), "review 0123456789abcdef", view, "")

    def commit_tree(self, parents: list[str], name: str, text: str) -> str:
        """Returns:
            A commit made with git commit-tree, never through a card, on
            parents, whose tree is the first parent's with name holding
            text.
        """
        env = {**os.environ, **GIT_ENV}
        blob = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=self.repo, env=env, input=text, capture_output=True, text=True, check=True).stdout.strip()
        listing = git(self.repo, "ls-tree", parents[0]) + f"100644 blob {blob}\t{name}\n"
        tree = subprocess.run(["git", "mktree"], cwd=self.repo, env=env, input=listing, capture_output=True, text=True, check=True).stdout.strip()
        return git(self.repo, "commit-tree", tree, *(word for parent in parents for word in ("-p", parent)), "-m", name).strip()

    def view_of(self, second: str, upstream: str = "") -> tuple[str, str]:
        return staged_tree.reviewed_view(self.repo, f"{self.main} {second}", self.ledger, upstream)

    def merged(self) -> str:
        git(self.repo, "commit", "-q", "-m", MERGED)
        return self.head()

    def paths(self, view: str) -> list[str]:
        diff, _, _ = staged_tree.reviewed_diff(self.repo, self.tree, self.parents, view, self.masking)
        return [entry["path"] for entry in diff]

    def requested(self, commit: str, upstream: str | None = None, remote: str = "", branch: str | None = None) -> dict:
        """Args:
            upstream: the --upstream URL, None for none.
            remote: the head its git ls-remote gives, read only for exactly
                upstream and branch.
            branch: the --upstream-branch, None for none.
        """
        notes = self.root / "notes.txt"
        notes.write_text("notes\n", encoding="utf-8")
        args = argparse.Namespace(commit=commit, message=None, notes=notes, row=None, title="Merge side", page=self.root / "page.html", gate="pass", score="", agent="Skills", upstream=upstream, upstream_branch=branch)
        sent = []

        def read(url: str, asked: str) -> str:
            self.assertEqual((url, asked), (upstream, branch or ""))
            return remote

        with (mock.patch.object(approval, "prepared", lambda body: sent.append(body) or {}), mock.patch.object(staged_tree, "remote_head", read),
              mock.patch.object(staged_tree, "ls_remote", side_effect=AssertionError("git ls-remote ran past the stubbed remote_head"))):
            approval.request_review(args, self.masking, self.ledger)
        return json.loads(sent[0])["params"]["arguments"]

    def card(self, review_id: str, fields: dict, drawn: str) -> Path:
        """Args:
            fields: what the card shows and the signature binds, over the
                honest tree, parents, view RESOLUTION and message MERGED.
            drawn: the view its diff is drawn in.

        Returns:
            The approved review record approval.py record or commit reads
            with --record.
        """
        shown = {"tree": self.tree, "parent": self.parents, "view": signing.RESOLUTION, "message": MERGED, **fields}
        salt = secrets.token_hex(32)
        diff, sealed, files = staged_tree.reviewed_diff(self.repo, self.tree, self.parents, drawn, self.masking)
        digest = signing.review_digest(diff, sealed, files, salt, staged_diff.rules_digest(self.masking), shown["message"], shown["parent"], shown["view"], shown.get("upstream", ""))
        common = git(self.repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        item = signing.review_item(review_id, common, str(self.repo), "main", shown["tree"], digest)
        proof = self.signer.proof(signing.approval_payload([signing.item_hash(item)], secrets.token_hex(16), int(time.time()) + 600), ORIGIN)
        record = self.root / f"record-{len(list(self.root.glob('record-*')))}.json"
        record.write_text(json.dumps({"id": review_id, "status": "approved", **shown, "diff_sha256": digest, "salt": salt, "proof": proof}), encoding="utf-8")
        return record

    def args(self, review_id: str, record: Path, commit: str) -> argparse.Namespace:
        return argparse.Namespace(port=PORT, approvers=self.approvers, replay=self.root / "approvals" / "commit.json", review=review_id, gate="pass", record=record, commit=commit)

    def clean_merge(self, first: str, second: str) -> str:
        tree = git(self.repo, "merge-tree", "--write-tree", first, second).split()[0]
        return git(self.repo, "commit-tree", tree, "-p", first, "-p", second, "-m", "clean").strip()
