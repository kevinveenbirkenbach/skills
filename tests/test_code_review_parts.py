from __future__ import annotations

import json
import unittest

from review_support import ReviewCase, change, git, script, starts

SCAN = """import json, os, sys, time
with open(os.environ["REVIEW_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(["security", time.time(), sys.argv[1:]]) + "\\n")
left = {sys.argv[at + 1] for at, word in enumerate(sys.argv) if word == "--exclude"}
if any(path not in left for path in json.loads(os.environ.get("SCAN_FAILS", "[]"))):
    print(json.dumps({"security": None, "problem": "medusa run incomplete"}))
    sys.exit(4)
if "SCAN_READS" in os.environ and all(path in left for path in json.loads(os.environ["SCAN_READS"])):
    print(json.dumps({"security": None, "problem": "none of its files", "nothing": True}))
    sys.exit(4)
hits = [path for path in json.loads(os.environ.get("SCAN_HITS", "[]")) if path not in left]
print(json.dumps({"security": 90, "findings": [{"severity": "low", "rule": "MEDUSA-X", "path": path, "line": 1} for path in hits]}))
"""
ANSWER = {"started": 1.0, "code": 0, "stdout": '{"security": 100, "findings": []}', "stderr": ""}
CAPPED = {"started": 2.0, "capped": "lens stopped at its memory cap"}


class PartCase(ReviewCase):
    size = 0

    def setUp(self):
        super().setUp()
        self.limit = script("review_run").shelf.PART_FILES
        (self.root / "skills" / "kvb-check-security" / "scripts" / "security.py").write_text(SCAN, encoding="utf-8")
        self.many = [f"src/many/m{index:03d}.py" for index in range(self.size)]
        if self.many:
            change(self.repo, {path: f"VALUE = {path!r}\n" for path in self.many}, "many")
        self.changed = sorted([*self.many, "roles/web-app-x/tasks.yml", "src/app.py"])

    def scan(self) -> dict:
        (self.root / "lens.log").unlink(missing_ok=True)
        return json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target))

    def scanned(self) -> list[list[str]]:
        """Returns:
            Per security process the changed files it did not exclude.
        """
        runs = [argv for name, _, argv in starts(self.root) if name == "security"]
        left = [{argv[at + 1] for at, word in enumerate(argv) if word == "--exclude"} for argv in runs]
        return [[path for path in self.changed if path not in paths] for paths in left]

    def verdict(self) -> str:
        return self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout


class TestParts(PartCase):
    size = 120

    def test_the_parts_hold_every_changed_file_once_and_none_is_over_the_limit(self):
        self.scan()
        parts = self.scanned()
        self.assertEqual(sorted(path for part in parts for path in part), self.changed)
        self.assertEqual(len(parts), 3)
        self.assertLessEqual(max(map(len, parts)), self.limit)

    def test_every_other_lens_sees_the_whole_change_once(self):
        self.scan()
        [principles] = [argv for name, _, argv in starts(self.root) if name == "principles"]
        self.assertEqual(sorted(principles[at + 1] for at, word in enumerate(principles) if word == "--file"), self.changed)

    def test_the_findings_of_all_parts_are_the_result_of_the_whole_change(self):
        hits = [self.many[0], self.many[1], self.many[2]]
        self.env["SCAN_HITS"] = json.dumps(hits)
        self.assertEqual(self.scan()["security"]["findings"], len(hits))
        self.assertEqual(self.lens("security")["status"], "cached")
        shown = self.verdict()
        self.assertEqual([path for path in self.many if f"{path}:1" in shown], hits)

    def test_a_part_without_an_answer_is_named_keeps_the_other_findings_and_runs_again(self):
        self.env["SCAN_HITS"] = json.dumps(self.many)
        self.env["SCAN_FAILS"] = json.dumps([self.many[0]])
        done = self.call("run", "--repo", str(self.repo), "--target", self.target)
        report = json.loads(done.stdout)["security"]
        self.assertEqual(done.returncode, 1)
        lost = next(part for part in self.scanned() if self.many[0] in part)
        self.assertEqual((report["status"], report["findings"]), ("failed", len(set(self.many) - set(lost))))
        self.record("standards", [])
        self.record("legal", [])
        self.record("autonomy", [])
        self.assertRegex(self.verdict(), r"(?s)skipped: security: failed: part [123] of 3: medusa run incomplete.*unreviewed: security\n.*verdict: pending")
        self.env["SCAN_FAILS"] = "[]"
        self.assertEqual(self.scan()["security"]["findings"], len(self.many))
        self.assertNotIn("skipped: security", self.verdict())

    def test_parts_without_a_file_the_scanner_reads_are_named_and_hold_nothing_up(self):
        self.env["SCAN_READS"] = json.dumps([self.many[0]])
        report = self.scan()["security"]
        self.assertEqual(report["status"], "skipped")
        self.record("standards", [])
        self.record("legal", [])
        self.record("autonomy", [])
        self.assertRegex(self.verdict(), r"(?s)skipped: security: nothing to scan: part 1 of 3: .*verdict: clean")
        self.env["SCAN_FAILS"] = json.dumps([self.many[1]])
        self.assertEqual(self.call("run", "--repo", str(self.repo), "--target", self.target).returncode, 1)
        self.assertRegex(self.verdict(), r"(?s)skipped: security: failed: .*verdict: pending")

    def test_a_large_change_is_reviewed_and_stamped_clean(self):
        self.scan()
        self.record("standards", [])
        self.record("legal", [])
        self.record("autonomy", [])
        self.assertIn("verdict: clean", self.verdict())
        self.assertIn("stamped clean", self.ok("stamp", "--repo", str(self.repo), "--target", self.target))
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_a_dry_run_lists_the_command_of_every_part(self):
        jobs = json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target, "--dry-run"))["jobs"]
        self.assertEqual([len(jobs["security"]), {type(argv) for argv in jobs["security"]}], [3, {list}])
        self.assertIsInstance(jobs["principles"][0], str)


class TestOnePart(PartCase):
    def test_negative_control_a_small_change_is_scanned_once_and_excludes_nothing(self):
        self.scan()
        self.assertEqual(self.scanned(), [self.changed])


class TestDealing(unittest.TestCase):
    def setUp(self):
        self.run = script("review_run")

    def test_files_are_dealt_out_in_turn_so_every_part_mixes_their_kinds(self):
        limit = self.run.shelf.PART_FILES
        files = [f"docs/{index}.md" for index in range(limit)] + [f"src/{index}.rs" for index in range(limit)]
        parts = self.run.shelf.parts(files)
        self.assertEqual([len(part) for part in parts], [limit, limit])
        self.assertEqual([{path.split("/")[0] for path in part} for part in parts], [{"docs", "src"}, {"docs", "src"}])

    def test_the_limit_itself_is_one_part_and_no_file_is_one_empty_part(self):
        full = [str(index) for index in range(self.run.shelf.PART_FILES)]
        self.assertEqual(self.run.shelf.parts(full), [full])
        self.assertEqual(self.run.shelf.parts([]), [[]])


class TestVersion(unittest.TestCase):
    def test_the_files_no_scanner_reads_are_named_in_one_low_finding(self):
        read, report = script("parsers").security_findings, {"security": 100, "findings": [], "not_covered": ["a.j2", "b.html"]}
        found, problem = read(report)
        self.assertEqual(([(row["severity"], row["path"]) for row in found], problem), ([("low", "a.j2")], None))
        self.assertIn("b.html", found[0]["message"])
        self.assertEqual(read({**report, "not_covered": []}), ([], None))

    def test_a_scan_with_nothing_to_read_answered_and_one_that_broke_off_did_not(self):
        run = script("review_run")
        nothing = {"started": "t", "stdout": json.dumps({"nothing": True, "problem": "only pictures"}), "stderr": "", "code": 2}
        broken = {"started": "t", "stdout": "", "stderr": "killed", "code": 1}
        for results, version in (([nothing], "v"), ([nothing, nothing], "v"), ([nothing, broken], None), ([broken], None)):
            with self.subTest(results=len(results), version=version):
                record, _ = run.ran("security", results)
                self.assertEqual(run.version_of({"version": "v", "skipped": record["skipped"], "missing": []}), version)
        self.assertIsNone(run.version_of({"version": "v", "skipped": None, "missing": ["a.py"]}), "it has not answered yet")


class TestOutcome(unittest.TestCase):
    def setUp(self):
        lens = script("review_lenses").Lens("security", "diff", True, False)
        self.run, self.found = script("review_run"), {"lenses": [{"lens": lens, "key": "security-key"}]}

    def test_a_capped_part_leaves_the_lens_without_a_record_and_the_verdict_pending(self):
        rows, report = self.run.recorded(self.found, {}, {"security": [ANSWER, CAPPED, ANSWER]})
        self.assertEqual((rows, report["security"]["status"]), ([], "capped"))
        self.assertIn("verdict stays pending", report["security"]["reason"])

    def test_negative_control_a_lens_whose_parts_ended_is_recorded(self):
        rows, report = self.run.recorded(self.found, {}, {"security": [ANSWER, ANSWER]})
        self.assertEqual((rows, report["security"]["status"]), ([("security-key", {"findings": []}, None)], "ran"))

    def test_a_finding_two_parts_report_counts_once(self):
        twice = {**ANSWER, "stdout": json.dumps({"security": 90, "findings": [{"severity": "low", "rule": "MEDUSA-X", "path": "notes.txt", "line": 1}]})}
        rows, report = self.run.recorded(self.found, {}, {"security": [twice, twice]})
        self.assertEqual((len(rows[0][1]["findings"]), report["security"]["findings"]), (1, 1))


if __name__ == "__main__":
    unittest.main()
