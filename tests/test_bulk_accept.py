from __future__ import annotations

import argparse
import importlib
import json
import os
import secrets
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fixture_rules import rules_dir
from hub_support import HUB, ORIGIN, key
from test_hub_operator_tasks import git, scratch_repo

approval = importlib.import_module("approval")
committing = importlib.import_module("committing")
pushing = importlib.import_module("pushing")
signing = importlib.import_module("signing")
staged_diff = importlib.import_module("staged_diff")
staged_tree = importlib.import_module("staged_tree")

PORT = 8737
MESSAGE = "feat: bulk accepted"
WHEN = 1_700_000_000
SIGN_ITEMS = HUB / "templates" / "signitems.js"
REVIEW_ITEMS = """
const SignItems = require(process.argv[1]);
console.log(JSON.stringify(JSON.parse(process.argv[2]).map(SignItems.items.review)));
"""


def configured(found: dict[str, str]):
    return lambda name: found.get(name, "")


@unittest.skipUnless(shutil.which("node") and shutil.which("ssh-keygen"), "no node or ssh-keygen")
class TestBulkAccept(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="bulk-accept-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(os.path.realpath(scratch.name))
        self.repos = []
        for name in ("one", "two"):
            (self.root / name).mkdir()
            self.repos.append(scratch_repo(self.root / name))
        git(self.repos[1], "commit", "-q", "-m", "staged base")
        git(self.repos[1], "mv", "added.txt", "moved.txt")
        self.masking = rules_dir(self.root)
        self.ledger = self.root / "state" / "commits.json"
        self.signer, self.approvers = key(-7, "main"), self.root / "approvers.json"
        self.signer.pin(self.approvers, ORIGIN)
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        for patch in (mock.patch.object(approval, "APPROVERS_ROOT", self.root), mock.patch.object(approval, "REPLAY_ROOT", self.root / "approvals"),
                      mock.patch.object(staged_diff, "CACHE", self.root / "rules-cache.json")):
            patch.start()
            self.addCleanup(patch.stop)

    def card(self, repo: Path, review_id: str) -> dict:
        """Returns:
            The approved review record of repo's staged tree as the hub keeps
            it, without its proof: the diff as approval.py request draws it.
        """
        tree, parent = git(repo, "write-tree").strip(), git(repo, "rev-parse", "HEAD").strip()
        salt = secrets.token_hex(32)
        diff, sealed, files = staged_tree.reviewed_diff(repo, tree, parent, "", self.masking)
        digest = signing.review_digest(diff, sealed, files, salt, staged_diff.rules_digest(self.masking), MESSAGE, parent, "", "")
        common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        return {"id": review_id, "status": "approved", "repo": common, "worktree": str(repo), "branch": "main", "tree": tree, "parent": parent, "diff_sha256": digest, "salt": salt, "message": MESSAGE}

    def signed_items(self, cards: list[dict]) -> list[dict]:
        done = subprocess.run(["node", "-e", REVIEW_ITEMS, str(SIGN_ITEMS), json.dumps(cards)], capture_output=True, text=True, check=True)
        return json.loads(done.stdout)

    def bulk_proof(self, cards: list[dict]) -> dict:
        hashes = [signing.item_hash(item) for item in self.signed_items(cards)]
        return self.signer.proof(signing.approval_payload(hashes, secrets.token_hex(16), int(time.time()) + 600), ORIGIN)

    def args(self, card: dict, proof: dict) -> argparse.Namespace:
        record = self.root / f"record-{card['id']}.json"
        record.write_text(json.dumps({**card, "proof": proof}), encoding="utf-8")
        return argparse.Namespace(port=PORT, approvers=self.approvers, replay=self.root / "approvals" / "commit.json", review=card["id"], gate="pass", record=record, commit="")

    def test_one_signature_over_every_selected_card_holds_each_cards_hash(self):
        cards = [self.card(repo, review_id) for repo, review_id in zip(self.repos, ("a" * 16, "b" * 16), strict=True)]
        payload = self.bulk_proof(cards)["payload"]
        own = [signing.item_hash(signing.review_item(card["id"], card["repo"], card["worktree"], card["branch"], card["tree"], card["diff_sha256"])) for card in cards]
        self.assertEqual((payload["kind"], payload["items"]), ("approve", sorted(own)))

    def test_every_card_of_one_bulk_signature_verifies_and_one_lacking_from_it_is_refused(self):
        cards = [self.card(repo, review_id) for repo, review_id in zip(self.repos, ("a" * 16, "b" * 16), strict=True)]
        moved = staged_tree.reviewed_diff(self.repos[1], cards[1]["tree"], cards[1]["parent"], "", self.masking)[0]
        self.assertEqual({entry["path"]: (entry.get("provenance"), entry["status"], entry.get("from")) for entry in moved}, {"moved.txt": ("moved", "R", "added.txt")})
        proof = self.bulk_proof(cards)
        for repo, card in zip(self.repos, cards, strict=True):
            os.chdir(repo)
            self.assertTrue(approval.verify_commit(self.args(card, proof), self.masking, self.ledger).startswith("verified: "))
        lone = self.bulk_proof(cards[:1])
        os.chdir(self.repos[1])
        with self.assertRaises(signing.Refused):
            approval.verify_commit(self.args(cards[1], lone), self.masking, self.ledger)

    def test_a_commit_of_a_bulk_accepted_card_lands_in_the_ledger_and_the_push_takes_it(self):
        cards = [self.card(repo, review_id) for repo, review_id in zip(self.repos, ("a" * 16, "b" * 16), strict=True)]
        proof = self.bulk_proof(cards)
        signer = self.root / "signer"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "operator", "-f", str(signer)], check=True, capture_output=True)
        allowed = self.root / "allowed"
        allowed.write_text(f"operator@example.invalid {signer.with_suffix('.pub').read_text(encoding='utf-8')}", encoding="utf-8")
        config = configured({"user.name": "Operator", "user.email": "operator@example.invalid", "gpg.format": "ssh", "user.signingkey": str(signer), "gpg.ssh.allowedSignersFile": str(allowed)})
        target = self.root / "target.git"
        git(self.root, "init", "-q", "--bare", str(target))
        repo, card = self.repos[1], cards[1]
        git(repo, "push", "-q", str(target), "main")
        os.chdir(repo)
        with self.assertRaises(signing.Refused):
            approval.commit_reviewed(self.args(card, self.bulk_proof(cards[:1])), self.masking, config, self.ledger)
        self.assertEqual(committing.recorded_commits(self.ledger), {})
        done = approval.commit_reviewed(self.args(card, proof), self.masking, config, self.ledger)
        commit = git(repo, "rev-parse", "main").strip()
        self.assertTrue(done.startswith(f"committed {commit}"), done)
        self.assertEqual(committing.recorded_commits(self.ledger)[commit]["tree"], card["tree"])
        pushing.push(pushing.Push(repo, commit, card["tree"], str(target), "main", card["parent"], False, ("file",), config, self.ledger))
        self.assertEqual(git(target, "rev-parse", "main").strip(), commit)


if __name__ == "__main__":
    unittest.main()
