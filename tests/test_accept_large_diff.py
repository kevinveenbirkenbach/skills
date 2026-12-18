from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fixture_rules import rules_dir
from hub_support import ORIGIN, key
from kvb_orchestrator import diffs
from kvb_orchestrator.errors import ToolError
from test_hub_operator_tasks import git

approval = importlib.import_module("approval")
hub_limits = importlib.import_module("hub_limits")
signing = importlib.import_module("signing")
staged_diff = importlib.import_module("staged_diff")
staged_tree = importlib.import_module("staged_tree")

PORT = 8737
MESSAGE = "feat: add the galaxy models"
MODEL = b"glTF\x02\x00\x00\x00" + bytes(range(256)) * 256
DISGUISED = b"require('child_process').execSync('id');\n//\x00\xff\n"


class TestAcceptLargeDiff(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="accept-large-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(os.path.realpath(scratch.name))
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        self.write("app.py", b"keep = 1\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        (self.repo / "models").mkdir()
        self.write("models/ship.glb", MODEL)
        self.write("models/star.glb", MODEL + b"\x00\x01")
        self.write("big.py", "".join(f"line_{number} = {number}\n" for number in range(4000)).encode())
        self.write("app.py", b"keep = 1\nnew = 2\n")
        git(self.repo, "add", "-A")
        self.tree = git(self.repo, "write-tree").strip()
        self.parent = git(self.repo, "rev-parse", "HEAD").strip()
        self.ledger = self.root / "state" / "commits.json"
        self.ledger.parent.mkdir()
        self.signer, self.approvers = key(-7, "main"), self.root / "approvers.json"
        self.signer.pin(self.approvers, ORIGIN)
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.repo)
        self.masking = rules_dir(self.root)
        self.council = self.root / "council"
        self.council.mkdir()
        for patch in (mock.patch.object(approval, "APPROVERS_ROOT", self.root), mock.patch.object(approval, "REPLAY_ROOT", self.root / "approvals"),
                      mock.patch.object(staged_diff, "CACHE", self.root / "rules-cache.json"), mock.patch.object(staged_diff, "DIFF_LIMIT", 20_000),
                      mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.council)})):
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, name: str, data: bytes) -> None:
        (self.repo / name).write_bytes(data)

    def drawn(self) -> tuple[list[dict], dict, dict]:
        return staged_tree.reviewed_diff(self.repo, self.tree, self.parent, "", self.masking)

    def card(self, review_id: str, fields: dict) -> Path:
        """Args:
            fields: what the record shows over the honest tree, parent and
                message, the signed digest computed before they apply.

        Returns:
            The approved review record approval.py verify reads with
            --record.
        """
        salt = secrets.token_hex(32)
        diff, sealed, files = self.drawn()
        digest = signing.review_digest(diff, sealed, files, salt, staged_diff.rules_digest(self.masking), MESSAGE, self.parent, "", "")
        common = git(self.repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
        item = signing.review_item(review_id, common, str(self.repo), "main", self.tree, digest)
        proof = self.signer.proof(signing.approval_payload([signing.item_hash(item)], secrets.token_hex(16), int(time.time()) + 600), ORIGIN)
        record = self.root / f"record-{review_id}.json"
        shown = {"id": review_id, "status": "approved", "tree": self.tree, "parent": self.parent, "view": "", "message": MESSAGE, "diff_sha256": digest, "salt": salt, "proof": proof}
        record.write_text(json.dumps({**shown, **fields}), encoding="utf-8")
        return record

    def args(self, review_id: str, record: Path) -> argparse.Namespace:
        return argparse.Namespace(port=PORT, approvers=self.approvers, replay=self.root / "approvals" / "commit.json", review=review_id, gate="pass", record=record, commit="")

    def test_a_never_diff_file_ships_size_and_sha256_only_never_its_bytes(self):
        diff, sealed, files = self.drawn()
        found = {entry["path"]: entry for entry in diff}
        ship = found["models/ship.glb"]
        self.assertEqual(ship, {"path": "models/ship.glb", "status": "B", "mode": "100644", "additions": 0, "deletions": 0, "patch": "",
                                "note": staged_diff.binary_note(len(MODEL), hashlib.sha256(MODEL).hexdigest(), "A")})
        self.assertEqual(found["models/star.glb"]["status"], "B")
        shipped = json.dumps([diff, sealed, files])
        self.assertNotIn("glTF", shipped)
        self.assertNotIn("models/ship.glb", {**sealed, **files})
        self.assertLess(len(json.dumps(ship)), 300)

    def test_a_script_named_as_a_listed_model_without_its_magic_bytes_shows_as_escaped_text(self):
        self.write("models/hook.glb", DISGUISED)
        git(self.repo, "add", "models/hook.glb")
        git(self.repo, "rm", "-q", "--cached", "big.py")
        self.tree = git(self.repo, "write-tree").strip()
        found = {entry["path"]: entry for entry in self.drawn()[0]}
        self.assertEqual((found["models/hook.glb"]["status"], found["models/ship.glb"]["status"]), ("A", "B"))
        self.assertIn("+require('child_process').execSync('id');", found["models/hook.glb"]["patch"].split("\n"))

    def test_negative_control_off_the_never_diff_list_a_model_ships_no_longer_as_binary(self):
        (self.council / hub_limits.NEVER_FILE).write_text(json.dumps(["*.png"]), encoding="utf-8")
        found = {entry["path"]: entry for entry in self.drawn()[0]}
        self.assertEqual({found[path]["status"] for path in ("models/ship.glb", "models/star.glb")}, {"A"})

    def test_accept_passes_with_files_that_ship_no_patch_bound_by_the_reviewed_tree(self):
        diff = self.drawn()[0]
        self.assertEqual(staged_diff.unshown_paths(diff), ["big.py"])
        self.assertEqual(sorted(entry["path"] for entry in diff if entry["status"] == "B"), ["models/ship.glb", "models/star.glb"])
        item, review, parents = approval.verified(self.args("a" * 16, self.card("a" * 16, {})), self.masking, self.ledger, "")
        self.assertEqual((item["tree"], review["tree"], parents), (self.tree, self.tree, self.parent))

    def test_accept_still_refuses_another_tree_or_a_digest_other_than_the_shown_one(self):
        other = git(self.repo, "rev-parse", f"{self.parent}^{{tree}}").strip()
        refused = {"tree": ({"tree": other}, "not the reviewed tree"), "digest": ({"salt": secrets.token_hex(32)}, "not the diff the operator was shown")}
        for number, (name, (fields, reason)) in enumerate(refused.items()):
            review_id = f"{number + 1:x}" * 16
            with self.subTest(case=name), self.assertRaisesRegex(signing.Refused, reason):
                approval.verified(self.args(review_id, self.card(review_id, fields)), self.masking, self.ledger, "")

    def test_accept_refuses_once_a_model_changed_after_the_card(self):
        record = self.card("b" * 16, {})
        self.write("models/ship.glb", MODEL + b"\x01")
        git(self.repo, "add", "models/ship.glb")
        with self.assertRaisesRegex(signing.Refused, "not the reviewed tree"):
            approval.verified(self.args("b" * 16, record), self.masking, self.ledger, "")

    def test_a_list_changed_since_the_card_fails_the_digest_and_never_passes(self):
        record = self.card("c" * 16, {})
        (self.council / hub_limits.NEVER_FILE).write_text(json.dumps(["*.png"]), encoding="utf-8")
        with self.assertRaisesRegex(signing.Refused, "not the diff the operator was shown"):
            approval.verified(self.args("c" * 16, record), self.masking, self.ledger, "")


class TestNeverDiffList(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="never-diff-")
        self.addCleanup(scratch.cleanup)
        self.council = Path(scratch.name)
        patch = mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.council)})
        patch.start()
        self.addCleanup(patch.stop)

    def entry(self, path: str, mode: str) -> dict:
        return {"path": path, "status": "B", "mode": mode, "additions": 0, "deletions": 0, "patch": "", "note": staged_diff.binary_note(9, "0" * 64, "A")}

    def test_the_hub_takes_a_binary_entry_only_for_a_path_its_own_list_names_in_mode_100644(self):
        self.assertEqual(diffs.valid_diff([self.entry("models/Ship.GLB", "100644")], hub_limits.NEVER_DIFF), [self.entry("models/Ship.GLB", "100644")])
        self.assertEqual(diffs.valid_diff([self.entry("assets/models/a.bin", "100644")], ["assets/models/*"]), [self.entry("assets/models/a.bin", "100644")])
        for path, mode, never in (("models/ship.glb", "100644", ["*.png"]), ("models/ship.glb", "100755", hub_limits.NEVER_DIFF), ("deploy.sh", "100644", hub_limits.NEVER_DIFF),
                                  ("assets/models/a.bin", "100644", ["assets/models/?"])):
            with self.subTest(path=path, mode=mode, never=never), self.assertRaises(ToolError):
                diffs.valid_diff([self.entry(path, mode)], never)

    def test_a_glob_matches_the_whole_path_case_insensitively(self):
        self.assertTrue(hub_limits.never_listed("a/b/C.GLB", ["*.glb"]))
        self.assertTrue(hub_limits.never_listed("x.bin", ["?.bin"]))
        self.assertFalse(hub_limits.never_listed("xy.bin", ["?.bin"]))
        self.assertFalse(hub_limits.never_listed("a.glb.py", ["*.glb"]))
        self.assertFalse(hub_limits.never_listed("a+b.glb", ["a.b.glb"]))

    def test_the_client_reads_the_mirrored_list_and_falls_back_to_the_defaults_on_anything_else(self):
        self.assertEqual(staged_diff.never_globs(), hub_limits.NEVER_DIFF)
        target = self.council / hub_limits.NEVER_FILE
        target.write_text(json.dumps(["*.glb"]), encoding="utf-8")
        self.assertEqual(staged_diff.never_globs(), ("*.glb",))
        for planted in (json.dumps("*.glb"), json.dumps(["*.glb", "*.glb"]), "[", json.dumps(["x"] * 300)):
            with self.subTest(planted=planted[:20]):
                target.write_text(planted, encoding="utf-8")
                self.assertEqual(staged_diff.never_globs(), hub_limits.NEVER_DIFF)
        target.unlink()
        (self.council / "elsewhere.json").write_text(json.dumps(["*.glb"]), encoding="utf-8")
        target.symlink_to(self.council / "elsewhere.json")
        self.assertEqual(staged_diff.never_globs(), hub_limits.NEVER_DIFF)
        target.unlink()
        os.mkfifo(target)
        self.assertEqual(staged_diff.never_globs(), hub_limits.NEVER_DIFF)


if __name__ == "__main__":
    unittest.main()
