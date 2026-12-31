"""A second security scan reads only what changed and still answers like a scan of everything."""

from __future__ import annotations

import json
import shutil
import unittest

import test_security
from test_security_cloud import SCANNERS

Fixture = test_security.TestSecurity


class TestShelf(unittest.TestCase):
    setUp, limits, git, write, scan, accept, stored, scans = (
        Fixture.setUp, Fixture.limits, Fixture.git, Fixture.write, Fixture.scan, Fixture.accept, Fixture.stored, Fixture.scans,
    )

    def seen(self) -> list[str]:
        """Returns:
            the files the last scan gave medusa, none when it did not start.
        """
        path = self.bin / "seen.json"
        if not path.exists():
            return []
        files = json.loads(path.read_text(encoding="utf-8"))
        path.unlink()
        return files

    def answered(self) -> dict:
        return json.loads(self.scan("--json", env=self.env).stdout)

    def whole(self) -> dict:
        """Returns:
            the answer of a scan that remembers nothing.
        """
        shutil.rmtree(self.base / "council")
        answer = self.answered()
        self.seen()
        return answer

    def test_an_edit_scans_the_edited_file_alone_and_answers_like_a_whole_scan(self):
        self.write("app.py", "a = 1  # MARK-HIGH MARK-FILE\n")
        self.write("tool.js", "b  // MARK-CRITICAL\n")
        self.write("plain.py", "c = 3\n")
        self.answered()
        self.assertEqual(self.seen(), ["app.py", "plain.py", "tool.js"])
        self.write("plain.py", "c = 3  # MARK-HIGH\n")
        partial = self.answered()
        self.assertEqual(self.seen(), ["plain.py"])
        self.assertEqual((partial["files"], partial["critical"], partial["high"], partial["medium"]), (3, 1, 2, 1))
        self.assertEqual((self.answered(), self.seen()), (partial, []))
        self.assertEqual(partial, self.whole())

    def test_kept_answers_like_a_scan_once_every_file_is_kept_and_never_starts_medusa(self):
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        self.write("tool.js", "b\n")
        scanned = self.scan(env=self.env)
        self.seen()
        kept = self.scan("--kept", env=self.env)
        self.assertEqual((kept.returncode, kept.stdout, self.seen()), (3, scanned.stdout, []), kept.stderr)
        store = self.base / "council" / "review.sqlite3"
        lacking = {
            "one file changed": lambda: self.write("tool.js", "c\n"),
            "run out": lambda: self.stored("UPDATE records SET at = 0 WHERE section = 'scans'"),
            "a broken store": lambda: store.write_bytes(b"no database" * 500),
            "no store": store.unlink,
        }
        for name, lose in lacking.items():
            with self.subTest(name):
                lose()
                answer = self.scan("--kept", env=self.env)
                self.assertEqual((answer.returncode, answer.stdout, self.seen()), (5, "", []), answer.stderr)
                self.assertIn("without kept findings", answer.stderr)
                if name != "a broken store":
                    self.scan(env=self.env)
                    self.seen()

    def test_a_change_without_a_file_medusa_reads_says_so_and_one_it_cuts_short_does_not(self):
        self.write("tpl.conf.j2", "token\n")
        self.assertIs(self.answered()["nothing"], True)
        self.write("long.py", "x\n" * 50_001)
        self.assertEqual({*self.answered()}, {"security", "problem"})

    def test_a_file_is_read_again_once_another_scanner_reads_it(self):
        self.write("app.py", "a = 1\n")
        for name in ("fake", "installed later"):
            (self.package / "scanners" / "__init__.py").write_text(SCANNERS.replace("fake", name), encoding="utf-8")
            self.answered()
            self.assertEqual(self.seen(), ["app.py"])
        self.answered()
        self.assertEqual(self.seen(), [])

    def test_a_deleted_finding_does_not_come_back_from_memory(self):
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        self.answered()
        self.write("app.py", "a = 1\n")
        self.assertEqual(self.answered()["findings"], [])

    def test_a_settings_file_makes_every_file_count_as_changed(self):
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        self.write("tool.js", "b\n")
        self.answered()
        self.seen()
        for name in ("setup.cfg", "package.json"):
            with self.subTest(name=name):
                self.write(name, "x\n")
                partial = self.answered()
                self.assertLessEqual({"app.py", "tool.js"}, set(self.seen()))
                self.assertEqual(partial["high"], 1)

    def test_a_settings_file_no_linter_obeys_makes_no_other_file_count_as_changed(self):
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        self.answered()
        self.seen()
        for name in (".bandit", "sub/.eslintrc", "eslint.config.js", "eslint.config.ts"):
            with self.subTest(name=name):
                self.write(name, "x\n")
                partial = self.answered()
                self.assertNotIn("app.py", self.seen())
                self.assertEqual(partial["high"], 1)

    def test_settings_stay_beside_the_file_that_is_read(self):
        self.write("package.json", "{}\n")
        self.write("app.py", "a = 1\n")
        self.write("other.py", "b = 1\n")
        self.answered()
        self.write("app.py", "a = 2\n")
        self.seen()
        self.answered()
        self.assertEqual(self.seen(), ["app.py", "package.json"])

    def test_files_that_are_read_together_are_scanned_together(self):
        self.write("one.json", "{}\n")
        self.write("two.json", "{}\n")
        self.write("app.py", "a = 1\n")
        self.answered()
        self.seen()
        self.write("one.json", "[]\n")
        self.answered()
        self.assertEqual(self.seen(), ["one.json", "two.json"])
        self.write("app.py", "a = 2\n")
        self.answered()
        self.assertEqual(self.seen(), ["app.py"])

    def test_a_changed_cargo_file_scans_the_file_that_is_read_with_it_again(self):
        self.write("Cargo.toml", "[package]\n")
        self.write("one.json", "{}\n")
        self.answered()
        self.assertIn("one.json", self.seen())
        self.answered()
        self.assertEqual(self.seen(), [])
        self.write("Cargo.toml", "[package]\nname = \"x\"\n")
        self.answered()
        self.assertIn("one.json", self.seen())

    def test_one_lost_record_of_files_read_together_scans_all_of_them(self):
        self.write("one.json", "{}\n")
        self.write("two.json", "{}\n")
        self.write("app.py", "a = 1  # MARK-LOW\n")
        self.answered()
        self.seen()
        key = next(key for key, value, _ in self.scans() if value == "[]")
        self.stored(f"DELETE FROM records WHERE key = '{key}'")
        partial = self.answered()
        self.assertEqual(self.seen(), ["one.json", "two.json"])
        self.assertEqual((partial["files"], partial["low"]), (3, 1))

    def test_an_incomplete_partial_run_scores_nothing_and_keeps_nothing_of_it(self):
        self.write("app.py", "a = 1\n")
        self.write("other.py", "b = 1  # MARK-HIGH\n")
        self.answered()
        before = len(self.scans())
        self.write("app.py", "a = 2  # MARK-HIGH\n")
        failed = self.scan("--json", env={**self.env, "FAKE_MEDUSA_EXIT": "3"})
        self.assertIsNone(json.loads(failed.stdout)["security"])
        self.assertEqual(len(self.scans()), before)
        self.assertEqual(self.answered()["high"], 2)

    def test_a_copy_of_a_file_under_another_name_is_read_itself(self):
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        self.answered()
        self.seen()
        self.write("copy.py", "a = 1  # MARK-HIGH\n")
        partial = self.answered()
        self.assertEqual(self.seen(), ["copy.py"])
        self.assertEqual([row["path"] for row in partial["findings"]], ["app.py", "copy.py"])

    def test_a_file_a_second_branch_shares_answers_from_the_scan_of_the_first(self):
        read = {}
        for branch in ("first", "second"):
            self.git("switch", "-q", "-c", branch, "main")
            self.write("app.py", "a = 1  # MARK-HIGH\n")
            self.write(f"{branch}.py", "b = 1\n")
            self.git("add", "-A")
            self.git("commit", "-qm", branch)
            answer = json.loads(self.scan("--json", "--base", "main", env=self.env).stdout)
            read[branch] = self.seen()
            self.assertEqual((answer["files"], answer["high"]), (2, 1))
        self.assertEqual(read, {"first": ["app.py", "first.py"], "second": ["second.py"]})

    def test_an_accepted_finding_from_the_store_leaves_the_score_as_a_fresh_scan_does(self):
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        [found] = self.answered()["findings"]
        self.seen()
        accepted = self.accept("--rule", found["rule"], "--path", "app.py", "--sha1", found["sha1"], "--reason", "fixture")
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        kept = self.answered()
        self.assertEqual((self.seen(), kept["high"], kept["findings"], len(kept["accepted"])), ([], 0, [], 1))
        (self.base / "council" / "review.sqlite3").unlink()
        self.assertEqual(self.answered(), kept)
        self.assertEqual(self.seen(), ["app.py"])

    def test_a_store_that_errors_costs_a_scan_and_changes_no_word_of_the_answer(self):
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        scanned = self.scan("--json", env=self.env)
        self.seen()
        (self.base / "council" / "review.sqlite3").write_bytes(b"no database" * 500)
        again = self.scan("--json", env=self.env)
        self.assertEqual((again.stdout, again.returncode, self.seen()), (scanned.stdout, scanned.returncode, ["app.py"]), again.stderr)

    def test_a_scan_keeps_its_findings_in_the_review_store_and_in_no_folder(self):
        self.write("app.py", "a = 1  # MARK-HIGH\n")
        self.answered()
        self.assertEqual(len(self.scans()), 1)
        self.assertEqual([path.name for path in (self.base / "council").iterdir() if path.is_dir()], [])


if __name__ == "__main__":
    unittest.main()
