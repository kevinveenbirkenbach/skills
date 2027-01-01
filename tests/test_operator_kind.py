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
    def setUp(self):
        base.TestOperator.setUp(self)
        self.env["KVB_ROW_ADDED_BY"] = "hub"

    _feedback_settings = base.TestOperator._feedback_settings
    _run = base.TestOperator._run
    _as = base.TestOperator._as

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

    def test_a_kind_no_config_can_confirm_is_said_with_the_fault_of_the_config(self):
        config = Path(self.env["HOME"]) / ".claude" / "agents-council" / "config.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        add = ("--dir", self.tmp.name, "--command", "docker system prune", "--reason", "r", "--check", "manual", "--kind", "no-such-kind")
        config.write_text('{"slot_need_gb": {"test": 1}}', encoding="utf-8")
        self.assertIn("is no key of slot_need_gb", self._run("add", "clean", *add).stderr)
        config.write_text('{"slot_need_gb": ', encoding="utf-8")
        done = self._run("add", "clean", *add)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("--kind no-such-kind is not checked", done.stderr)

    def test_the_disk_need_a_row_states_stays_on_it_until_it_is_added_without_one(self):
        def need(*flags: str) -> object:
            self.kind("clean", "docker system prune", "--kind", "operator", *flags)
            return json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))["operator/clean"].get("need_gb")
        self.assertEqual([need("--need-gb", "0"), need("--need-gb", "2"), need()], [0, 2, None])

    def test_a_row_that_joins_its_twin_says_that_the_need_of_the_twin_stays(self):
        said = []
        for sid, slug, flags in (("s1", "clean", ("--need-gb", "2")), ("s2", "again", ("--need-gb", "0")), ("s3", "same", ("--need-gb", "2")), ("s4", "none", ())):
            done = self._as(sid, "add", slug, "--dir", self.tmp.name, "--command", "docker system prune", "--reason", "r", "--check", "manual", "--kind", "operator", *flags)
            self.assertEqual(done.returncode, 0, done.stderr)
            said.append(done.stdout.splitlines()[0])
        joined = "joined operator/clean: it holds the same command in the same directory"
        self.assertEqual(said[1:], [f"{joined}; --need-gb 0 is not taken, the row states 2 GB", joined, joined])
        self.assertEqual(json.loads((self.root / "rasci.json").read_text(encoding="utf-8"))["operator/clean"]["need_gb"], 2)

    def test_a_negative_need_and_one_that_is_no_whole_number_are_refused_and_add_no_row(self):
        for wrong in ("-1", "2.5", "five", "", "nan", "inf", "5 GB", "1000000", "\u0665"):
            for more in ((), ("--dry-run",)):
                with self.subTest(wrong=wrong, more=more):
                    done = self._run("add", "clean", "--dir", self.tmp.name, "--command", "docker system prune", "--reason", "r", "--check", "manual", "--kind", "operator", f"--need-gb={wrong}", *more)
                    self.assertEqual(done.returncode, 2, done.stdout)
                    self.assertIn("is no whole number of GB from 0", done.stderr)
        self.assertFalse((self.root / "rasci.json").exists())

    def test_a_row_the_hub_runner_never_holds_takes_no_need(self):
        for words in (("--command", "decide: keep it", "--check", "decision", "--option", "Yes=keep", "--option", "No=drop"), ("--command", "sudo reboot", "--check", "manual")):
            with self.subTest(words=words):
                done = self._run("add", "never", "--dir", self.tmp.name, "--reason", "r", "--need-gb", "0", *words)
                self.assertEqual(done.returncode, 2, done.stdout)
                self.assertIn("needs a row the hub runner holds", done.stderr)
        self.assertFalse((self.root / "rasci.json").exists())


if __name__ == "__main__":
    unittest.main()
