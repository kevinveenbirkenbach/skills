"""A scan on another machine comes back locked and spares the laptop its own."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest.mock
from collections.abc import Callable
from pathlib import Path

import test_security
from test_security_cloud import SCANNERS

Fixture = test_security.TestSecurity
ANSWER = test_security.SECURITY.with_name("answer.py")
OPENSSL = shutil.which("openssl")
MIB = 1 << 20


@unittest.skipUnless(OPENSSL, "no openssl")
class TestAnswer(unittest.TestCase):
    limits, git, write, scan, scans = Fixture.limits, Fixture.git, Fixture.write, Fixture.scan, Fixture.scans

    def setUp(self):
        Fixture.setUp(self)
        self.env["PATH"] += f":{Path(OPENSSL).parent}"
        self.locked = self.base / "answer.cms"
        self.key = "laptop"
        self.pair(self.key)

    def pair(self, name: str) -> None:
        subprocess.run(
            [OPENSSL, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=script review", "-days", "2",
             "-keyout", str(self.base / f"{name}.key"), "-out", str(self.base / f"{name}.pem")],
            capture_output=True, check=True,
        )

    def commit(self) -> str:
        """Returns:
            The commit of a change onto the base with one finding in two files.
        """
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        self.write("plain.py", "b = 2\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "change")
        return self.head()

    def head(self) -> str:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def answer(self, *words: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(ANSWER), *words, "--certificate", str(self.base / "laptop.pem")],
            cwd=self.base, env={**self.env, **env}, capture_output=True, text=True, check=False,
        )

    def lock(self, **env: str) -> subprocess.CompletedProcess:
        return self.answer("lock", "--repo", str(self.repo), "--base", "HEAD~1", "--out", str(self.locked), **env)

    def take(self, head: str, **env: str) -> subprocess.CompletedProcess:
        return self.answer("take", "--repo", str(self.repo), "--base", "HEAD~1", "--head", head, "--answer", str(self.locked), "--key", str(self.base / f"{self.key}.key"), **env)

    def laptop(self) -> dict:
        """Returns:
            What the laptop's own scan of the same change says, and whether it
            started the scanner for it as `ran`.
        """
        seen = self.bin / "seen.json"
        seen.unlink(missing_ok=True)
        done = subprocess.run(
            [sys.executable, str(test_security.SECURITY), "--repo", str(self.repo), "--base", "HEAD~1", "--json"],
            cwd=self.base, env=self.env, capture_output=True, text=True, check=False,
        )
        return {**json.loads(done.stdout), "ran": seen.exists()}

    def test_a_taken_answer_spares_the_laptop_the_scanner_and_says_the_same(self):
        (self.package / "scanners/__init__.py").write_text(SCANNERS, encoding="utf-8")
        head = self.commit()
        locked = self.lock()
        self.assertEqual((locked.returncode, locked.stdout, locked.stderr), (0, "", ""))
        self.assertEqual(self.scans(), [])
        own = self.laptop()
        self.assertTrue(own["ran"])
        shutil.rmtree(self.base / "council")
        taken = self.take(head)
        self.assertEqual((taken.returncode, taken.stdout), (0, "taken: 2 files\n"), taken.stderr)
        spared = self.laptop()
        self.assertFalse(spared["ran"])
        self.assertEqual((spared["high"], spared["files"]), (1, 2))
        self.assertEqual({**spared, "ran": True}, own)

    def test_the_locked_answer_shows_neither_a_finding_nor_how_many_there_are(self):
        self.commit()
        self.lock()
        one = self.locked.read_bytes()
        self.write("more.py", "c = 3  # MARK-CRITICAL\n" * 40)
        self.git("add", "-A")
        self.git("commit", "-qm", "more")
        self.lock()
        self.assertEqual(len(self.locked.read_bytes()), len(one))
        self.assertGreater(len(one), MIB)
        self.assertNotIn(b"app.py", one)

    def test_a_scan_that_does_not_end_well_locks_nothing(self):
        self.commit()
        for env in ({"FAKE_MEDUSA_EXIT": "3"}, {"FAKE_MEDUSA_SHAPE": "other"}, {"PATH": test_security.GIT_DIR}):
            with self.subTest(env=env):
                done = self.lock(**env)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertFalse(self.locked.exists())

    def test_a_change_the_scanner_never_covers_is_an_empty_answer(self):
        self.write("notes.txt", "plain\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "notes")
        self.assertEqual(self.lock().returncode, 0)
        self.assertEqual(self.take(self.head()).stdout, "taken: 0 files\n")

    def test_a_file_no_scanner_reads_refuses_no_answer_and_does_not_count_as_read(self):
        (self.package / "scanners/__init__.py").write_text(SCANNERS, encoding="utf-8")
        self.write("odd.json", "MARK-UNREAD\n")
        head = self.commit()
        self.assertEqual(self.lock().returncode, 0)
        self.assertEqual(self.take(head).returncode, 0)
        spared = self.laptop()
        self.assertEqual((spared["ran"], spared["files"]), (False, 2))

    def test_no_linter_obeys_a_settings_file_of_the_change_and_it_is_still_read(self):
        self.write(".eslintrc.json", "{}  # MARK-HIGH\n")
        self.write("deep/.bandit", "skips: B102\n")
        self.commit()
        own = self.laptop()
        self.assertEqual(sorted(row["path"] for row in own["findings"]), [".eslintrc.json", "app.py"])
        self.assertEqual(own["not_covered"], ["deep/.bandit"])
        handed = json.loads((self.bin / "seen.json").read_text(encoding="utf-8"))
        self.assertEqual([name for name in handed if "eslintrc" in name or "bandit" in name], [])

    def test_a_scan_that_lost_a_file_is_no_answer(self):
        self.commit()
        self.assertEqual(self.lock(FAKE_MEDUSA_LOSE="plain.py").returncode, 1)
        self.assertFalse(self.locked.exists())

    def test_a_scan_that_breaks_off_in_two_parts_names_both_reasons(self):
        self.limits(lines="3")
        for name in ("one.py", "two.py"):
            self.write(name, "a = 1\n" * 9)
        for number in range(test_security.security_module().imported("kvb_test_shelf", ANSWER.with_name("shelf.py")).PART_FILES):
            self.write(f"part{number:03}.json", "{}\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "two long files")
        done = self.lock()
        self.assertEqual((done.returncode, self.locked.exists()), (1, False), done.stderr)
        self.assertIn("one.py has", done.stdout)
        self.assertIn("two.py has", done.stdout)

    def test_the_parts_share_one_time_budget_and_a_program_that_fails_keeps_the_reasons_before_it(self):
        security = test_security.security_module()
        with unittest.mock.patch.dict(sys.modules, {"security": security}):
            answer = security.imported("kvb_test_answer", ANSWER)
        names = [f"part{number:03}.json" for number in range(3 * security.imported("kvb_test_shelf", security.SHELF).PART_FILES)]
        for name in names:
            self.write(name, "{}\n")
        left, clock = [], [0.0]

        def scan(*given: object) -> tuple[int, list, list]:
            left.append(given[-1].deadline)
            clock[0] += answer.DEADLINE / 2 + 1
            raise (security.Incomplete("ran too long"), OSError("no room"), security.Uncovered("never read"))[len(left) - 1]

        with (
            unittest.mock.patch.object(security, "scan", scan), unittest.mock.patch.object(security, "changed", lambda *_: names),
            unittest.mock.patch.object(answer.time, "monotonic", lambda: clock[0]), self.assertRaises(answer.Refused) as refused,
        ):
            answer.scanned(self.repo, "HEAD", answer.Caught())
        self.assertEqual(left, [answer.DEADLINE, answer.DEADLINE // 2 - 1, 1])
        self.assertEqual(str(refused.exception), "ran too long\nno room\nnever read")

    def test_a_change_in_parts_gets_the_keys_of_the_parts_a_review_makes(self):
        limit = test_security.security_module().imported("kvb_test_shelf", ANSWER.with_name("shelf.py")).PART_FILES
        for number in range(limit + 1):
            self.write(f"part{number:03}.json", "{}\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "many")
        self.assertEqual(self.lock().returncode, 0)
        self.assertEqual(self.take(self.head()).stdout, f"taken: {limit + 1} files\n")
        names = sorted(f"part{number:03}.json" for number in range(limit + 1))
        seen = self.bin / "seen.json"
        for part, ran in ((names[0::2], False), (names[1::2], False), (names, True)):
            with self.subTest(files=len(part)):
                seen.unlink(missing_ok=True)
                others = [word for name in names if name not in part for word in ("--exclude", name)]
                done = subprocess.run([sys.executable, str(test_security.SECURITY), "--repo", str(self.repo), "--base", "HEAD~1", "--json", *others], cwd=self.base, env=self.env, capture_output=True, text=True, check=False)
                self.assertEqual((json.loads(done.stdout)["files"], seen.exists()), (len(part), ran), done.stderr)

    def test_findings_that_were_not_kept_are_never_called_taken(self):
        head = self.commit()
        self.lock()
        blocked = self.base / "blocked"
        blocked.write_text("a file where the memory wants a folder", encoding="utf-8")
        done = self.take(head, AGENTS_COUNCIL_ROOT=str(blocked))
        self.assertEqual((done.returncode, "taken" in done.stdout), (1, False), done.stderr)

    def test_a_machine_that_deals_the_work_out_differently_keeps_the_key_and_one_with_other_linters_does_not(self):
        head = self.commit()
        (self.package / "scanners").mkdir(exist_ok=True)
        (self.package / "scanners/lint.py").write_text("class A:\n    def get_tool_name(self) -> str:\n        return \"lintx\"\n", encoding="utf-8")
        self.lock()
        dealer = self.package / "core/parallel.py"
        dealer.with_name("parallel.py.before").write_bytes(dealer.read_bytes())
        dealer.write_text(dealer.read_text(encoding="utf-8") + "SLICES = 4\n", encoding="utf-8")
        self.assertEqual(self.take(head).returncode, 0)
        tool = self.bin / "lintx"
        tool.write_text("#!/bin/sh\n", encoding="utf-8")
        tool.chmod(0o755)
        self.assertIn("refused: another scanner", self.take(head).stdout)

    def relocked(self, change: Callable[[dict], dict]) -> None:
        """Args:
            change: gets the findings per key of the locked answer and
                returns the ones it is locked with again.
        """
        certificate = ["-recip", str(self.base / "laptop.pem")]
        opened = subprocess.run([OPENSSL, "cms", "-decrypt", "-binary", "-inform", "DER", *certificate, "-inkey", str(self.base / "laptop.key"), "-in", str(self.locked)], capture_output=True, check=True).stdout
        whole = json.loads(opened)
        text = json.dumps({**whole, "scans": change(whole["scans"])}).encode()
        self.locked.write_bytes(subprocess.run([OPENSSL, "cms", "-encrypt", "-binary", "-aes-256-gcm", "-outform", "DER", certificate[1]], input=text, capture_output=True, check=True).stdout)

    def test_only_the_files_of_the_change_are_kept_and_none_may_be_missing(self):
        head = self.commit()
        self.lock()
        self.relocked(lambda scans: {**scans, "f" * 64: []})
        self.assertEqual(self.take(head).stdout, "taken: 2 files\n")
        self.assertNotIn("f" * 64, [key for key, _, _ in self.scans()])
        shutil.rmtree(self.base / "council")
        self.relocked(lambda scans: dict(list(scans.items())[1:]))
        self.assertIn("refused: the answer lacks a file", self.take(head).stdout)
        self.assertEqual(self.scans(), [])

    def test_a_scanner_that_finds_nothing_in_a_planted_fault_locks_nothing(self):
        self.commit()
        for name, proof in (("semgrep", "check_id"), ("trivy", "VulnerabilityID")):
            with self.subTest(name=name):
                tool = self.bin / name
                tool.write_text(f"#!/bin/sh\necho '{{\"{proof}\": 1}}'\n", encoding="utf-8")
                tool.chmod(0o755)
                self.assertEqual(self.lock().returncode, 0)
                self.locked.unlink()
                tool.write_text("#!/bin/sh\necho '{\"results\": []}'\n", encoding="utf-8")
                self.assertEqual((self.lock().returncode, self.locked.exists()), (1, False))
                tool.unlink()

    def test_the_linter_that_runs_what_it_reads_is_hidden_from_the_scanner_and_no_other_one(self):
        shelf = test_security.security_module().imported("kvb_test_shelf", ANSWER.with_name("shelf.py"))
        folder, work = self.base / "tools", self.base / "work"
        work.mkdir()
        folder.mkdir()
        for name in (shelf.RUNS_WHAT_IT_READS, "lintx"):
            (folder / name).write_text("#!/bin/sh\n", encoding="utf-8")
            (folder / name).chmod(0o755)
        path = shelf.programs(f"{folder}{os.pathsep}{self.bin}", work)
        self.assertEqual([bool(shutil.which(name, path=path)) for name in (shelf.RUNS_WHAT_IT_READS, "lintx", "medusa")], [False, True, True])
        head = self.commit()
        (self.package / "scanners").mkdir(exist_ok=True)
        (self.package / "scanners/lint.py").write_text(f"class A:\n    def get_tool_name(self) -> str:\n        return \"{shelf.RUNS_WHAT_IT_READS}\"\n", encoding="utf-8")
        self.lock()
        self.env["PATH"] = f"{folder}{os.pathsep}{self.env['PATH']}"
        self.assertEqual(self.take(head).returncode, 0, "a machine that has it scans with the same linters")

    def test_a_second_report_beside_the_one_of_the_scanner_is_read_by_nobody(self):
        security, reports = test_security.security_module(), self.base / "reports"
        reports.mkdir()
        report = json.dumps({"findings": [], "scan_summary": {"files_scanned": 1, "lines_scanned": 1}})
        (reports / "medusa-scan-1.json").write_text(report, encoding="utf-8")
        (reports / "medusa-scan-1-raw-payloads.json").write_text(json.dumps({"payloads": {}}), encoding="utf-8")
        self.assertEqual(security.findings(reports, self.repo, {})[0], [])
        (reports / "medusa-scan-zz.json").write_text(report, encoding="utf-8")
        with self.assertRaises(security.Unreadable):
            security.findings(reports, self.repo, {})

    def test_another_time_or_path_of_the_same_scanner_starts_no_second_scan(self):
        self.commit()
        self.assertTrue(self.laptop()["ran"])
        medusa = self.bin / "medusa"
        os.utime(medusa, ns=(medusa.stat().st_atime_ns, medusa.stat().st_mtime_ns + 1))
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        self.env["PATH"] += f":{elsewhere}"
        self.assertFalse(self.laptop()["ran"])

    def test_an_answer_for_another_commit_key_or_scanner_is_refused_and_keeps_nothing(self):
        head = self.commit()
        self.lock()
        self.assertIn("refused: the answer is for another commit", self.take("0" * 40).stdout)
        self.key = "stranger"
        self.pair(self.key)
        self.assertIn("refused: openssl cannot", self.take(head).stdout)
        self.key = "laptop"
        (self.package / "rules.yaml").write_text("new: rule\n", encoding="utf-8")
        self.assertIn("refused: another scanner", self.take(head).stdout)
        (self.package / "rules.yaml").unlink()
        self.assertEqual(self.scans(), [])
        self.assertEqual(self.take(head).returncode, 0)
        self.assertEqual(len(self.scans()), 2)

    def test_no_take_says_a_line_of_the_key(self):
        head = self.commit()
        self.lock()
        for key, code in (("laptop", 0), ("stranger", 1)):
            with self.subTest(key=key):
                self.key = key
                if key != "laptop":
                    self.pair(key)
                done = self.take(head)
                self.assertEqual(done.returncode, code, done.stdout + done.stderr)
                lines = (self.base / f"{key}.key").read_text(encoding="utf-8").split()
                self.assertGreater(len(lines), 5)
                self.assertEqual([line for line in lines if len(line) > 20 and line in done.stdout + done.stderr], [])

    def test_a_locked_text_of_another_shape_is_refused(self):
        head = self.commit()
        self.lock()
        opened = subprocess.run(
            [OPENSSL, "cms", "-decrypt", "-binary", "-inform", "DER", "-recip", str(self.base / "laptop.pem"), "-inkey", str(self.base / "laptop.key"), "-in", str(self.locked)],
            capture_output=True, check=True,
        ).stdout
        whole = json.loads(opened)
        self.assertEqual(len(opened), MIB)
        spoiled = {key: [{"rule": "x"}] for key in whole["scans"]}
        for text in (b"no json", b"[]", json.dumps({**whole, "norm": 2}).encode(), json.dumps({**whole, "more": 1}).encode(), json.dumps({**whole, "scans": spoiled}).encode()):
            with self.subTest(text=text[:20]):
                locked = subprocess.run([OPENSSL, "cms", "-encrypt", "-binary", "-aes-256-gcm", "-outform", "DER", str(self.base / "laptop.pem")], input=text, capture_output=True, check=True).stdout
                self.locked.write_bytes(locked)
                self.assertEqual(self.take(head).returncode, 1)
                self.assertEqual(self.scans(), [])


if __name__ == "__main__":
    unittest.main()
