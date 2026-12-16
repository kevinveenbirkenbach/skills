from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from pathlib import Path

from stubs import stub
from test_hub_operator_tasks import git, scratch_repo

committing = importlib.import_module("committing")
signing = importlib.import_module("signing")

IDENTITY = {"user.name": "Operator", "user.email": "operator@example.invalid"}
WHEN = 1_700_000_000


class TestCommitSignCheck(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="commit-sign-check-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(os.path.realpath(scratch.name))
        self.repo = scratch_repo(self.root)
        self.tree, self.parent = git(self.repo, "write-tree").strip(), git(self.repo, "rev-parse", "HEAD").strip()

    def signed_with(self, good_after: int):
        """Args:
            good_after: the signing attempt from which the stub gpg reports GOODSIG for the payload.

        Returns:
            (config, program): the global config the commit reads and the stub gpg's path.
        """
        program = stub("gpg/flaky.sh", self.root / "flaky-gpg")
        Path(f"{program}.good-after").write_text(str(good_after), encoding="utf-8")
        found = {**IDENTITY, "gpg.program": str(program), "user.signingkey": "ABCDEF"}
        return (lambda key: found.get(key, "")), program

    def test_an_openpgp_signature_that_does_not_verify_is_made_again_before_the_commit_is_written(self):
        config, program = self.signed_with(2)
        commit = committing.commit_tree(self.repo, self.tree, self.parent, "main", "feat: signed again", config, WHEN)
        raw = git(self.repo, "cat-file", "commit", commit)
        self.assertEqual((Path(f"{program}.count").read_text(encoding="utf-8").strip(), "stub2" in raw, "stub1" in raw), ("2", True, False))
        self.assertEqual(git(self.repo, "rev-parse", "main").strip(), commit)

    def test_a_commit_whose_openpgp_signatures_never_verify_is_refused_and_writes_nothing(self):
        config, program = self.signed_with(99)
        with self.assertRaisesRegex(signing.Refused, "do not verify"):
            committing.commit_tree(self.repo, self.tree, self.parent, "main", "feat: never verified", config, WHEN)
        self.assertEqual((git(self.repo, "rev-parse", "main").strip(), Path(f"{program}.count").read_text(encoding="utf-8").strip()), (self.parent, str(committing.SIGN_ATTEMPTS)))


if __name__ == "__main__":
    unittest.main()
