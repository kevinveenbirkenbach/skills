from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest.mock
from pathlib import Path

from review_support import SKILL, script

PROGRAM = SKILL / "scripts" / "review_receipt.py"
SENDER, STRANGER = "reader@example.invalid", "stranger@example.invalid"
RECEIPT = b'{"lens": "legal", "findings": []}\n'
NOBODY = "from nobody this laptop knows"


class ReceiptCase(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        self.root = Path(place.name)
        self.gate = script("review_receipt")
        self.receipt = self.root / "legal.json"
        self.receipt.write_bytes(RECEIPT)
        self.senders = self.root / ".config" / "kvb-orchestrator" / "review-senders"
        self.senders.parent.mkdir(parents=True)
        self.key = self.made("reader")
        self.senders.write_text(f"{SENDER} {self.key.with_suffix('.pub').read_text(encoding='utf-8')}", encoding="utf-8")

    def made(self, name: str) -> Path:
        key = self.root / name
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(key)], check=True, capture_output=True)
        return key

    def sign(self, key: Path, namespace: str) -> Path:
        seal = self.receipt.with_name(f"{self.receipt.name}.sig")
        seal.unlink(missing_ok=True)
        subprocess.run(["ssh-keygen", "-Y", "sign", "-n", namespace, "-f", str(key), str(self.receipt)], check=True, capture_output=True)
        return seal

    def refused(self) -> str:
        with self.assertRaises(self.gate.Refused) as caught:
            self.gate.admitted(self.receipt, self.senders)
        return str(caught.exception)


class TestKnownSender(ReceiptCase):
    def test_the_receipt_of_a_known_sender_is_admitted_with_the_bytes_that_were_checked(self):
        self.sign(self.key, self.gate.NAMESPACE)
        self.assertEqual(self.gate.admitted(self.receipt, self.senders), (SENDER, RECEIPT))

    def test_the_command_names_the_sender_from_the_list_of_this_account_and_writes_nothing(self):
        self.sign(self.key, self.gate.NAMESPACE)
        before = sorted(self.root.rglob("*"))
        done = subprocess.run([sys.executable, str(PROGRAM), "signed", "--receipt", str(self.receipt)], env={**os.environ, "HOME": str(self.root)}, capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, f"signed by {SENDER}\n", ""))
        self.assertEqual(sorted(self.root.rglob("*")), before)

    def test_the_command_ends_with_one_and_the_reason(self):
        done = subprocess.run([sys.executable, str(PROGRAM), "signed", "--receipt", str(self.receipt)], env={**os.environ, "HOME": str(self.root)}, capture_output=True, text=True, check=False)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("receipt refused: the signature of the receipt cannot be opened", done.stderr)


class TestRefusedBeforeItIsRead(ReceiptCase):
    def unread(self, words: str) -> None:
        """Args:
            words: what the reason says although the receipt itself is gone,
                so the gate never came to open it.
        """
        self.receipt.unlink()
        self.assertIn(words, self.refused())

    def test_a_receipt_without_a_signature(self):
        self.unread("the signature of the receipt cannot be opened")

    def test_a_receipt_of_a_sender_who_is_not_on_the_list(self):
        self.sign(self.made("stranger"), self.gate.NAMESPACE)
        self.unread(NOBODY)

    def test_a_receipt_that_brings_its_own_list(self):
        stranger = self.made("stranger")
        self.sign(stranger, self.gate.NAMESPACE)
        (self.root / "review-senders").write_text(f"{STRANGER} {stranger.with_suffix('.pub').read_text(encoding='utf-8')}", encoding="utf-8")
        self.unread(NOBODY)

    def test_any_receipt_while_this_laptop_knows_nobody(self):
        self.sign(self.key, self.gate.NAMESPACE)
        self.senders.write_text("", encoding="utf-8")
        self.assertIn(NOBODY, self.refused())
        self.senders.unlink()
        self.unread("the list of known senders cannot be opened")

    def test_a_signature_that_is_a_link_or_none_at_all(self):
        seal = self.sign(self.key, self.gate.NAMESPACE)
        kept = seal.rename(self.root / "elsewhere")
        seal.symlink_to(kept)
        self.assertIn("the signature of the receipt cannot be opened", self.refused())
        seal.unlink()
        seal.write_text("no signature", encoding="utf-8")
        self.unread(NOBODY)

    def test_any_receipt_where_no_program_can_check_it(self):
        self.sign(self.key, self.gate.NAMESPACE)
        with unittest.mock.patch.object(shutil, "which", return_value=None):
            self.unread("ssh-keygen is not installed")


class TestSignatureOfSomethingElse(ReceiptCase):
    def test_a_receipt_that_changed_by_one_character(self):
        self.sign(self.key, self.gate.NAMESPACE)
        self.receipt.write_bytes(RECEIPT.replace(b"legal", b"Legal"))
        self.assertIn("does not fit the receipt", self.refused())

    def test_a_signature_made_for_another_kind_of_file(self):
        self.sign(self.key, "git")
        self.assertIn("does not fit the receipt", self.refused())


class TestStrangeFiles(ReceiptCase):
    def test_a_receipt_that_is_a_link_a_pipe_or_too_large_is_not_read(self):
        self.sign(self.key, self.gate.NAMESPACE)
        self.receipt.unlink()
        self.receipt.symlink_to(self.key)
        self.assertIn("the receipt cannot be opened", self.refused())
        self.receipt.unlink()
        os.mkfifo(self.receipt)
        self.assertIn("the receipt is no plain file", self.refused())
        self.receipt.unlink()
        self.receipt.write_bytes(b" " * (self.gate.RECEIPT_BYTES + 1))
        self.assertIn("holds more than", self.refused())


if __name__ == "__main__":
    unittest.main()
