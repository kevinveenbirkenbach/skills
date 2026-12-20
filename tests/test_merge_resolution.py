from __future__ import annotations

import argparse
import contextlib
import importlib
import io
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
from kvb_orchestrator import diffs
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


class TestMergeResolution(unittest.TestCase):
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

    def requested(self, commit: str, upstream: str | None = None, remote: str = "") -> dict:
        """Args:
            upstream: the --upstream URL, None for none.
            remote: the head its git ls-remote gives.
        """
        notes = self.root / "notes.txt"
        notes.write_text("notes\n", encoding="utf-8")
        args = argparse.Namespace(commit=commit, message=None, notes=notes, row=None, title="Merge side", page=self.root / "page.html", gate="pass", score="", agent="Skills", upstream=upstream)
        sent = []
        with mock.patch.object(approval, "prepared", lambda body: sent.append(body) or {}), mock.patch.object(approval, "remote_head", lambda url: remote):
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

    def test_the_resolution_view_is_drawn_only_when_both_parents_are_approved_commits_of_the_ledger(self):
        self.approve(self.main)
        self.assertEqual(staged_tree.reviewed_view(self.repo, self.parents, self.ledger, ""), ("", self.side))
        self.assertEqual(self.paths(""), ["conf.txt", "side.txt"])
        committing.record_commit(self.ledger, self.side, self.tree, self.main, "main", committing.repository(self.repo), "review 0123456789abcdef", "", "")
        self.assertEqual(staged_tree.reviewed_view(self.repo, self.parents, self.ledger, ""), ("", self.side))
        _, tree, parents = staged_tree.committed(self.repo, self.side)
        committing.record_commit(self.ledger, self.side, tree, parents, "side", str(self.root / "other-clone" / ".git"), "review 0123456789abcdef", "", "")
        self.assertEqual(staged_tree.reviewed_view(self.repo, self.parents, self.ledger, ""), (signing.RESOLUTION, ""))
        self.assertEqual(staged_tree.reviewed_view(self.repo, self.main, self.ledger, ""), ("", ""))
        diff, _, _ = staged_tree.reviewed_diff(self.repo, self.tree, self.parents, signing.RESOLUTION, self.masking)
        self.assertEqual([entry["path"] for entry in diff], ["conf.txt"])
        self.assertIn(f"-<<<<<<< {self.main}", diff[0]["patch"].splitlines())
        self.assertIn("+resolved", diff[0]["patch"].splitlines())
        self.assertEqual(staged_tree.reviewed_diff(self.repo, self.tree, self.parents, signing.RESOLUTION, self.masking)[0], diff)

    def test_an_approved_child_of_an_unreviewed_commit_never_earns_the_resolution_view_so_the_full_view_shows_it(self):
        self.approve(self.main)
        base = git(self.repo, "rev-parse", f"{self.main}~1").strip()
        unreviewed = self.commit_tree([base], "evil.txt", "never shown\n")
        child = self.commit_tree([unreviewed], "harmless.txt", "shown\n")
        self.approve(child)
        self.assertEqual(self.view_of(child), ("", unreviewed))
        tree = git(self.repo, "merge-tree", "--write-tree", self.main, child).split()[0]
        diff, _, _ = staged_tree.reviewed_diff(self.repo, tree, f"{self.main} {child}", "", self.masking)
        self.assertIn("evil.txt", [entry["path"] for entry in diff])

    def test_a_second_side_of_approved_commits_earns_the_resolution_view_and_names_its_first_gap(self):
        self.approve(self.main)
        base = git(self.repo, "rev-parse", f"{self.main}~1").strip()
        first = self.commit_tree([base], "a.txt", "a\n")
        second = self.commit_tree([first], "b.txt", "b\n")
        self.approve(second)
        self.assertEqual(self.view_of(second), ("", first))
        self.approve(first)
        self.assertEqual(self.view_of(second), (signing.RESOLUTION, ""))

    def test_an_inner_merge_covers_its_second_parent_in_the_full_view_and_recurses_in_the_resolution_view(self):
        self.approve(self.main)
        base = git(self.repo, "rev-parse", f"{self.main}~1").strip()
        brought = self.commit_tree([base], "brought.txt", "brought\n")
        own = self.commit_tree([base], "own.txt", "own\n")
        inner = self.commit_tree([own, brought], "brought.txt", "brought\n")
        self.approve(own)
        self.approved_in("", inner)
        self.assertEqual(self.view_of(inner), (signing.RESOLUTION, ""))
        self.approved_in(signing.RESOLUTION, inner)
        self.assertEqual(self.view_of(inner), ("", brought))
        self.approve(brought)
        self.assertEqual(self.view_of(inner), (signing.RESOLUTION, ""))

    def test_request_commit_sends_the_existing_merge_in_the_view_its_parents_earn(self):
        commit = self.merged()
        self.approve(self.main)
        full = self.requested(commit)
        self.approve(self.side)
        resolution = self.requested(commit)
        self.assertEqual((full["parent"], full["tree"], full["message"], "view" in full), (self.parents, self.tree, MERGED, False))
        self.assertEqual([entry["path"] for entry in full["diff"]], ["conf.txt", "side.txt"])
        self.assertEqual((resolution["parent"], resolution["view"], [entry["path"] for entry in resolution["diff"]]), (self.parents, signing.RESOLUTION, ["conf.txt"]))
        with self.assertRaisesRegex(signing.Refused, "never both"):
            approval.request_review(argparse.Namespace(commit=commit, message=self.root / "notes.txt", notes=self.root / "notes.txt", row=None, upstream=None), self.masking, self.ledger)

    def test_record_puts_the_existing_commit_in_the_ledger_after_a_card_on_its_exact_tree_parents_and_view(self):
        commit = self.merged()
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "later")
        later = self.head()
        self.approve(self.main, self.side)
        record = self.card("c" * 16, {}, signing.RESOLUTION)
        done = approval.record_reviewed(self.args("c" * 16, record, commit[:12]), self.masking, self.ledger)
        self.assertTrue(done.startswith(f"recorded {commit}"), done)
        known = committing.recorded_commits(self.ledger)
        self.assertEqual(known[commit], {"tree": self.tree, "parent": self.parents, "branch": "main", "repo": committing.repository(self.repo), "source": f"review {'c' * 16}", "view": signing.RESOLUTION})
        self.assertEqual(self.head(), later)
        with self.assertRaisesRegex(signing.Refused, "already used"):
            approval.record_reviewed(self.args("c" * 16, record, commit), self.masking, self.ledger)

    def test_record_refuses_another_tree_parents_message_or_view_and_consumes_nothing(self):
        commit = self.merged()
        self.approve(self.main, self.side)
        review_id = "d" * 16
        refused = {
            "tree": ({"tree": git(self.repo, "rev-parse", f"{self.main}^{{tree}}").strip()}, signing.RESOLUTION, commit, "not the reviewed tree"),
            "commit": ({}, signing.RESOLUTION, self.main, "not the reviewed tree"),
            "parents": ({"parent": self.main}, signing.RESOLUTION, commit, "the commit records parents"),
            "message": ({"message": "Merge other"}, signing.RESOLUTION, commit, "another message"),
            "full view card": ({"view": ""}, "", commit, "shows the first-parent view"),
            "resolution diff shown as full": ({"view": ""}, signing.RESOLUTION, commit, "shows the first-parent view"),
            "full diff shown as resolution": ({}, "", commit, "not the diff the operator was shown"),
        }
        for name, (fields, drawn, recorded, reason) in refused.items():
            with self.subTest(case=name), self.assertRaisesRegex(signing.Refused, reason):
                approval.record_reviewed(self.args(review_id, self.card(review_id, fields, drawn), recorded), self.masking, self.ledger)
        self.assertNotIn(commit, committing.recorded_commits(self.ledger))
        approval.record_reviewed(self.args(review_id, self.card(review_id, {}, signing.RESOLUTION), commit), self.masking, self.ledger)
        self.assertIn(commit, committing.recorded_commits(self.ledger))

    def test_a_merge_in_progress_commits_under_the_resolution_view_and_keeps_both_parents(self):
        self.approve(self.main, self.side)
        with self.assertRaisesRegex(signing.Refused, "shows the first-parent view"):
            approval.commit_reviewed(self.args("e" * 16, self.card("e" * 16, {"view": ""}, ""), ""), self.masking, config, self.ledger)
        done = approval.commit_reviewed(self.args("f" * 16, self.card("f" * 16, {}, signing.RESOLUTION), ""), self.masking, config, self.ledger)
        commit = git(self.repo, "rev-parse", "main").strip()
        self.assertTrue(done.startswith(f"committed {commit}"), done)
        self.assertEqual(git(self.repo, "rev-list", "--parents", "-n", "1", commit).split(), [commit, self.main, self.side])
        self.assertEqual(committing.recorded_commits(self.ledger)[commit]["parent"], self.parents)

    def test_an_upstream_ancestor_needs_no_ledger_entry_and_a_forged_remote_ref_counts_for_nothing(self):
        later = self.commit_tree([self.side], "later.txt", "later\n")
        both = self.commit_tree([self.main, self.side], "both.txt", "both\n")
        self.assertEqual(staged_tree.reviewed_view(self.repo, self.parents, self.ledger, f"{URL} {later}"), (signing.UPSTREAM_VIEW, ""))
        self.assertEqual(staged_tree.reviewed_view(self.repo, self.parents, self.ledger, f"{URL} {both}"), (signing.RESOLUTION, ""))
        self.approve(self.main)
        self.assertEqual(self.view_of(self.side), ("", self.side))
        self.assertEqual(self.view_of(self.side, f"{URL} {self.side}"), (signing.RESOLUTION, ""))
        self.assertEqual(self.view_of(self.side, f"{URL} {later}"), (signing.RESOLUTION, ""))
        self.assertEqual(self.view_of(later, f"{URL} {self.side}"), ("", later))
        with self.assertRaisesRegex(signing.Refused, f"fetch {URL} first"):
            self.view_of(self.side, f"{URL} {'0' * 40}")
        commit = self.merged()
        git(self.repo, "update-ref", "refs/remotes/origin/main", self.side)
        forged = self.requested(commit, URL, self.main)
        self.assertEqual(("view" in forged, "upstream" in forged, sorted(entry["path"] for entry in forged["diff"])), (False, False, ["conf.txt", "side.txt"]))
        honest = self.requested(commit, URL, self.side)
        self.assertEqual((honest["view"], honest["upstream"], [entry["path"] for entry in honest["diff"]]), (signing.RESOLUTION, f"{URL} {self.side}", ["conf.txt"]))

    def test_an_unapproved_first_side_merging_an_upstream_commit_is_drawn_against_that_commit_and_commits(self):
        later = self.commit_tree([self.side], "later.txt", "later\n")
        upstream = f"{URL} {later}"
        self.assertEqual(staged_tree.reviewed_view(self.repo, self.parents, self.ledger, ""), ("", self.main))
        self.assertEqual(staged_tree.reviewed_view(self.repo, self.parents, self.ledger, upstream), (signing.UPSTREAM_VIEW, ""))
        self.assertEqual(staged_tree.reviewed_view(self.repo, f"{self.main} {later}", self.ledger, f"{URL} {self.side}"), ("", self.main))
        self.assertEqual(sorted(self.paths(signing.UPSTREAM_VIEW)), sorted(git(self.repo, "diff", "--name-only", self.side, self.tree).split()))
        self.assertNotEqual(self.paths(signing.UPSTREAM_VIEW), self.paths(""))
        record = self.card("b" * 16, {"view": signing.UPSTREAM_VIEW, "upstream": upstream}, signing.UPSTREAM_VIEW)
        forged = self.card("c" * 16, {"view": signing.UPSTREAM_VIEW, "upstream": f"{URL} {self.main}"}, signing.UPSTREAM_VIEW)
        with mock.patch.object(staged_tree, "remote_head", lambda url: self.main), self.assertRaises(signing.Refused):
            approval.commit_reviewed(self.args("c" * 16, forged, ""), self.masking, config, self.ledger)
        self.assertEqual(git(self.repo, "rev-parse", "main").strip(), self.main)
        with mock.patch.object(staged_tree, "remote_head", lambda url: later):
            done = approval.commit_reviewed(self.args("b" * 16, record, ""), self.masking, config, self.ledger)
        commit = git(self.repo, "rev-parse", "main").strip()
        self.assertTrue(done.startswith(f"committed {commit}"), done)
        self.assertEqual(committing.recorded_commits(self.ledger)[commit]["view"], signing.UPSTREAM_VIEW)

    def test_a_bound_upstream_holds_while_the_remote_head_descends_from_it_and_fails_closed_otherwise(self):
        commit = self.merged()
        self.approve(self.main)
        bound = {"upstream": f"{URL} {self.side}"}
        later = self.commit_tree([self.side], "later.txt", "later\n")
        rewound = git(self.repo, "rev-parse", f"{self.main}~1").strip()

        def offline(url: str) -> str:
            raise signing.Refused(f"git ls-remote {url} failed: offline")

        cases = {"unchanged": (lambda url: self.side, ""), "moved on": (lambda url: later, ""), "rewound": (lambda url: rewound, "does not descend"),
                 "not fetched": (lambda url: "0" * 40, "which is not here"), "network error": (offline, "offline")}
        for number, (name, (remote, reason)) in enumerate(cases.items()):
            review_id = f"{number:x}" * 16
            with self.subTest(case=name), mock.patch.object(staged_tree, "remote_head", remote):
                record = self.card(review_id, bound, signing.RESOLUTION)
                args = self.args(review_id, record, commit)
                if reason:
                    with self.assertRaisesRegex(signing.Refused, reason):
                        approval.verified(args, self.masking, self.ledger, commit)
                else:
                    self.assertEqual(approval.verified(args, self.masking, self.ledger, commit)[2], self.parents)
        with mock.patch.object(staged_tree, "remote_head", lambda url: later):
            dropped = self.card("a" * 16, {}, signing.RESOLUTION)
            with self.assertRaisesRegex(signing.Refused, "shows the resolution view, the ledger now gives the first-parent view"):
                approval.verified(self.args("a" * 16, dropped, commit), self.masking, self.ledger, commit)
            swapped = self.card("b" * 16, bound, signing.RESOLUTION)
            swapped.write_text(json.dumps({**json.loads(swapped.read_text(encoding="utf-8")), "upstream": f"{URL} {later}"}), encoding="utf-8")
            with self.assertRaisesRegex(signing.Refused, "not the diff the operator was shown"):
                approval.verified(self.args("b" * 16, swapped, commit), self.masking, self.ledger, commit)
        self.assertNotIn(commit, committing.recorded_commits(self.ledger))

    def test_remote_head_reads_only_a_github_url_outside_any_repository_and_refuses_every_failure(self):
        head = "ab" * 20
        for url in ("https://example.com/owner/repo", "https://github.com/owner/repo/../other", "file:///tmp/repo", "git@github.com:owner/repo", "https://github.com/owner/repo extra"):
            with self.subTest(url=url), mock.patch.object(subprocess, "run") as run, self.assertRaisesRegex(signing.Refused, "no https://github.com"):
                staged_tree.remote_head(url)
            run.assert_not_called()
        answers = {"exit 128": subprocess.CompletedProcess([], 128, b"", b"fatal: unable to access"), "no head": subprocess.CompletedProcess([], 0, b"", b""),
                   "garbage": subprocess.CompletedProcess([], 0, b"refs/heads/main\tHEAD\n", b""), "unreachable": OSError("network is unreachable"),
                   "a ref ending in HEAD": subprocess.CompletedProcess([], 0, f"{head}\trefs/heads/HEAD\n{head}\trefs/remotes/fork/HEAD\n".encode(), b""),
                   "timeout": subprocess.TimeoutExpired("git", staged_tree.REMOTE_SECONDS)}
        for name, answer in answers.items():
            with self.subTest(case=name), mock.patch.object(subprocess, "run", side_effect=[answer]), self.assertRaisesRegex(signing.Refused, f"git ls-remote {URL}"):
                staged_tree.remote_head(URL)
        listed = f"{'cd' * 20}\trefs/heads/HEAD\n{head}\tHEAD\n"
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, listed.encode(), b"")) as run:
            self.assertEqual(staged_tree.remote_head(URL), head)
        command, options = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual((command[-3:], options["cwd"], options["env"]["GIT_TERMINAL_PROMPT"]), (["ls-remote", URL, "HEAD"], "/", "0"))
        self.assertIn("protocol.allow=never", command)

    def test_remote_head_takes_its_tls_trust_from_the_system_never_from_the_callers_environment(self):
        hostile = {"SSL_CERT_FILE": "/tmp/forged.pem", "SSL_CERT_DIR": "/tmp/forged", "GIT_SSL_CAINFO": "/tmp/forged.pem", "GIT_SSL_CAPATH": "/tmp/forged",
                   "GIT_SSL_NO_VERIFY": "1", "CURL_CA_BUNDLE": "/tmp/forged.pem", "REQUESTS_CA_BUNDLE": "/tmp/forged.pem", "GIT_CONFIG_COUNT": "1",
                   "GIT_CONFIG_KEY_0": "http.sslVerify", "GIT_CONFIG_VALUE_0": "false", "GIT_CONFIG_PARAMETERS": "'http.sslverify'='false'", "GIT_DIR": "/tmp/forged.git"}
        proxies = {"HTTPS_PROXY": "http://proxy.invalid:3128", "HTTP_PROXY": "http://proxy.invalid:3128", "ALL_PROXY": "http://proxy.invalid:3128", "NO_PROXY": "localhost"}
        answer = subprocess.CompletedProcess([], 0, f"{'ab' * 20}\tHEAD\n".encode(), b"")
        with mock.patch.dict(os.environ, {**hostile, **proxies}), mock.patch.object(subprocess, "run", return_value=answer) as run:
            staged_tree.remote_head(URL)
        command, env = run.call_args.args[0], run.call_args.kwargs["env"]
        self.assertEqual([key for key in hostile if key in env], [])
        self.assertEqual({key: env.get(key) for key in proxies}, proxies)
        self.assertLessEqual({key for key in env if key.startswith("GIT_")}, {*staged_diff.FIXED_ENV, "GIT_TERMINAL_PROMPT"})
        self.assertLess(command.index("http.sslVerify=true"), command.index("ls-remote"))
        bundles = [word for word in command if word.startswith("http.sslCAInfo=")]
        self.assertEqual(bundles, [f"http.sslCAInfo={bundle}" for bundle in staged_tree.CA_BUNDLES if os.path.isfile(bundle)][:1])

    def test_remote_head_sends_the_proxy_credentials_with_the_first_connect_only_when_a_proxy_is_set(self):
        answer = subprocess.CompletedProcess([], 0, f"{'ab' * 20}\tHEAD\n".encode(), b"")
        cleared = {key: "" for key in staged_tree.PROXY_ENV}
        for name, proxies, expected in (("proxy", {"HTTPS_PROXY": "http://user:secret@proxy.invalid:3128"}, ["http.proxyAuthMethod=basic"]), ("no proxy", {}, [])):
            with self.subTest(case=name), mock.patch.dict(os.environ, cleared), mock.patch.object(subprocess, "run", return_value=answer) as run:
                for key in cleared:
                    os.environ.pop(key)
                os.environ.update(proxies)
                staged_tree.remote_head(URL)
                command = run.call_args.args[0]
                self.assertEqual([word for word in command if word.startswith("http.proxyAuthMethod")], expected)
                if expected:
                    self.assertLess(command.index(expected[0]), command.index("ls-remote"))

    def test_an_upstream_counts_only_when_the_operators_allowlist_beside_the_ledger_names_it(self):
        commit = self.merged()
        self.approve(self.main)
        stranger = "https://github.com/stranger/core"
        listings = {"a stranger's fork": json.dumps([stranger]), "missing": None, "no JSON": "[", "no list": json.dumps({URL: True}), "no strings": json.dumps([[URL]]),
                    "another spelling": json.dumps([f"{URL}.git", f"{URL}/"])}
        for name, listing in listings.items():
            with self.subTest(case=name):
                self.allowlist.unlink(missing_ok=True)
                if listing is not None:
                    self.allowlist.write_text(listing, encoding="utf-8")
                errors = io.StringIO()
                with contextlib.redirect_stderr(errors):
                    shown = self.requested(commit, URL, self.side)
                self.assertEqual(("view" in shown, "upstream" in shown, sorted(entry["path"] for entry in shown["diff"])), (False, False, ["conf.txt", "side.txt"]))
                self.assertIn(str(self.allowlist), errors.getvalue())
        self.allowlist.write_text(json.dumps([stranger, URL]), encoding="utf-8")
        self.assertEqual(self.requested(commit, URL, self.side)["upstream"], f"{URL} {self.side}")
        record = self.card("a" * 16, {"upstream": f"{URL} {self.side}"}, signing.RESOLUTION)
        self.allowlist.write_text(json.dumps([stranger]), encoding="utf-8")
        with mock.patch.object(staged_tree, "remote_head", lambda url: self.side):
            with self.assertRaisesRegex(signing.Refused, f"not in the allowlist {self.allowlist}"):
                approval.record_reviewed(self.args("a" * 16, record, commit), self.masking, self.ledger)
            self.assertNotIn(commit, committing.recorded_commits(self.ledger))
            self.allowlist.write_text(json.dumps([URL]), encoding="utf-8")
            approval.record_reviewed(self.args("a" * 16, record, commit), self.masking, self.ledger)
        self.assertEqual(committing.recorded_commits(self.ledger)[commit]["upstream"], f"{URL} {self.side}")

    def test_a_clean_merge_without_a_card_is_covered_by_its_closed_side_and_a_resolution_without_a_card_is_a_gap(self):
        self.approve(self.main)
        base = git(self.repo, "rev-parse", f"{self.main}~1").strip()
        own = self.commit_tree([base], "own.txt", "own\n")
        upstream = self.commit_tree([base], "upstream.txt", "upstream\n")
        self.approve(own)
        clean = self.clean_merge(own, upstream)
        top = self.commit_tree([clean], "top.txt", "top\n")
        self.approve(top)
        self.assertEqual(self.view_of(top), ("", upstream))
        self.assertEqual(self.view_of(top, f"{URL} {upstream}"), (signing.RESOLUTION, ""))
        stray = self.commit_tree([base], "stray.txt", "stray\n")
        over = self.commit_tree([self.clean_merge(stray, upstream)], "over.txt", "over\n")
        self.approve(over)
        self.assertEqual(self.view_of(over, f"{URL} {upstream}"), ("", stray))
        resolved = self.commit_tree([own, upstream], "extra.txt", "extra\n")
        above = self.commit_tree([resolved], "above.txt", "above\n")
        self.approve(above)
        self.assertEqual(self.view_of(above, f"{URL} {upstream}"), ("", resolved))
        newer = self.commit_tree([upstream], "newer.txt", "newer\n")
        self.assertEqual(staged_tree.reviewed_view(self.repo, f"{own} {upstream}", self.ledger, f"{URL} {newer}"), (signing.RESOLUTION, ""))
        self.assertEqual(staged_tree.reviewed_view(self.repo, f"{resolved} {newer}", self.ledger, f"{URL} {newer}"), (signing.UPSTREAM_VIEW, ""))
        self.assertEqual(staged_tree.reviewed_view(self.repo, f"{resolved} {newer}", self.ledger, f"{URL} {upstream}"), ("", resolved))
        self.approved_in(signing.RESOLUTION, resolved)
        self.assertEqual(staged_tree.reviewed_view(self.repo, f"{resolved} {newer}", self.ledger, f"{URL} {newer}"), (signing.RESOLUTION, ""))
        self.assertEqual(self.view_of(above, f"{URL} {upstream}"), (signing.RESOLUTION, ""))

    def clean_merge(self, first: str, second: str) -> str:
        tree = git(self.repo, "merge-tree", "--write-tree", first, second).split()[0]
        return git(self.repo, "commit-tree", tree, "-p", first, "-p", second, "-m", "clean").strip()


class TestUpstreamViewRequest(unittest.TestCase):
    def test_the_hub_takes_an_upstream_view_only_with_the_upstream_it_was_verified_in(self):
        named = f"{URL} {'1' * 40}"
        self.assertEqual(diffs.upstream_of({"upstream": named}, signing.UPSTREAM_VIEW), named)
        with self.assertRaisesRegex(diffs.ToolError, "names the upstream"):
            diffs.upstream_of({}, signing.UPSTREAM_VIEW)
        self.assertEqual(diffs.upstream_of({}, signing.RESOLUTION), "")


if __name__ == "__main__":
    unittest.main()
