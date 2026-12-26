from __future__ import annotations

import hashlib
import json
import os
import pwd
import unittest
from pathlib import Path

import test_operator as base

INSTALLED = Path(pwd.getpwuid(os.getuid()).pw_dir) / ".local" / "share" / "kvb-orchestrator" / "client" / "approval.py"
SHIPPED = base.REPO_ROOT / "orchestrator" / "client" / "approval.py"


class TestQueueKind(unittest.TestCase):
    setUp = base.TestOperator.setUp
    _feedback_settings = base.TestOperator._feedback_settings
    _run = base.TestOperator._run

    def kind(self, slug: str, command: str, *flags: str) -> str | None:
        done = self._run("add", slug, "--dir", self.tmp.name, "--command", command, "--reason", "r", "--check", "manual", *flags)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))[f"operator/{slug}"].get("queue_kind")

    def test_approval_request_commit_and_verify_of_the_installed_client_run_light_whatever_kind_names(self):
        review = "0123456789abcdef"
        for step, tail, flags in (("request", "", ()), ("commit", f" --review {review}", ("--kind", "operator", "--handover", f"review:{review}")), ("verify", "", ("--kind", "operator"))):
            with self.subTest(step=step):
                self.assertEqual(self.kind(step, f"python3 {INSTALLED} {step} --port 8737{tail}", *flags), "test-nostack")

    def test_an_install_row_another_approval_call_the_shipped_or_a_copied_script_and_another_interpreter_keep_the_kind_they_name(self):
        copy = Path(self.tmp.name) / "approval.py"
        for slug, command in (("install", "make orchestrator-install"), ("status", f"python3 {INSTALLED} status"),
                              ("shipped", f"python3 {SHIPPED} request"), ("copy", f"python3 {copy} request"),
                              ("other", f"python {INSTALLED} request"), ("direct", f"{INSTALLED} request")):
            pin = ("--pin", f"{SHIPPED}={hashlib.sha256(SHIPPED.read_bytes()).hexdigest()}") if slug == "shipped" else ()
            with self.subTest(slug=slug):
                if slug == "direct" and not os.access(INSTALLED, os.X_OK):
                    self.skipTest(f"{INSTALLED} is not installed here, and add refuses a program it cannot find")
                self.assertEqual(self.kind(slug, command, "--kind", "operator", *pin), "operator")


if __name__ == "__main__":
    unittest.main()
