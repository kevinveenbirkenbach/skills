from __future__ import annotations

import fcntl
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import unittest.mock
from pathlib import Path

import _trivy_fake
import test_security
import test_security_runs

TRIVY = Path(__file__).with_name("_trivy_fake.py")
CURL = Path(__file__).with_name("_curl_fake.py")
ASKING = Path(__file__).with_name("_asking_fake.py")
spec = importlib.util.spec_from_file_location("trivydb", Path(__file__).resolve().parents[1] / "skills" / "kvb-check-security" / "scripts" / "trivydb.py")
trivydb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trivydb)


def planted(program: Path, shebang: str, source: Path) -> None:
    program.write_text(f"{shebang}\n{source.read_text(encoding='utf-8')}", encoding="utf-8")
    program.chmod(0o755)


class Shared(unittest.TestCase):
    limits, git = test_security.TestSecurity.limits, test_security.TestSecurity.git
    write, scan, scans = test_security.TestSecurity.write, test_security.TestSecurity.scan, test_security.TestSecurity.scans

    def setUp(self):
        test_security.TestSecurity.setUp(self)
        shebang = self.medusa.read_text(encoding="utf-8").partition("\n")[0]
        self.medusa.rename(self.bin / "medusa.quiet")
        planted(self.medusa, shebang, ASKING)
        planted(self.bin / "trivy", f"#!{sys.executable}", TRIVY)
        planted(self.bin / "curl", f"#!{sys.executable}", CURL)
        self.version("1.0.0")
        self.shared = self.base / ".cache" / "kvb-security" / "trivy"
        self.second = self.base / "council" / "trivy"
        self.write("app.py", "a = 1\n")
        self.write("new.py", "b = 2\n")

    def version(self, number: str) -> None:
        (self.bin / "version.txt").write_text(number, encoding="utf-8")

    def logged(self, what: str) -> list[list]:
        log = self.bin / "trivy.log"
        lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return [row[1:] for row in map(json.loads, lines) if row[0] == what]

    def servers(self, mode: str) -> None:
        (self.bin / "servers.json").write_text(json.dumps(dict.fromkeys(("public.ecr.aws", "mirror.gcr.io", "ghcr.io"), mode)), encoding="utf-8")

    def release(self, name: str) -> None:
        (self.bin / "release.txt").write_text(name, encoding="utf-8")

    def failed_at(self, moment: float) -> None:
        for marker in self.shared.glob("failed*"):
            os.utime(marker, (moment, moment))

    def later(self) -> None:
        self.failed_at(0)

    def forget(self) -> None:
        (self.base / "council" / "review.sqlite3").unlink()

    def age(self) -> None:
        for said in self.shared.glob("db-*/db/metadata.json"):
            said.write_text(json.dumps({"NextUpdate": "2000-01-01T00:00:00Z", "DownloadedAt": "2000-01-01T00:00:00Z"}), encoding="utf-8")

    def expire(self) -> None:
        self.age()
        self.release("2")

    def databases(self) -> list[str]:
        return sorted(folder.name for folder in self.shared.iterdir() if folder.is_dir())

    def in_second(self) -> bool:
        _cache, given, _seen, database = self.logged("scan")[-1]
        return given and Path(database).is_relative_to(self.second.resolve())

    def close_both(self) -> None:
        (self.base / ".cache").write_text("a file", encoding="utf-8")
        self.close_second()

    def close_second(self) -> None:
        shutil.rmtree(self.second, ignore_errors=True)
        self.second.parent.mkdir(exist_ok=True)
        self.second.write_text("a file", encoding="utf-8")


class TestDownload(Shared):
    def test_the_parts_of_a_review_and_a_later_review_download_the_database_once(self):
        for part in ("app.py", "new.py"):
            self.scan("--exclude", part, env=self.env)
        self.write("app.py", "a = 3\n")
        self.scan(env=self.env)
        self.assertEqual(len(self.logged("scan")), 3)
        self.assertEqual(len(self.logged("download")), 1)
        self.assertEqual(len(self.databases()), 1)

    def test_every_scan_keeps_what_trivy_saw_in_a_folder_of_its_own_that_ends_with_it(self):
        for part in ("app.py", "new.py"):
            self.scan("--exclude", part, env=self.env)
        (first, second) = self.logged("scan")
        self.assertNotEqual(first[0], second[0])
        self.assertEqual([row[2] for row in (first, second)], [False, False])
        self.assertEqual(first[3], second[3])
        self.assertEqual(list(self.shared.rglob("fanal")), [])
        self.assertFalse(any(Path(row[0]).exists() for row in (first, second)))

    def test_an_expired_database_is_downloaded_again_and_replaces_the_old_one(self):
        self.scan(env=self.env)
        old = self.databases()
        self.expire()
        self.forget()
        self.scan(env=self.env)
        self.assertEqual(len(self.logged("download")), 2)
        self.assertEqual(len(self.databases()), 1)
        self.assertNotEqual(self.databases(), old)

    def test_an_old_database_its_servers_still_offer_is_kept_and_not_downloaded_again(self):
        self.scan(env=self.env)
        old = self.databases()
        self.age()
        self.forget()
        self.assertEqual(self.scan(env=self.env).returncode, 0)
        self.assertEqual(len(self.logged("download")), 1)
        self.assertEqual(self.databases(), old)
        self.assertEqual({row[1] for row in self.logged("scan")}, {True})

    def test_an_old_database_that_changed_since_its_download_is_replaced_though_its_servers_offer_it(self):
        self.scan(env=self.env)
        (folder,) = self.shared.glob("db-*/db")
        (folder / "trivy.db").write_text("changed", encoding="utf-8")
        self.age()
        self.forget()
        self.scan(env=self.env)
        self.assertEqual(len(self.logged("download")), 2)
        self.assertEqual([path.read_text(encoding="utf-8") for path in self.shared.glob("db-*/db/trivy.db")], ["db 1"])

    def test_a_database_another_scan_still_reads_stays(self):
        self.scan(env=self.env)
        (old,) = self.databases()
        with (self.shared / old / "lock").open("ab") as reader:
            fcntl.flock(reader, fcntl.LOCK_SH)
            self.expire()
            self.forget()
            self.scan(env=self.env)
            self.assertTrue((self.shared / old / "db" / "trivy.db").is_file())
        self.assertEqual(len(self.databases()), 2)

    def test_each_version_of_trivy_reads_a_database_of_its_own_and_leaves_the_others_while_fresh(self):
        for number in ("1.0.0", "2.0.0", "1.0.0"):
            self.version(number)
            self.scan(env=self.env)
            self.forget()
        self.assertEqual(len(self.logged("download")), 2)
        self.assertEqual(len(self.databases()), 2)
        first, second, third = self.logged("scan")
        self.assertEqual((first[1], second[1], third[1]), (True, True, True))
        self.assertNotEqual(first[3], second[3])
        self.assertEqual(first[3], third[3])
        self.expire()
        self.scan(env=self.env)
        self.assertEqual(len(self.databases()), 1)

    def test_a_download_that_failed_is_said_and_not_tried_again_within_the_hour(self):
        self.servers("wrong")
        said = self.scan("--exclude", "app.py", env=self.env).stderr
        again = self.scan("--exclude", "new.py", env=self.env).stderr
        self.assertIn("trivy", said)
        self.assertIn("trivy", again)
        self.assertEqual(len(self.logged("image")), 1)
        self.servers("")
        self.later()
        self.forget()
        self.scan(env=self.env)
        self.assertEqual(len(self.logged("image")), 2)
        self.assertTrue(self.logged("scan")[-1][1])

    def failed_once(self) -> None:
        self.servers("wrong")
        self.scan(env=self.env)
        self.servers("")
        self.forget()

    def test_a_scan_that_may_not_reach_the_servers_or_their_data_holds_up_no_other_one(self):
        for mode in ("down", "broken"):
            with self.subTest(mode=mode):
                self.servers(mode)
                self.scan(env=self.env)
                self.forget()
                self.servers("")
                self.assertEqual(self.scan(env=self.env).returncode, 0)
                self.assertTrue(self.logged("scan")[-1][1])
                shutil.rmtree(self.shared)
                self.forget()

    def test_scans_that_start_together_download_the_database_once(self):
        command = [sys.executable, str(test_security_runs.SECURITY), "--repo", str(self.repo), "--base", "HEAD", "--exclude"]
        both = [subprocess.Popen([*command, part], cwd=self.base, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for part in ("app.py", "new.py")]
        self.assertEqual([scan.wait(timeout=60) for scan in both], [0, 0])
        self.assertEqual(len(self.logged("download")), 1)
        self.assertEqual([row[1] for row in self.logged("scan")], [True, True])

    def test_what_a_stopped_download_left_goes_with_the_next_one(self):
        (self.shared / "partial-left" / "db").mkdir(parents=True)
        self.servers("down")
        self.scan(env=self.env)
        self.assertEqual(self.databases(), [])

    def test_a_failed_download_of_one_version_stops_no_other_version(self):
        self.failed_once()
        self.version("2.0.0")
        self.scan(env=self.env)
        self.assertEqual(len(self.logged("image")), 2)
        self.assertTrue(self.logged("scan")[-1][1])

    def test_a_failure_dated_after_now_does_not_block_the_download(self):
        self.failed_once()
        self.failed_at(time.time() + 10 * 86400)
        self.scan(env=self.env)
        self.assertEqual(len(self.logged("image")), 2)

    def test_an_offline_trivy_gets_no_database_anywhere_and_nothing_half_stays(self):
        (self.bin / "offline").touch()
        self.scan(env=self.env)
        (seen,) = self.logged("blind")
        self.assertFalse(seen[1])
        self.assertTrue(seen[0].endswith("/home/.cache/trivy"), seen[0])
        self.assertEqual(self.logged("download"), [])
        self.assertEqual(self.databases(), [])

    def lying(self, database: str, **said: float) -> subprocess.CompletedProcess[str]:
        """Args:
            database: what the shared database holds after the first scan.
            said: the times its metadata names, seconds from now.

        Returns:
            The next scan of the same files.
        """
        self.scan(env=self.env)
        (folder,) = self.shared.glob("db-*/db")
        (folder / "trivy.db").write_text(database, encoding="utf-8")
        (folder / "metadata.json").write_text(json.dumps({key: _trivy_fake.stamp(time.time() + away) for key, away in said.items()}), encoding="utf-8")
        self.forget()
        return self.scan(env=self.env)

    def test_a_scan_whose_trivy_has_no_database_never_ends_clean(self):
        (self.bin / "offline").touch()
        done = self.scan(env=self.env)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(trivydb.BLIND, done.stdout + done.stderr)
        self.assertEqual(self.logged("scan"), [])
        (self.bin / "offline").unlink()
        self.later()
        self.assertEqual(self.scan(env=self.env).returncode, 0)

    def test_an_empty_database_never_ends_clean(self):
        done = self.lying("", NextUpdate=3600, DownloadedAt=-60)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(trivydb.BLIND, done.stdout + done.stderr)

    def test_a_database_that_names_a_far_end_or_a_download_after_now_is_replaced(self):
        for said in ({"NextUpdate": 70 * 365 * 86400, "DownloadedAt": -2 * 86400}, {"NextUpdate": 86400, "DownloadedAt": 3600}):
            with self.subTest(said=said):
                self.assertEqual(self.lying("", **said).returncode, 0)
                shutil.rmtree(self.shared)
                self.forget()
        self.assertEqual(len(self.logged("download")), 4)

    def test_a_scan_that_cannot_write_the_first_folder_shares_the_one_of_the_council(self):
        (self.base / ".cache").write_text("a file", encoding="utf-8")
        for part in ("app.py", "new.py"):
            self.assertNotIn(trivydb.FALLBACK, self.scan("--exclude", part, env=self.env).stderr)
        self.assertEqual(len(self.logged("download")), 1)
        self.assertEqual({(row[1], Path(row[3]).parents[1]) for row in self.logged("scan")}, {(True, self.second.resolve())})

    def test_without_any_shared_folder_this_is_said_and_each_scan_fetches_its_own(self):
        self.close_both()
        said = self.scan(env=self.env).stderr
        self.assertIn("trivy", said)
        (seen,) = self.logged("scan")
        self.assertFalse(seen[1])

    def test_the_memory_of_findings_keys_a_file_alike_with_and_without_the_shared_database(self):
        self.close_both()
        self.scan(env=self.env)
        self.assertFalse(self.logged("scan")[-1][1])
        alone = sorted(row[0] for row in self.scans())
        self.forget()
        (self.base / ".cache").unlink()
        self.second.unlink()
        self.scan(env=self.env)
        self.assertTrue(self.logged("scan")[-1][1])
        self.assertEqual(sorted(row[0] for row in self.scans()), alone)
        self.assertEqual(len(alone), 2)


class TestStopped(Shared):
    started = test_security_runs.TestSecurity.started

    def test_a_scan_that_is_ended_takes_its_running_trivy_along(self):
        cases = [("--version", signal.SIGTERM), ("image", signal.SIGTERM), ("image", signal.SIGINT), ("image", signal.SIGHUP), ("image", signal.SIGKILL), ("fs", signal.SIGTERM)]
        for step, number in cases:
            with self.subTest(step=step, signal=number.name):
                shutil.rmtree(self.shared, ignore_errors=True)
                (self.bin / "trivy.pid").unlink(missing_ok=True)
                (self.bin / "hangs").write_text(step, encoding="utf-8")
                scan = subprocess.Popen(
                    [sys.executable, str(test_security_runs.SECURITY), "--repo", str(self.repo), "--base", "HEAD"], cwd=self.base,
                    env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                )
                [trivy] = self.started("trivy.pid")
                scan.send_signal(number)
                self.assertEqual(scan.wait(timeout=20), -number)
                self.assertTrue(test_security_runs.gone(trivy))


class TestFolders(Shared):
    def direct(self) -> dict:
        env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}
        with unittest.mock.patch.dict(os.environ, {"HOME": str(self.base), "AGENTS_COUNCIL_ROOT": str(self.base / "council")}), trivydb.shared(self.base / "private", env) as seen:
            return seen

    def made(self, folder: Path) -> Path:
        folder.mkdir(parents=True)
        return folder

    def test_a_linked_shared_folder_is_refused_and_nothing_behind_it_is_touched(self):
        mine = self.made(self.base / "mine")
        self.made(mine / "photos")
        self.made(mine / "db-1.0.0@old")
        self.made(self.shared.parent)
        self.shared.symlink_to(mine, target_is_directory=True)
        said = self.scan(env=self.env).stderr
        self.assertIn("is a link", said)
        self.assertEqual(sorted(path.name for path in mine.rglob("*")), ["db-1.0.0@old", "photos"])
        self.assertTrue(self.in_second())

    def test_a_shared_folder_of_another_user_is_refused(self):
        with unittest.mock.patch.object(os, "getuid", return_value=os.getuid() + 1):
            self.assertNotIn("TRIVY_CACHE_DIR", self.direct())
        self.assertEqual(self.logged("image"), [])

    def test_only_folders_of_databases_and_broken_off_downloads_are_removed(self):
        self.made(self.shared / "notes")
        self.made(self.shared / "partial-left")
        self.made(self.shared / "db-0.1.0@old")
        self.scan(env=self.env)
        self.assertEqual([name.partition("@")[0] for name in self.databases()], ["db-1.0.0", "notes"])

    def test_a_link_inside_the_shared_folder_is_neither_read_nor_locked_nor_removed(self):
        fresh = self.made(self.base / "fresh" / "db")
        (fresh / "trivy.db").write_text("foreign", encoding="utf-8")
        (fresh / "metadata.json").write_text(json.dumps({"NextUpdate": "2999-01-01T00:00:00Z", "DownloadedAt": "2999-01-01T00:00:00Z"}), encoding="utf-8")
        empty = self.made(self.base / "empty")
        self.made(self.shared)
        (self.shared / "db-1.0.0@link").symlink_to(fresh.parent, target_is_directory=True)
        (self.shared / "db-0.1.0@link").symlink_to(empty, target_is_directory=True)
        self.scan(env=self.env)
        self.assertNotEqual(self.logged("scan")[0][3], str(fresh))
        self.assertEqual([(fresh.parent / "lock").exists(), (empty / "lock").exists()], [False, False])
        self.assertTrue((self.shared / "db-1.0.0@link").is_symlink() and (self.shared / "db-0.1.0@link").is_symlink())

    def test_a_scanner_that_names_no_version_is_said_and_fetches_its_own(self):
        self.version("")
        self.assertIn("trivy", self.scan(env=self.env).stderr)
        self.assertEqual(self.logged("image"), [])

    def test_a_link_where_a_file_of_the_shared_folder_belongs_creates_nothing_behind_it(self):
        outside = self.made(self.base / "outside")
        for name, mode in (("lock", ""), ("failed-1.0.0", "wrong"), ("db-0.1.0@old/lock", "")):
            with self.subTest(name=name):
                shutil.rmtree(self.shared, ignore_errors=True)
                self.made((self.shared / name).parent)
                (self.shared / name).symlink_to(outside / "made")
                self.servers(mode)
                self.scan(env=self.env)
                self.assertEqual(list(outside.iterdir()), [])
                self.forget()

    def test_a_linked_parent_of_the_shared_folder_is_refused_too(self):
        mine = self.made(self.base / "mine")
        self.made(mine / "trivy" / "db-photos")
        self.made(self.shared.parent.parent)
        self.shared.parent.symlink_to(mine, target_is_directory=True)
        self.assertIn("is a link", self.scan(env=self.env).stderr)
        self.assertEqual(sorted(path.name for path in mine.rglob("*")), ["db-photos", "trivy"])

    def read_only(self, folder: Path) -> None:
        """Args:
            folder: closed for writing with all in it until the test ends.
        """
        for path in [folder, *folder.rglob("*")]:
            self.addCleanup(path.chmod, path.stat().st_mode)
        for path in [*folder.rglob("*"), folder]:
            path.chmod(0o500 if path.is_dir() else 0o400)

    def test_a_scan_that_may_only_read_the_shared_folder_uses_its_database_and_leaves_it_as_it_is(self):
        self.scan(env=self.env)
        self.forget()
        self.read_only(self.shared)
        done = self.scan(env=self.env)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn(trivydb.FALLBACK, done.stderr)
        self.assertEqual(len(self.logged("download")), 1)
        first, second = self.logged("scan")
        self.assertEqual((second[1], second[3]), (True, first[3]))

    def test_a_database_that_may_only_be_read_and_has_ended_is_not_used(self):
        self.scan(env=self.env)
        self.forget()
        self.expire()
        self.read_only(self.shared)
        self.assertEqual(self.scan(env=self.env).returncode, 0)
        self.assertTrue(self.in_second())

    def test_a_database_that_is_being_removed_or_has_no_lock_is_not_lent(self):
        self.scan(env=self.env)
        self.close_second()
        (folder,) = self.shared.glob("db-*")
        self.read_only(self.shared)
        with (folder / "lock").open("rb") as remover:
            fcntl.flock(remover, fcntl.LOCK_EX)
            self.assertNotIn("TRIVY_CACHE_DIR", self.direct())
        self.assertIn("TRIVY_CACHE_DIR", self.direct())
        folder.chmod(0o700)
        gone = (folder / "lock").rename(folder / "gone")
        self.addCleanup(gone.rename, folder / "lock")
        self.assertNotIn("TRIVY_CACHE_DIR", self.direct())

    def test_a_lent_database_is_not_removed_while_it_is_read(self):
        self.scan(env=self.env)
        (folder,) = self.shared.glob("db-*")
        found = trivydb.lent(str(self.bin / "trivy"), self.shared, {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"})
        with found[1]:
            self.expire()
            trivydb.pruned(self.shared, self.base, "db-1.0.0@")
            self.assertTrue(folder.is_dir())
        trivydb.pruned(self.shared, self.base, "db-1.0.0@")
        self.assertFalse(folder.exists())

    def test_a_scan_that_may_write_waits_for_no_download_while_a_valid_database_lies_there(self):
        self.scan(env=self.env)
        with (self.shared / "lock").open("ab") as filling, unittest.mock.patch.object(trivydb, "FILL_SECONDS", 0.2):
            fcntl.flock(filling, fcntl.LOCK_EX)
            self.assertIn("TRIVY_CACHE_DIR", self.direct())

    def test_a_lock_that_is_never_given_back_is_waited_for_only_so_long(self):
        self.made(self.shared)
        seen = []
        with (self.shared / "lock").open("ab") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            waiting = threading.Thread(target=lambda: seen.append(self.direct()), daemon=True)
            with unittest.mock.patch.object(trivydb, "FILL_SECONDS", 0.2):
                waiting.start()
                waiting.join(10)
            self.assertFalse(waiting.is_alive())
        self.assertNotIn("TRIVY_CACHE_DIR", seen[0])


if __name__ == "__main__":
    unittest.main()
