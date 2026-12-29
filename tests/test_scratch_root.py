from __future__ import annotations

import errno
import importlib
import os
import re
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase, main, mock

from hub_support import key
from stubs import stub
from test_hub_operator_tasks import git, scratch_repo

assistant = importlib.import_module("assistant")
committing = importlib.import_module("committing")
gitobjects = importlib.import_module("gitobjects")
passkey = importlib.import_module("passkey")
pushing = importlib.import_module("pushing")
signing = importlib.import_module("signing")
staged_diff = importlib.import_module("staged_diff")


class ScratchCase(TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="scratch-root-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(os.path.realpath(scratch.name))
        self.own = self.root / "approvals" / "scratch"
        patch = mock.patch.object(signing, "SCRATCH", (str(self.own),))
        patch.start()
        self.addCleanup(patch.stop)


class TestScratchRoot(ScratchCase):
    def test_the_folder_is_made_for_this_account_alone(self):
        self.assertEqual((signing.scratch_root(), self.own.stat().st_mode & 0o777), (str(self.own), 0o700))

    def test_a_process_that_may_not_write_there_takes_the_default(self):
        for reason in signing.NOT_PERMITTED:
            with self.subTest(reason=errno.errorcode[reason]), mock.patch.object(Path, "mkdir", side_effect=OSError(reason, "no")):
                self.assertIsNone(signing.scratch_root())
        with mock.patch.object(os, "access", return_value=False):
            self.assertIsNone(signing.scratch_root())
        with mock.patch.object(signing.pwd, "getpwuid", side_effect=KeyError):
            self.assertIsNone(signing.scratch_root())

    def test_a_full_disk_never_moves_the_files_to_the_default(self):
        with mock.patch.object(Path, "mkdir", side_effect=OSError(errno.ENOSPC, "full")), self.assertRaises(OSError):
            signing.scratch_root()


class TestFullScratchFolder(ScratchCase):
    def setUp(self):
        super().setUp()
        self.signer = key(-7, "main")
        self.signature = self.signer.sign(b"data")

    def refused(self) -> None:
        words = rf"^the folder {re.escape(str(self.own))} is full .*make the decision again$"
        with mock.patch.object(passkey, "serialization", None), self.assertRaisesRegex(signing.Refused, words):
            passkey.verify_signature(-7, self.signer.spki, b"data", self.signature)

    def test_a_folder_that_takes_no_file_is_named(self):
        with mock.patch.object(Path, "write_bytes", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            self.refused()
        with mock.patch.object(tempfile, "mkdtemp", side_effect=OSError(errno.EDQUOT, "Disk quota exceeded")):
            self.refused()

    def test_a_folder_that_cannot_be_made_is_named(self):
        with mock.patch.object(Path, "mkdir", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            self.refused()


class TestNothingInTheSharedFolder(ScratchCase):
    def setUp(self):
        super().setUp()
        self.repo = scratch_repo(self.root)
        self.head = git(self.repo, "rev-parse", "HEAD").strip()
        patch = mock.patch.object(tempfile, "tempdir", str(self.root / "missing"))
        patch.start()
        self.addCleanup(patch.stop)

    def tearDown(self):
        self.assertEqual(list(self.own.glob("*")), [])

    def test_git_reads_its_copies_there(self):
        self.assertEqual(staged_diff.pinned_commit(self.repo)["parent"], self.head)
        with gitobjects.neutral_repo(self.repo, [self.head]) as bare:
            self.assertEqual(bare.parent, self.own)

    def test_signatures_are_made_and_checked_there(self):
        pair = self.root / "key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(pair)], check=True, capture_output=True)
        self.assertIn(b"SSH SIGNATURE", committing.signed_ssh(b"payload", {"user.signingkey": str(pair)}.get, str(pair)))
        self.assertFalse(committing.verified_openpgp("/usr/bin/true", b"payload", b"signature"))
        signer = key(-7, "main")
        self.assertTrue(passkey.by_openssl(-7, signer.spki, b"data", signer.sign(b"data")))

    def test_a_push_prepares_there(self):
        with self.assertRaisesRegex(signing.Refused, "does not record the gated tree"):
            pushing.push(pushing.Push(self.repo, self.head, "0" * 40, str(self.root), "main", self.head, False, ("file",), {}.get, self.root / "commits.json"))

    def test_a_harness_starts_there(self):
        reports = []
        stub("hub/assistant/cat.sh", self.root / "bin" / "claude")
        with mock.patch.dict(os.environ, {"PATH": f"{self.root / 'bin'}:/usr/bin:/bin"}):
            self.assertEqual(assistant.run({"harness": "claude-code", "model": "haiku", "prompt": "hello"}, reports.append), 0)
        self.assertEqual(reports[0]["output"], "hello")

    def test_a_harness_without_its_folder_reports_that_it_did_not_start(self):
        reports = []
        with mock.patch.object(assistant, "scratch_root", side_effect=OSError(errno.ENOSPC, "disk full")):
            self.assertEqual(assistant.run({"harness": "claude-code", "model": "haiku", "prompt": "hello"}, reports.append), 127)
        self.assertEqual([(report["code"], "disk full" in report["output"]) for report in reports], [(127, True)])


if __name__ == "__main__":
    main()
