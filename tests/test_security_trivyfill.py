from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

import _trivy_fake
import test_security_answer
import test_security_trivydb

OPENSSL = shutil.which("openssl")
trivydb = test_security_trivydb.trivydb


class TestFilling(test_security_trivydb.Shared):
    def fill(self) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "HOME": str(self.base), "SESSION_KEY": "x", "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}
        return subprocess.run([sys.executable, "-I", trivydb.__file__], env=env, capture_output=True, text=True, check=False)

    def ends(self, seconds: float, age: float) -> None:
        (said,) = self.shared.glob("db-*/db/metadata.json")
        now = time.time()
        said.write_text(json.dumps({"NextUpdate": _trivy_fake.stamp(now + seconds), "DownloadedAt": _trivy_fake.stamp(now - age)}), encoding="utf-8")

    def test_the_timer_fills_the_folder_once_and_a_scan_that_may_only_read_uses_it(self):
        for _round in range(2):
            done = self.fill()
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([seen[-1] for seen in self.logged("image")], [False])
        test_security_trivydb.TestFolders.read_only(self, self.shared)
        self.scan(env=self.env)
        self.assertTrue(self.logged("scan")[0][1])
        self.assertEqual(len(self.logged("download")), 1)

    def test_a_computer_without_trivy_is_said_and_holds_no_database(self):
        env = {**os.environ, "HOME": str(self.base), "PATH": str(self.base / "nothing")}
        done = subprocess.run([sys.executable, "-I", trivydb.__file__], env=env, capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 1)
        self.assertIn("no trivy on PATH", done.stderr)
        self.assertFalse(self.shared.exists())

    def test_a_database_that_ends_soon_is_replaced_before_it_ends_once_there_is_a_newer_one(self):
        self.fill()
        ahead = trivydb.AHEAD_SECONDS
        for left, release, downloads in ((ahead + 600, "2", 1), (ahead - 600, "1", 1), (ahead - 600, "2", 2), (-600, "2", 2), (-600, "3", 3)):
            with self.subTest(left=left, release=release):
                self.ends(left, 2 * 3600)
                self.release(release)
                self.assertEqual(self.fill().returncode, 0)
                self.assertEqual(len(self.logged("download")), downloads)
        self.assertEqual(len(self.databases()), 1)

    def test_of_several_valid_databases_the_newest_stays(self):
        self.fill()
        (newest,) = self.shared.glob("db-*")
        for number in range(5):
            older = shutil.copytree(newest, self.shared / f"db-1.0.0@older{number}")
            os.utime(older / "db" / "metadata.json", (number, number))
        self.assertEqual(self.fill().returncode, 0)
        self.assertEqual(self.databases(), [newest.name])

    def test_a_download_that_fails_is_said_keeps_the_old_database_and_is_tried_again_at_once(self):
        self.fill()
        self.ends(600, trivydb.AHEAD_SECONDS)
        self.release("2")
        self.servers("wrong")
        for _round in range(2):
            done = self.fill()
            self.assertEqual(done.returncode, 1)
            self.assertIn("download failed", done.stderr)
        self.assertEqual(len(self.logged("image")), 3)
        self.assertEqual(list(self.shared.glob("failed*")), [])
        self.scan(env=self.env)
        self.assertTrue(self.logged("scan")[0][1])

    def test_a_linked_shared_folder_is_refused(self):
        mine = self.base / "mine"
        mine.mkdir()
        self.shared.parent.mkdir(parents=True)
        self.shared.symlink_to(mine, target_is_directory=True)
        self.assertEqual(self.fill().returncode, 1)
        self.assertEqual(list(mine.iterdir()), [])


class TestCouncil(test_security_trivydb.Shared):
    def council_only(self) -> None:
        self.scan(env=self.env)
        shutil.rmtree(self.second, ignore_errors=True)
        self.second.parent.mkdir(exist_ok=True)
        self.shared.rename(self.second)
        self.forget()

    def test_a_scan_that_may_write_the_first_folder_trusts_no_database_of_the_council(self):
        self.council_only()
        self.scan(env=self.env)
        self.assertEqual(len(self.logged("download")), 2)
        self.assertFalse(self.in_second())

    def test_a_scan_that_may_write_the_first_folder_reads_none_of_the_council_when_its_download_fails(self):
        for mode in ("down", "wrong"):
            with self.subTest(mode=mode):
                self.council_only()
                self.servers(mode)
                self.scan(env=self.env)
                self.assertFalse(self.in_second())
                self.servers("")
                self.forget()
                shutil.rmtree(self.shared)

    def test_what_ended_in_the_folder_of_the_council_goes_only_with_a_scan_that_may_not_write_the_first_one(self):
        self.council_only()
        for said in self.second.glob("db-*/db/metadata.json"):
            said.write_text(json.dumps({"NextUpdate": "2000-01-01T00:00:00Z", "DownloadedAt": "2000-01-01T00:00:00Z"}), encoding="utf-8")
        self.scan(env=self.env)
        self.assertEqual(len(list(self.second.glob("db-*"))), 1)
        test_security_trivydb.TestFolders.read_only(self, self.shared)
        self.forget()
        self.scan(env=self.env)
        self.assertEqual(list(self.second.glob("db-*")), [])

    def test_a_linked_folder_in_the_council_is_refused_and_nothing_behind_it_is_touched(self):
        (self.base / ".cache").write_text("a file", encoding="utf-8")
        mine = self.base / "mine"
        (mine / "partial-photos").mkdir(parents=True)
        self.second.parent.mkdir(exist_ok=True)
        self.second.symlink_to(mine, target_is_directory=True)
        self.assertIn("is left alone", self.scan(env=self.env).stderr)
        self.assertEqual([path.name for path in mine.iterdir()], ["partial-photos"])


@unittest.skipUnless(OPENSSL, "no openssl")
class TestReviewOnARunner(unittest.TestCase):
    limits, git, write = test_security_trivydb.Shared.limits, test_security_trivydb.Shared.git, test_security_trivydb.Shared.write
    pair, answer, lock = test_security_answer.TestAnswer.pair, test_security_answer.TestAnswer.answer, test_security_answer.TestAnswer.lock
    version, logged, databases = test_security_trivydb.Shared.version, test_security_trivydb.Shared.logged, test_security_trivydb.Shared.databases

    def setUp(self):
        test_security_trivydb.Shared.setUp(self)
        self.env["PATH"] += f":{Path(OPENSSL).parent}"
        self.locked = self.base / "answer.cms"
        self.pair("laptop")

    def test_a_script_review_of_three_parts_downloads_once(self):
        for number in range(120):
            self.write(f"part{number}.py", f"v = {number}\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "change")
        done = self.lock()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual([len(self.logged(what)) for what in ("scan", "look")], [3, 3])
        self.assertEqual(len(self.logged("download")), 1)
        self.assertEqual({row[1] for row in self.logged("scan")}, {True})


if __name__ == "__main__":
    unittest.main()
