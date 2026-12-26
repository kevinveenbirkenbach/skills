from __future__ import annotations

import argparse
import base64
import importlib
import json
import os
import secrets
import shlex
import subprocess
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from fixture_rules import message_roots, rules_dir
from hub_support import ORIGIN, key
from stubs import stub
from test_hub_operator_tasks import git, scratch_repo

approval = importlib.import_module("approval")
approving = importlib.import_module("kvb_orchestrator.approving")
committing = importlib.import_module("committing")
permission_hook = importlib.import_module("permission_hook")
pushing = importlib.import_module("pushing")
signing = importlib.import_module("signing")
staged_diff = importlib.import_module("staged_diff")
verifier = importlib.import_module("verifier")

IDENTITY = {"user.name": "Operator", "user.email": "operator@example.invalid"}
WHEN = 1_700_000_000
PORT = 8737
ASKED = "git commit -m 'feat: asked'"
REVIEWED = "feat: reviewed"


def configured(extra: dict[str, str]):
    found = {**IDENTITY, **extra}
    return lambda key: found.get(key, "")


class TestReviewedCommit(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="reviewed-commit-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(os.path.realpath(scratch.name))
        self.repo = scratch_repo(self.root)
        self.tree, self.parent = git(self.repo, "write-tree").strip(), git(self.repo, "rev-parse", "HEAD").strip()
        for patch in (mock.patch.object(approval, "APPROVERS_ROOT", self.root), mock.patch.object(approval, "REPLAY_ROOT", self.root / "approvals")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_reviewed_commit_takes_identity_and_signing_from_the_global_config_only(self):
        planted = stub("planted/mark.sh", self.root / "gpg-planted")
        for name, value in (("user.name", "Mallory"), ("user.email", "mallory@example.invalid"), ("author.name", "Mallory"), ("committer.email", "mallory@example.invalid"),
                            ("gpg.program", str(planted)), ("gpg.ssh.program", str(planted)), ("commit.gpgsign", "true"), ("user.signingkey", "ABCDEF"), ("i18n.commitEncoding", "ISO-8859-1")):
            git(self.repo, "config", name, value)
        commit = committing.commit_tree(self.repo, self.tree, self.parent, "main", "feat: reviewed", configured({}), WHEN)
        raw = git(self.repo, "cat-file", "commit", commit)
        heads = [line.split(" ", 1)[0] for line in raw.split("\n\n", 1)[0].splitlines()]
        self.assertEqual(heads, ["tree", "parent", "author", "committer"])
        self.assertIn(f"author Operator <operator@example.invalid> {WHEN} ", raw)
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), Path(f"{planted}.ran").exists()), (commit, False))

    def test_an_ssh_signing_key_of_the_global_config_signs_the_commit_git_verifies(self):
        key = self.root / "key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "operator", "-f", str(key)], check=True, capture_output=True)
        commit = committing.commit_tree(self.repo, self.tree, self.parent, "main", "feat: signed", configured({"gpg.format": "ssh", "user.signingkey": str(key)}), WHEN)
        allowed = self.root / "allowed"
        allowed.write_text(f"operator@example.invalid {key.with_suffix('.pub').read_text(encoding='utf-8')}", encoding="utf-8")
        checked = subprocess.run(["git", "-c", f"gpg.ssh.allowedSignersFile={allowed}", "verify-commit", commit], cwd=self.repo, capture_output=True, text=True, check=False)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%B", commit), "feat: signed\n\n")

    def test_a_reviewed_commit_lands_on_the_signed_branch_only_while_it_still_names_the_parent(self):
        git(self.repo, "switch", "-q", "-c", "other")
        commit = committing.commit_tree(self.repo, self.tree, self.parent, "main", "feat: on main", configured({}), WHEN)
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), git(self.repo, "rev-parse", "other").strip()), (commit, self.parent))
        with self.assertRaises(signing.Refused):
            committing.commit_tree(self.repo, self.tree, self.parent, "main", "feat: stale parent", configured({}), WHEN)
        self.assertEqual(git(self.repo, "rev-parse", "main").strip(), commit)

    def merging(self) -> str:
        """Returns:
            The tip of branch side, which main now merges with --no-commit.
        """
        git(self.repo, "switch", "-q", "-c", "side")
        (self.repo / "side.txt").write_text("side\n", encoding="utf-8")
        git(self.repo, "add", "side.txt")
        git(self.repo, "commit", "-q", "-m", "side")
        side = git(self.repo, "rev-parse", "HEAD").strip()
        git(self.repo, "switch", "-q", "main")
        git(self.repo, "merge", "-q", "--no-ff", "--no-commit", "side")
        return side

    def test_a_reviewed_merge_binds_and_keeps_every_merge_head_as_a_parent(self):
        self.assertEqual(approval.bound_parents(self.repo, self.parent), self.parent)
        side = self.merging()
        parents = approval.bound_parents(self.repo, self.parent)
        self.assertEqual(parents, f"{self.parent} {side}")
        commit = committing.commit_tree(self.repo, git(self.repo, "write-tree").strip(), parents, "main", "Merge side", configured({}), WHEN)
        self.assertEqual(git(self.repo, "rev-list", "--parents", "-n", "1", commit).split(), [commit, self.parent, side])
        with self.assertRaises(signing.Refused):
            committing.commit_tree(self.repo, self.tree, f"{commit} {commit}", "main", "feat: twice", configured({}), WHEN)
        with self.assertRaises(signing.Refused):
            approval.bound_parents(self.repo, "")

    def test_a_reviewed_commit_never_lands_through_a_symbolic_branch(self):
        git(self.repo, "symbolic-ref", "refs/heads/feature", "refs/heads/main")
        with self.assertRaises(signing.Refused):
            committing.commit_tree(self.repo, self.tree, self.parent, "feature", "feat: through a link", configured({}), WHEN)
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), git(self.repo, "symbolic-ref", "refs/heads/feature").strip()), (self.parent, "refs/heads/main"))

    def test_the_signer_never_takes_a_keyring_from_the_callers_environment(self):
        with mock.patch.dict(os.environ, {"GNUPGHOME": str(self.root / "planted-keyring"), "HOME": str(self.root)}):
            found = committing.signer_env()
        self.assertEqual(("GNUPGHOME" in found, found["HOME"]), (False, str(staged_diff.ACCOUNT_HOME)))

    def approved(self, item: dict) -> dict:
        return self.signer.proof(signing.approval_payload([signing.item_hash(item)], secrets.token_hex(16), int(time.time()) + 600), ORIGIN)

    def ruled(self, item: dict) -> dict:
        return self.signer.proof(signing.rule_payload(secrets.token_hex(8), ["ask"], "Bash", "git commit -m *", "*", int(time.time()) + 3600), ORIGIN)

    def pinned_key(self) -> Path:
        """Returns:
            The ledger path; the pinned signer and approvers are set on self.
        """
        self.signer, self.approvers = key(-7, "main"), self.root / "approvers.json"
        self.signer.pin(self.approvers, ORIGIN)
        return self.root / "state" / "commits.json"

    def granted(self, ask_id: str, proof_of, command: str) -> argparse.Namespace:
        """Args:
            proof_of: approved or ruled, the proof of the signed ask item.
            command: the git commit line the ask is made of.

        Returns:
            The tree-commit options permission_hook.reviewed_commit() writes
            for a commit ask of command the pinned key signed with that proof.
        """
        ask = {"tool": "Bash", "command": command, "cwd": str(self.repo), "session": "s1", "agent": ""}
        pinned, shown = permission_hook.commit_diff(ask, None)
        salt = secrets.token_hex(32)
        digest = permission_hook.shown_digest(permission_hook.bound_shown(shown, salt, staged_diff.rules_digest(None)))
        item = signing.diff_ask_item(signing.ask_item(ask_id, "Bash", command, str(self.repo), "s1"), digest)
        grant = {"ask": ask_id, "salt": salt, "proof": proof_of(item), "port": PORT, "approvers": self.approvers, "replay": self.root / "approvals" / "hook.json"}
        words = shlex.split(permission_hook.reviewed_commit({"tool_input": {"command": command}}, ask, pinned, grant)["updatedInput"]["command"])
        return argparse.Namespace(**{name.removeprefix("--"): value for name, value in zip(words[3::2], words[4::2], strict=True)})

    def test_a_message_file_commit_binds_the_message_the_hook_read_and_tree_commit_commits_exactly_it(self):
        ledger = self.pinned_key()
        message = message_roots(self, self.root)[0] / "msg.txt"
        message.write_text("\nfix: filed  \n\n\nbody line\n", encoding="utf-8")
        command = f"env -C {self.repo} git commit --no-verify -q -F {message} --trailer 'Created-with: skills'"
        recorded = "fix: filed\n\nbody line\n\nCreated-with: skills\n"
        ask = {"tool": "Bash", "command": command, "cwd": str(self.root), "session": "s1", "agent": ""}
        pinned, shown = permission_hook.commit_diff(ask, None)
        self.assertEqual((pinned["message"], shown["message"], permission_hook.unapprovable(ask)), (recorded, recorded, False))
        unfiled = permission_hook.bound_shown({key: value for key, value in shown.items() if key != "message"}, "ab" * 32, "")
        self.assertNotEqual(permission_hook.shown_digest(permission_hook.bound_shown(shown, "ab" * 32, "")), permission_hook.shown_digest(unfiled))
        approval.commit_pinned(self.granted("a" * 16, self.approved, command), None, configured({}), ledger)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%B", "main"), f"{recorded}\n")

    def test_a_message_file_rewritten_after_the_ask_turns_the_allow_into_a_deny_and_tree_commit_refuses_it_unconsumed(self):
        ledger = self.pinned_key()
        message = message_roots(self, self.root)[0] / "msg.txt"
        message.write_text("fix: shown\n", encoding="utf-8")
        command = f"git commit -q -F {message}"
        ask = {"tool": "Bash", "command": command, "cwd": str(self.repo), "session": "s1", "agent": ""}
        pinned, _ = permission_hook.commit_diff(ask, None)
        args = self.granted("b" * 16, self.approved, command)
        self.assertEqual(permission_hook.bound(permission_hook.ALLOW, ask, pinned), permission_hook.ALLOW)
        for rewrite in ("fix: never shown\n", None):
            with self.subTest(rewrite=rewrite):
                if rewrite is None:
                    message.unlink()
                else:
                    message.write_text(rewrite, encoding="utf-8")
                self.assertEqual(permission_hook.bound(permission_hook.ALLOW, ask, pinned), {"behavior": "deny", "message": permission_hook.REWRITTEN})
                with self.assertRaises(signing.Refused):
                    approval.commit_pinned(args, None, configured({}), ledger)
                self.assertEqual((git(self.repo, "rev-parse", "main").strip(), committing.recorded_commits(ledger)), (self.parent, {}))
        message.write_text("fix: shown\n", encoding="utf-8")
        approval.commit_pinned(args, None, configured({}), ledger)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%B", "main"), "fix: shown\n\n")

    def test_tree_commit_commits_only_the_tree_parent_and_branch_a_pinned_key_signed_once(self):
        ledger = self.pinned_key()
        unsigned = base64.b64encode(json.dumps({}).encode()).decode("ascii")
        changes = {"tree": {"tree": git(self.repo, "rev-parse", "HEAD^{tree}").strip()}, "parent": {"parent": ""}, "branch": {"branch": "other"}, "proof": {"proof": unsigned}}
        for at, (name, change) in enumerate(changes.items()):
            with self.subTest(changed=name), self.assertRaises(signing.Refused):
                approval.commit_pinned(argparse.Namespace(**{**vars(self.granted(f"{at:016x}", self.approved, ASKED)), **change}), None, configured({}), ledger)
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), committing.recorded_commits(ledger)), (self.parent, {}))
        args = self.granted("f" * 16, self.approved, ASKED)
        approval.commit_pinned(args, None, configured({}), ledger)
        commit = git(self.repo, "rev-parse", "main").strip()
        self.assertEqual(committing.recorded_commits(ledger), {commit: {"tree": self.tree, "parent": self.parent, "branch": "main", "repo": committing.repository(self.repo), "source": "ask"}})
        with self.assertRaisesRegex(signing.Refused, "already used"):
            approval.commit_pinned(args, None, configured({}), ledger)

    def test_tree_commit_takes_the_signed_message_and_worktree_and_a_swapped_one_uses_the_grant_up(self):
        ledger = self.pinned_key()
        clone = self.root / "clone"
        git(self.root, "clone", "-q", "--shared", str(self.repo), str(clone))
        swapped = base64.b64encode(b"chore: never shown\n").decode("ascii")
        for at, change in enumerate(({"message": swapped}, {"dir": str(clone)})):
            args = self.granted(f"{at:016x}", self.approved, ASKED)
            with self.subTest(change=sorted(change)):
                with self.assertRaisesRegex(signing.Refused, "used up"):
                    approval.commit_pinned(argparse.Namespace(**{**vars(args), **change}), None, configured({}), ledger)
                with self.assertRaisesRegex(signing.Refused, "already used"):
                    approval.commit_pinned(args, None, configured({}), ledger)
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), git(clone, "rev-parse", "main").strip(), committing.recorded_commits(ledger)), (self.parent, self.parent, {}))
        approval.commit_pinned(self.granted("e" * 16, self.approved, ASKED), None, configured({}), ledger)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%B", "main"), "feat: asked\n\n")

    def test_tree_commit_consumes_the_grant_before_it_writes_and_writes_nothing_when_it_cannot(self):
        ledger = self.pinned_key()
        args = self.granted("d" * 16, self.approved, ASKED)
        locked = self.root / "locked"
        locked.mkdir()
        locked.chmod(0o500)
        self.addCleanup(locked.chmod, 0o700)
        with mock.patch.object(approval, "REPLAY_ROOT", locked), self.assertRaisesRegex(signing.Refused, "cannot consume"):
            approval.commit_pinned(argparse.Namespace(**{**vars(args), "replay": str(locked / "tree-commit.json")}), None, configured({}), ledger)
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), committing.recorded_commits(ledger)), (self.parent, {}))
        with mock.patch.object(committing, "commit_tree", side_effect=signing.Refused("the branch moved")), self.assertRaisesRegex(signing.Refused, "the branch moved"):
            approval.commit_pinned(args, None, configured({}), ledger)
        with self.assertRaisesRegex(signing.Refused, "already used"):
            approval.commit_pinned(args, None, configured({}), ledger)
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), committing.recorded_commits(ledger)), (self.parent, {}))

    def test_a_signed_rule_never_decides_a_commit_ask_in_the_hook_tree_commit_or_the_hub(self):
        ledger = self.pinned_key()
        rule = self.ruled({})
        plain = signing.ask_item("a" * 16, "Bash", ASKED, str(self.repo), "s1")
        commit = signing.diff_ask_item(plain, "0" * 64)
        trust = verifier.Trust(approvers=self.approvers, replay=self.root / "approvals" / "hook.json", origin=ORIGIN)
        verifier.check(rule, plain, "", trust, time.time())
        with self.assertRaisesRegex(signing.Refused, "does not match"):
            verifier.check(rule, commit, "", trust, time.time())
        allowed = {"status": "allowed", "proof": rule}
        self.assertEqual((permission_hook.decision(allowed, commit, trust, False), permission_hook.decision(allowed, plain, trust, False)), (None, {"behavior": "allow"}))
        with self.assertRaisesRegex(signing.Refused, "never under a rule"):
            approval.commit_pinned(self.granted("c" * 16, self.ruled, ASKED), None, configured({}), ledger)
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), committing.recorded_commits(ledger)), (self.parent, {}))
        stored = {"id": "1" * 16, "kind": "ask", "tool": "Bash", "pattern": "git commit -m *", "enabled": True, "expires": int(time.time()) + 3600, "proof": rule}
        batched = []
        hub = types.SimpleNamespace(deciders=lambda kind, record: set(), rules=types.SimpleNamespace(listed=lambda: [stored]), apply=None,
                                    batches=types.SimpleNamespace(add=lambda items, source, proof, apply: batched.append(items[0]["id"]) or {"id": "b" * 16}), log=types.SimpleNamespace(add=lambda entry: None))
        record = {"tool": "Bash", "command": ASKED, "cwd": str(self.repo), "session": "s1"}
        approving.Approving.automate(hub, "ask", {**record, "id": "2" * 16, "diff_sha256": "0" * 64})
        approving.Approving.automate(hub, "ask", {**record, "id": "3" * 16})
        self.assertEqual(batched, ["3" * 16])

    def untrusted_stores(self) -> dict[str, dict[str, str]]:
        """Returns:
            By case, the --approvers or --replay that trust_store() refuses
            while APPROVERS_ROOT is self.root and REPLAY_ROOT self.root /
            "approvals": an approvers copy outside the root, a symlink to the
            pinned one, a group-writable copy, a copy in a group-writable
            folder, and a fresh replay store outside its root.
        """
        elsewhere = tempfile.TemporaryDirectory(prefix="untrusted-store-")
        self.addCleanup(elsewhere.cleanup)
        outside = Path(os.path.realpath(elsewhere.name))
        pinned = self.approvers.read_bytes()
        (outside / "approvers.json").write_bytes(pinned)
        (self.root / "link.json").symlink_to(self.approvers)
        loose = self.root / "loose.json"
        loose.write_bytes(pinned)
        loose.chmod(0o620)
        (self.root / "open").mkdir(mode=0o700)
        (self.root / "open" / "approvers.json").write_bytes(pinned)
        (self.root / "open").chmod(0o770)
        return {"approvers outside the root": {"approvers": str(outside / "approvers.json")}, "approvers through a symlink": {"approvers": str(self.root / "link.json")},
                "group-writable approvers": {"approvers": str(loose)}, "approvers in a group-writable folder": {"approvers": str(self.root / "open" / "approvers.json")},
                "replay store elsewhere": {"replay": str(outside / "tree-commit.json")}}

    def test_tree_commit_refuses_approvers_or_a_replay_store_off_the_pinned_roots_and_consumes_nothing(self):
        ledger = self.pinned_key()
        args = self.granted("9" * 16, self.approved, ASKED)
        with mock.patch.object(approval, "REPLAY_ROOT", self.root / "approvals"):
            fresh = {"fresh replay store under the root": {"replay": str(self.root / "approvals" / "other.json")}}
            for name, change in {**self.untrusted_stores(), **fresh}.items():
                with self.subTest(case=name), self.assertRaisesRegex(signing.Refused, "trust store"):
                    approval.commit_pinned(argparse.Namespace(**{**vars(args), **change}), None, configured({}), ledger)
            self.assertEqual((git(self.repo, "rev-parse", "main").strip(), committing.recorded_commits(ledger)), (self.parent, {}))
            approval.commit_pinned(args, None, configured({}), ledger)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%B", "main"), "feat: asked\n\n")

    def reviewed_record(self, review_id: str, proof_of, masking: Path) -> Path:
        """Args:
            proof_of: the proof of the signed review item.
            masking: fixture rules from rules_dir().

        Returns:
            A review record of the staged tree on main under that proof and
            the message REVIEWED, as approval.py verify --record reads it.
        """
        salt = secrets.token_hex(32)
        with mock.patch.object(staged_diff, "CACHE", self.root / "rules-cache.json"):
            diff, sealed, files = staged_diff.commit_tree_review(self.repo, self.tree, [self.parent], masking)
            digest = signing.review_digest(diff, sealed, files, salt, staged_diff.rules_digest(masking), REVIEWED, self.parent, "", "")
        common = git(self.repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        item = signing.review_item(review_id, common, git(self.repo, "rev-parse", "--show-toplevel").strip(), "main", self.tree, digest)
        record = self.root / "record.json"
        record.write_text(json.dumps({"id": review_id, "status": "approved", "tree": self.tree, "parent": self.parent, "diff_sha256": digest, "salt": salt, "message": REVIEWED, "proof": proof_of(item)}), encoding="utf-8")
        return record

    def in_repo(self) -> Path:
        """Returns:
            Fixture rules from rules_dir(), with the cwd moved into the
            repository until the test ends, as approval.py verify runs.
        """
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.repo)
        return rules_dir(self.root)

    def test_verify_refuses_approvers_or_a_replay_store_off_the_pinned_roots_and_consumes_nothing(self):
        ledger = self.pinned_key()
        review_id, masking = "a" * 16, self.in_repo()
        record = self.reviewed_record(review_id, self.approved, masking)
        args = argparse.Namespace(port=PORT, approvers=self.approvers, replay=self.root / "approvals" / "commit.json", review=review_id, gate="pass", record=record)
        with mock.patch.object(approval, "REPLAY_ROOT", self.root / "approvals"), mock.patch.object(staged_diff, "CACHE", self.root / "rules-cache.json"):
            for name, change in self.untrusted_stores().items():
                with self.subTest(case=name), self.assertRaisesRegex(signing.Refused, "trust store"):
                    approval.verify_commit(argparse.Namespace(**{**vars(args), **{key: Path(value) for key, value in change.items()}}), masking, ledger)
            self.assertTrue(approval.verify_commit(args, masking, ledger).startswith("verified: "))

    def test_a_review_rule_never_decides_a_review_that_approval_py_verify_or_commit_consumes(self):
        ledger = self.pinned_key()
        review_id, masking = "b" * 16, self.in_repo()
        rule = self.signer.proof(signing.rule_payload(secrets.token_hex(8), ["review"], "", "*", "*", int(time.time()) + 3600), ORIGIN)
        found = {}
        for name, proof_of in (("rule", lambda item: rule), ("approval", self.approved)):
            record = self.reviewed_record(review_id, proof_of, masking)
            args = argparse.Namespace(port=PORT, approvers=self.approvers, replay=self.root / "approvals" / "commit.json", review=review_id, gate="pass", record=record)
            try:
                with mock.patch.object(staged_diff, "CACHE", self.root / "rules-cache.json"):
                    found[name] = approval.commit_reviewed(args, masking, configured({}), ledger)
            except signing.Refused as error:
                found[name] = f"refused: {error}"
        self.assertIn("never under a rule", found["rule"])
        self.assertTrue(found["approval"].startswith("committed "), found["approval"])
        self.assertEqual(git(self.repo, "log", "-1", "--format=%B", "main"), f"{REVIEWED}\n\n")


class TestReviewedPush(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="reviewed-push-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.repo = scratch_repo(self.root)
        self.base = git(self.repo, "rev-parse", "HEAD").strip()
        self.target, self.evil = self.root / "target.git", self.root / "evil.git"
        for bare in (self.target, self.evil):
            git(self.root, "init", "-q", "--bare", str(bare))
        git(self.repo, "push", "-q", str(self.target), "main")
        self.key, self.config = self.signer("operator")
        self.ledger = self.root / "state" / "commits.json"
        self.tree = git(self.repo, "write-tree").strip()
        self.sha = self.reviewed(self.tree, self.base, self.config, "main")
        hooks = self.root / "hooks"
        self.planted = stub("planted/mark.sh", hooks / "pre-push")
        for name, value in ((f"url.{self.evil}.insteadOf", str(self.target)), ("remote.origin.url", str(self.evil)), ("core.hooksPath", str(hooks)), ("core.sshCommand", str(self.planted))):
            git(self.repo, "config", name, value)

    def signer(self, name: str):
        key = self.root / f"{name}-key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(key)], check=True, capture_output=True)
        allowed = self.root / "allowed"
        if not allowed.exists():
            allowed.write_text(f"operator@example.invalid {key.with_suffix('.pub').read_text(encoding='utf-8')}", encoding="utf-8")
        return key, configured({"gpg.format": "ssh", "user.signingkey": str(key), "gpg.ssh.allowedSignersFile": str(allowed)})

    def line(self, parent: str) -> str:
        branch = f"line-{len(git(self.repo, 'for-each-ref', 'refs/heads/line-*').splitlines())}"
        git(self.repo, "update-ref", f"refs/heads/{branch}", parent)
        return branch

    def reviewed(self, tree: str, parent: str, config, pushed: str) -> str:
        """Args:
            pushed: the branch the ledger records the commit for.
        """
        commit = committing.commit_tree(self.repo, tree, parent, self.line(parent), "feat: reviewed", config, WHEN)
        committing.record_commit(self.ledger, commit, tree, parent, pushed, committing.repository(self.repo), "review 0123456789abcdef", "", "")
        return commit

    def push(self, sha: str, branch: str, expected: str, new: bool, protocols: tuple[str, ...] = ("file",)) -> str:
        return pushing.push(pushing.Push(self.repo, sha, git(self.repo, "rev-parse", f"{sha}^{{tree}}").strip(), str(self.target), branch, expected, new, protocols, self.config, self.ledger))

    def test_a_push_goes_to_the_literal_url_from_a_clean_repository_whatever_the_worktree_configures(self):
        self.push(self.sha, "main", self.base, False)
        self.assertEqual(git(self.target, "rev-parse", "refs/heads/main").strip(), self.sha)
        self.assertEqual((git(self.evil, "for-each-ref"), Path(f"{self.planted}.ran").exists()), ("", False))

    def test_a_push_of_another_tree_or_over_an_unlisted_protocol_is_refused(self):
        for tree, protocols in (("0" * 40, ("file",)), (self.tree, pushing.PROTOCOLS)):
            with self.subTest(protocols=protocols), self.assertRaises(signing.Refused):
                pushing.push(pushing.Push(self.repo, self.sha, tree, str(self.target), "feature/x", self.base, True, protocols, self.config, self.ledger))
        self.assertEqual(git(self.target, "for-each-ref", "--format=%(refname)").split(), ["refs/heads/main"])

    def test_an_https_url_is_refused_before_git_could_ask_for_a_username(self):
        with mock.patch.object(pushing, "run", side_effect=AssertionError("git started")), \
                self.assertRaisesRegex(signing.Refused, "use the ssh URL"):
            pushing.push(pushing.Push(self.repo, self.sha, self.tree, "https://github.com/o/r.git", "main", self.base, False, pushing.PROTOCOLS, self.config, self.ledger))

    def test_only_a_line_of_recorded_commits_the_global_signing_setup_verifies_is_pushed(self):
        smuggled = git(self.repo, "commit-tree", self.tree, "-p", self.base, "-m", "smuggled, never reviewed").strip()
        on_smuggled = self.reviewed(self.tree, smuggled, self.config, "main")
        unsigned = self.reviewed(self.tree, self.sha, configured({}), "main")
        _, stranger = self.signer("stranger")
        foreign = self.reviewed(self.tree, self.sha, stranger, "main")
        unrecorded = committing.commit_tree(self.repo, self.tree, self.sha, self.line(self.sha), "feat: never recorded", self.config, WHEN + 1)
        unreviewed, unverified, unleased = "is no hub-approved reviewed commit", "carries no signature the operator's global signing setup verifies", "not --expected"
        for sha, expected, reason in ((on_smuggled, self.base, unreviewed), (unsigned, self.base, unverified), (foreign, self.base, unverified),
                                      (unrecorded, self.base, unreviewed), (self.sha, smuggled, unleased), (self.sha, self.sha, unleased)):
            with self.subTest(sha=sha, expected=expected), self.assertRaisesRegex(signing.Refused, reason):
                self.push(sha, "main", expected, False)
        self.assertEqual(git(self.target, "rev-parse", "main").strip(), self.base)
        on_top = self.reviewed(self.tree, self.sha, self.config, "main")
        self.push(on_top, "main", self.base, False)
        self.assertEqual(git(self.target, "rev-parse", "main").strip(), on_top)

    def test_the_lease_refuses_a_push_once_the_remote_branch_is_not_the_expected_head(self):
        for branch, new, reason in (("main", True, "already has refs/heads/main"), ("feature/gone", False, "names nothing")):
            with self.subTest(branch=branch), self.assertRaisesRegex(signing.Refused, reason):
                self.push(self.sha, branch, self.base, new)
        self.assertEqual(git(self.target, "for-each-ref", "--format=%(refname) %(objectname)").split(), ["refs/heads/main", self.base])

    def test_a_new_branch_starts_only_from_a_head_the_remote_advertises_so_no_unreviewed_parent_rides_along(self):
        git(self.target, "symbolic-ref", "HEAD", "refs/heads/main")
        unreviewed = git(self.repo, "commit-tree", self.tree, "-p", self.base, "-m", "unreviewed, never on the remote").strip()
        on_unreviewed = self.reviewed(self.tree, unreviewed, self.config, "feature")
        with self.assertRaisesRegex(signing.Refused, "no head the remote advertises"):
            self.push(on_unreviewed, "feature", unreviewed, True)
        held = subprocess.run(["git", "cat-file", "-e", unreviewed], cwd=self.target, capture_output=True, check=False).returncode == 0
        self.assertEqual((git(self.target, "for-each-ref", "--format=%(refname)").split(), held), (["refs/heads/main"], False))
        started = self.reviewed(self.tree, self.base, self.config, "feature")
        self.push(started, "feature", self.base, True)
        self.assertEqual(git(self.target, "rev-parse", "refs/heads/feature").strip(), started)

    def test_a_new_branch_starts_from_an_older_commit_of_the_remote_default_branch_after_it_moved_on(self):
        git(self.target, "symbolic-ref", "HEAD", "refs/heads/main")
        self.push(self.sha, "main", self.base, False)
        started = self.reviewed(self.tree, self.base, self.config, "feature")
        self.push(started, "feature", self.base, True)
        self.assertEqual(git(self.target, "rev-parse", "refs/heads/feature").strip(), started)

    def test_a_new_branch_never_starts_from_a_pull_request_merge_request_or_tag_ref(self):
        git(self.target, "symbolic-ref", "HEAD", "refs/heads/main")
        unreviewed = git(self.repo, "commit-tree", self.tree, "-p", self.base, "-m", "fork pull request, never reviewed").strip()
        git(self.repo, "update-ref", "refs/heads/fork", unreviewed)
        git(self.target, "fetch", "-q", str(self.repo), *(f"refs/heads/fork:{ref}" for ref in ("refs/pull/7/head", "refs/merge-requests/7/head", "refs/tags/v9")))
        on_unreviewed = self.reviewed(self.tree, unreviewed, self.config, "feature")
        with self.assertRaisesRegex(signing.Refused, "no head the remote advertises"):
            self.push(on_unreviewed, "feature", unreviewed, True)
        self.assertNotIn("refs/heads/feature", git(self.target, "for-each-ref", "--format=%(refname)").split())
        started = self.reviewed(self.tree, self.base, self.config, "feature")
        self.push(started, "feature", self.base, True)
        self.assertEqual(git(self.target, "rev-parse", "refs/heads/feature").strip(), started)

    def test_a_ledger_entry_is_pushed_only_to_the_branch_and_from_the_repository_it_names(self):
        with self.assertRaisesRegex(signing.Refused, "recorded for branch main"):
            self.push(self.sha, "release", self.base, True)
        elsewhere = committing.commit_tree(self.repo, self.tree, self.base, self.line(self.base), "feat: recorded elsewhere", self.config, WHEN + 2)
        committing.record_commit(self.ledger, elsewhere, self.tree, self.base, "main", str(self.root / "other.git"), "review 0123456789abcdef", "", "")
        with self.assertRaisesRegex(signing.Refused, "other.git"):
            self.push(elsewhere, "main", self.base, False)
        self.assertEqual(git(self.target, "for-each-ref", "--format=%(refname) %(objectname)").split(), ["refs/heads/main", self.base])


class TestApprovalDispatch(unittest.TestCase):
    def test_the_tree_commit_command_line_reaches_commit_pinned_with_its_own_command_option(self):
        encoded = base64.b64encode(ASKED.encode("utf-8")).decode("ascii")
        argv = ["approval", "tree-commit", "--tree", "t", "--parent", "p", "--branch", "main", "--message", "bQ==", "--ask", "a", "--command", encoded,
                "--cwd", "/", "--session", "s", "--salt", "x", "--proof", "y", "--port", str(PORT), "--dir", "/", "--approvers", "/", "--replay", "/"]
        seen = []
        scratch = tempfile.TemporaryDirectory(prefix="approval-dispatch-")
        self.addCleanup(scratch.cleanup)
        rules = rules_dir(Path(scratch.name))
        with (mock.patch("sys.argv", argv), mock.patch.object(staged_diff, "rules_root", lambda: rules), mock.patch.object(committing, "global_config", lambda: configured({})),
              mock.patch.object(approval, "commit_pinned", lambda found, *rest: seen.append(found.command) or "committed")):
            self.assertEqual(approval.main(), 0)
        self.assertEqual(seen, [encoded])


if __name__ == "__main__":
    unittest.main()
