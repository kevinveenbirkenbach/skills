"""Exercise security.py of kvb-check-security against a fake medusa: weights, locations, exit codes, accepted and waived findings."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from _security_support import (
    BASE,
    CONFIG,
    GIT_DIR,
    HAND,
    PARALLEL,
    SECURITY,
    SecurityCase,
    security_module,
)

__all__ = ["BASE", "CONFIG", "PARALLEL"]
PLACEHOLDER = "placeholder-value-never-shown"
MEDUSA_RULES = json.dumps([
    ["MEDUSA-MM-SCAN-058", "CRITICAL", "PLA|parameter.*learning.*attack.*adversar.*image"],
    [
        "MEDUSA-WM-SCAN-354", "MEDIUM",
        "(?i)(?:ELS|equidistant.letter|equidistant_letter).{0,40}(?:watermark|code|remov|bypass|forge)",
    ],
])


class TestWaived(unittest.TestCase):
    def test_a_listed_rule_is_waived_only_where_its_word_sits_inside_a_longer_word(self):
        waived = security_module().waived
        cases = (
            ("MEDUSA-MM-SCAN-058", 'text = raw.decode(errors="replace")', True),
            ("MEDUSA-MM-SCAN-058", "replay(plan, place)", True),
            ("MEDUSA-MM-SCAN-058", 'attack = "PLA"', False),
            ("MEDUSA-MM-SCAN-058", "PLA.replace(x)", False),
            ("MEDUSA-MM-SCAN-058", "parameter learning attack adversarial image", False),
            ("MEDUSA-WM-SCAN-354", "x if y else code()", True),
            ("MEDUSA-WM-SCAN-354", "strip the ELS watermark", False),
            ("MEDUSA-WM-SCAN-354", "equidistant letter watermark", False),
            ("FAKE-CRITICAL", 'errors="replace"', False),
            ("MEDUSA-MM-SCAN-058", None, False),
        )
        for rule, text, expected in cases:
            with self.subTest(rule=rule, text=text):
                self.assertIs(waived(rule, text), expected)


class TestSecurity(SecurityCase):
    def test_changed_and_untracked_files_are_weighted(self):
        self.write("app.py", f"print(1)\ntoken = '{PLACEHOLDER}'  # MARK-HIGH\n")
        self.write("new.py", "a = 1  # MARK-LOW\nb = 2\nc = 3  # MARK-MEDIUM\nd = 4  # MARK-INFO\n")
        (self.repo / "gone.py").unlink()
        (self.repo / "link.py").symlink_to(self.repo / "old.py")
        result = self.scan(env=self.env)
        self.assertEqual(
            result.stdout,
            "🛡️ security 63 % critical 0 (medusa: 4 findings in 2 files: high app.py:2, medium new.py:3, low new.py:1, "
            "info new.py:4)\n",
        )
        self.assertEqual(result.returncode, 3, result.stderr)
        argv = json.loads((self.bin / "argv.json").read_text(encoding="utf-8"))
        self.assertEqual(
            [argv[0], *argv[2:4], argv[4], *argv[6:]],
            ["scan", "--format", "json", "-o", "--no-cache", "--workers", str(security_module().host_workers())],
        )
        result = self.scan("--json", env=self.env)
        self.assertNotIn(PLACEHOLDER, result.stdout + result.stderr)
        found = json.loads(result.stdout)
        self.assertEqual(
            {k: found[k] for k in ("security", "files", "critical", "high", "medium", "low", "info")},
            {"security": 63, "files": 2, "critical": 0, "high": 1, "medium": 1, "low": 1, "info": 1},
        )
        self.assertEqual(
            found["findings"][0],
            {
                "severity": "high", "rule": "FAKE-HIGH", "path": "app.py", "line": 2,
                "sha1": hashlib.sha1(f"token = '{PLACEHOLDER}'  # MARK-HIGH".encode()).hexdigest(),
                "context": hashlib.sha1(f"print(1)\ntoken = '{PLACEHOLDER}'  # MARK-HIGH".encode()).hexdigest(),
            },
        )
        self.assertEqual(found["accepted"], [])
        home = Path((self.bin / "home.txt").read_text(encoding="utf-8"))
        self.assertNotEqual(home, self.base)
        self.assertTrue(home.name == "home" and home.parent.name.startswith("kvb-security-"), home)

    def test_accepted_false_positive_leaves_the_score_until_its_line_changes(self):
        line = "x = compute()  # MARK-CRITICAL"
        self.write("app.py", f"print(1)\n{line}\n")
        sha1 = hashlib.sha1(line.encode()).hexdigest()
        result = self.accept("--rule", "FAKE-CRITICAL", "--path", "app.py", "--sha1", sha1, "--reason", "fixture marker")
        self.assertEqual(result.returncode, 0, result.stderr)
        listing = self.base / "council" / "security-accepted.jsonl"
        row = json.loads(listing.read_text(encoding="utf-8"))
        self.assertEqual(
            {k: row[k] for k in ("rule", "path", "sha1", "reason", "repo")},
            {"rule": "FAKE-CRITICAL", "path": "app.py", "sha1": sha1, "reason": "fixture marker",
             "repo": str(self.repo.resolve())},
        )
        result = self.scan(env=self.env)
        self.assertEqual(
            (result.stdout, result.returncode),
            ("🛡️ security 100 % critical 0 (medusa: 0 findings, 1 accepted in 1 file)\n", 0),
        )
        accepted = json.loads(self.scan("--json", env=self.env).stdout)["accepted"]
        self.assertEqual([(a["rule"], a["path"], a["line"]) for a in accepted], [("FAKE-CRITICAL", "app.py", 2)])
        self.write("app.py", "print(1)\nx = compute(2)  # MARK-CRITICAL\n")
        result = self.scan(env=self.env)
        self.assertEqual(
            (result.stdout, result.returncode),
            ("🛡️ security 50 % critical 1 (medusa: 1 finding in 1 file: critical app.py:2)\n", 1),
        )

    def test_one_acceptance_never_hides_an_identical_line_elsewhere(self):
        twin = "x = fetch(url)  # MARK-HIGH"
        self.write("app.py", f"print(1)\n{twin}\ny = 2\n{twin}\n")
        sha1 = hashlib.sha1(twin.encode()).hexdigest()
        both = ("🛡️ security 50 % critical 0 (medusa: 2 findings in 1 file: high app.py:2, high app.py:4)\n", 3)
        listing = self.base / "council" / "security-accepted.jsonl"
        listing.parent.mkdir(parents=True)
        listing.write_text(json.dumps({"rule": "FAKE-HIGH", "path": "app.py", "sha1": sha1, "repo": str(self.repo)}) + "\n", encoding="utf-8")
        result = self.scan(env=self.env)
        self.assertEqual((result.stdout, result.returncode), both)
        listing.unlink()
        refused = self.accept("--rule", "FAKE-HIGH", "--path", "app.py", "--sha1", sha1, "--reason", "fixture")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("the line occurs 2 times in app.py; name the reviewed one with --line", refused.stderr)
        self.assertFalse(listing.exists())
        wrong = self.accept("--rule", "FAKE-HIGH", "--path", "app.py", "--sha1", sha1, "--line", "3", "--reason", "fixture")
        self.assertEqual(wrong.returncode, 2)
        self.assertIn("--sha1 is not the sha1 of line 3 of app.py", wrong.stderr)
        named = self.accept("--rule", "FAKE-HIGH", "--path", "app.py", "--sha1", sha1, "--line", "4", "--reason", "fixture")
        self.assertEqual(named.returncode, 0, named.stderr)
        result = self.scan(env=self.env)
        self.assertEqual(
            (result.stdout, result.returncode),
            ("🛡️ security 75 % critical 0 (medusa: 1 finding, 1 accepted in 1 file: high app.py:2)\n", 3),
        )
        self.write("app.py", f"print(1)\n{twin}\ny = 3\n{twin}\n")
        result = self.scan(env=self.env)
        self.assertEqual((result.stdout, result.returncode), both)

    def test_kept_rows_count_and_broken_rows_stop(self):
        line = "y = other()  # MARK-HIGH"
        self.write("app.py", f"{line}\n")
        kept = self.base / ".local" / "state" / "agents-council" / "security-accepted.jsonl"
        kept.parent.mkdir(parents=True)
        sha1 = hashlib.sha1(line.encode()).hexdigest()
        kept.write_text(json.dumps({"rule": "FAKE-HIGH", "path": "app.py", "sha1": sha1, "repo": str(self.repo)}) + "\n", encoding="utf-8")
        result = self.scan(env=self.env)
        self.assertEqual(result.stdout, "🛡️ security 100 % critical 0 (medusa: 0 findings, 1 accepted in 1 file)\n")
        kept.write_text('{"rule": "FAKE-HIGH"}\n', encoding="utf-8")
        result = self.scan(env=self.env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("security-accepted.jsonl:1: want a JSON row with rule, path and sha1", result.stderr)
        result = self.accept("--rule", "R", "--path", "app.py", "--sha1", "XYZ", "--reason", "r")
        self.assertEqual(result.returncode, 2)
        self.assertIn("--sha1 must be 40 lowercase hex digits", result.stderr)

    def test_a_file_level_finding_is_accepted_by_the_sha1_of_its_file_until_the_file_changes(self):
        text = "FROM debian  # MARK-FILE\n"
        self.write("Dockerfile", text)
        sha1 = hashlib.sha1(text.encode()).hexdigest()
        self.assertEqual(json.loads(self.scan("--json", env=self.env).stdout)["findings"][0]["sha1"], sha1)
        result = self.accept("--rule", "FAKE-FILE", "--path", "Dockerfile", "--sha1", sha1, "--reason", "fixture")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.scan(env=self.env)
        self.assertEqual(result.stdout, "🛡️ security 100 % critical 0 (medusa: 0 findings, 1 accepted in 1 file)\n")
        self.write("Dockerfile", text + "USER app\n")
        self.assertEqual(self.scan(env=self.env).returncode, 3)

    def test_one_accept_takes_every_rule_of_a_line(self):
        line = "z = both()  # MARK-HIGH MARK-LOW"
        self.write("app.py", f"{line}\n")
        sha1 = hashlib.sha1(line.encode()).hexdigest()
        result = self.accept(
            "--rule", "FAKE-HIGH", "--rule", "FAKE-LOW", "--path", "app.py", "--sha1", sha1, "--reason", "fixture"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("accepted FAKE-HIGH, FAKE-LOW app.py", result.stdout)
        result = self.scan(env=self.env)
        self.assertEqual(result.stdout, "🛡️ security 100 % critical 0 (medusa: 0 findings, 2 accepted in 1 file)\n")

    def roles(self) -> None:
        self.write("roles/one/old.py", "x = 1  # MARK-CRITICAL\n")
        self.write("roles/one/gone.py", "y = 2  # MARK-HIGH\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "roles")

    def mv(self, old: str, new: str) -> None:
        (self.repo / new).parent.mkdir(parents=True, exist_ok=True)
        self.git("mv", old, new)

    def accepted_gone(self) -> None:
        self.roles()
        sha1 = hashlib.sha1(b"y = 2  # MARK-HIGH").hexdigest()
        row = self.accept("--rule", "FAKE-HIGH", "--path", "roles/one/gone.py", "--sha1", sha1, "--reason", "fixture")
        self.assertEqual(row.returncode, 0, row.stderr)

    def outcome(self) -> tuple[list[str], list[str], list[str]]:
        found = json.loads(self.scan("--json", env=self.env).stdout)
        return sorted(f["path"] for f in found["findings"]), sorted(a["path"] for a in found["accepted"]), found["carried_accepts"]

    def test_every_rename_is_scanned_at_its_new_path_even_an_exact_one(self):
        self.roles()
        self.mv("roles/one/old.py", "roles/two/old.py")
        self.mv("roles/one/gone.py", ".github/workflows/gone.py")
        found = json.loads(self.scan("--json", env=self.env).stdout)
        self.assertEqual(
            (found["files"], sorted((f["path"], f["severity"]) for f in found["findings"])),
            (2, [(".github/workflows/gone.py", "high"), ("roles/two/old.py", "critical")]),
        )

    def test_an_accept_carries_over_an_exact_rename_and_is_listed(self):
        self.accepted_gone()
        self.mv("roles/one/gone.py", "roles/two/gone.py")
        result = self.scan(env=self.env)
        line = "🛡️ security 100 % critical 0 (medusa: 0 findings, 1 accepted in 1 file; accepts carried: roles/one/gone.py -> roles/two/gone.py)\n"
        self.assertEqual((result.stdout, result.returncode), (line, 0))
        self.assertEqual(self.outcome(), ([], ["roles/two/gone.py"], ["roles/one/gone.py -> roles/two/gone.py"]))

    def test_an_accept_never_carries_over_an_edited_move(self):
        self.accepted_gone()
        self.mv("roles/one/gone.py", "roles/two/gone.py")
        self.write("roles/two/gone.py", "y = 2  # MARK-HIGH\nz = 3\n")
        self.assertEqual(self.outcome(), (["roles/two/gone.py"], [], []))

    def test_an_accept_never_carries_to_another_file_name(self):
        self.accepted_gone()
        self.mv("roles/one/gone.py", "roles/one/conftest.py")
        self.assertEqual(self.outcome(), (["roles/one/conftest.py"], [], []))

    def test_an_accept_never_carries_to_another_top_folder(self):
        self.accepted_gone()
        self.mv("roles/one/gone.py", ".github/gone.py")
        self.assertEqual(self.outcome(), ([".github/gone.py"], [], []))

    def test_an_accept_never_carries_over_a_rename_that_turns_executable(self):
        self.accepted_gone()
        self.mv("roles/one/gone.py", "roles/two/gone.py")
        (self.repo / "roles/two/gone.py").chmod(0o755)
        self.git("add", "roles/two/gone.py")
        self.assertEqual(self.outcome(), (["roles/two/gone.py"], [], []))

    def test_an_accept_never_carries_over_a_rename_an_ident_filter_hides(self):
        self.write("roles/one/id.py", 'v = "$Id$"\ny = 2  # MARK-HIGH\n')
        self.git("add", "-A")
        self.git("commit", "-qm", "ident")
        sha1 = hashlib.sha1(b"y = 2  # MARK-HIGH").hexdigest()
        row = self.accept("--rule", "FAKE-HIGH", "--path", "roles/one/id.py", "--sha1", sha1, "--reason", "fixture")
        self.assertEqual(row.returncode, 0, row.stderr)
        self.mv("roles/one/id.py", "roles/two/id.py")
        self.write(".gitattributes", "roles/two/id.py ident\n")
        self.write("roles/two/id.py", 'v = "$Id: "; run(); "$"\ny = 2  # MARK-HIGH\n')
        self.assertEqual(self.outcome(), (["roles/two/id.py"], [], []))

    def test_an_accept_never_carries_to_a_twin_the_diff_does_not_pair_as_the_rename(self):
        self.accepted_gone()
        text = "y = 2  # MARK-HIGH\n"
        (self.repo / "roles/one/gone.py").unlink()
        self.write("roles/a/gone.py", text)
        self.write("roles/b/gone.py", text)
        self.git("add", "-A")
        findings, accepted, carried = self.outcome()
        self.assertEqual(len(carried), 1)
        source, target = carried[0].split(" -> ")
        twin = ({"roles/a/gone.py", "roles/b/gone.py"} - {target}).pop()
        self.assertEqual((source, findings, accepted), ("roles/one/gone.py", [twin], [target]))

    def test_a_waived_rule_word_inside_a_longer_word_scores_100_without_an_accept_row(self):
        env = {**self.env, "FAKE_MEDUSA_RULES": MEDUSA_RULES}
        self.write("app.py", 'text = raw.decode(errors="replace")\nvalue = x if y else code()\n')
        result = self.scan(env=env)
        self.assertEqual(
            (result.stdout, result.returncode), ("🛡️ security 100 % critical 0 (medusa: 0 findings in 1 file)\n", 0)
        )
        self.assertFalse((self.base / "council" / "security-accepted.jsonl").exists())

    def test_a_waived_rule_still_counts_its_whole_word_and_its_other_patterns(self):
        env = {**self.env, "FAKE_MEDUSA_RULES": MEDUSA_RULES}
        self.write("app.py", 'attack = "PLA"\nstrip = "ELS watermark"\nx = "parameter learning attack adversarial image"\n')
        result = self.scan("--json", env=env)
        found = json.loads(result.stdout)
        self.assertEqual(
            [(f["rule"], f["line"]) for f in found["findings"]],
            [("MEDUSA-MM-SCAN-058", 1), ("MEDUSA-MM-SCAN-058", 3), ("MEDUSA-WM-SCAN-354", 2)],
        )
        self.assertEqual((found["security"], found["critical"], result.returncode), (0, 2, 1))

    def test_accept_rows_still_remove_findings_of_a_waived_rule(self):
        env = {**self.env, "FAKE_MEDUSA_RULES": MEDUSA_RULES}
        lines = ('attack = "PLA"', 'strip = "ELS watermark"', 'text = raw.decode(errors="replace")')
        self.write("app.py", "".join(f"{line}\n" for line in lines))
        for rule, number in (("MEDUSA-MM-SCAN-058", 1), ("MEDUSA-WM-SCAN-354", 2), ("MEDUSA-MM-SCAN-058", 3)):
            sha1 = hashlib.sha1(lines[number - 1].encode()).hexdigest()
            row = self.accept("--rule", rule, "--path", "app.py", "--sha1", sha1, "--line", str(number), "--reason", "fixture")
            self.assertEqual(row.returncode, 0, row.stderr)
        result = self.scan(env=env)
        self.assertEqual(
            (result.stdout, result.returncode),
            ("🛡️ security 100 % critical 0 (medusa: 0 findings, 2 accepted in 1 file)\n", 0),
        )

    def test_critical_exits_1_and_floors_at_0(self):
        self.write("app.py", "a  # MARK-CRITICAL\nb  # MARK-CRITICAL\nc  # MARK-CRITICAL\n")
        result = self.scan(env=self.env)
        self.assertTrue(result.stdout.startswith("🛡️ security 0 % critical 3 (medusa: 3 findings in 1 file: critical app.py:1, "))
        self.assertEqual(result.returncode, 1)

    def test_more_than_five_locations_are_cut(self):
        self.write("app.py", "".join(f"v{n}  # MARK-LOW\n" for n in range(7)))
        result = self.scan(env=self.env)
        self.assertEqual(
            result.stdout,
            "🛡️ security 86 % critical 0 (medusa: 7 findings in 1 file: low app.py:1, low app.py:2, low app.py:3, "
            "low app.py:4, low app.py:5, +2 more)\n",
        )
        self.assertEqual(result.returncode, 3)

    def test_clean_and_empty_changes_are_100(self):
        result = self.scan(env=self.env)
        self.assertEqual((result.stdout, result.returncode), ("🛡️ security 100 % critical 0 (medusa: 0 findings in 0 files)\n", 0))
        self.assertFalse((self.bin / "argv.json").exists())
        self.write("app.py", "print(2)\n")
        result = self.scan(env=self.env)
        self.assertEqual((result.stdout, result.returncode), ("🛡️ security 100 % critical 0 (medusa: 0 findings in 1 file)\n", 0))

    def test_missing_medusa_asks_for_a_review_by_hand(self):
        if shutil.which("medusa", path=GIT_DIR):
            self.skipTest("a real medusa sits next to git")
        self.write("app.py", "print(2)\n")
        result = self.scan(env={**self.env, "PATH": GIT_DIR})
        self.assertEqual((result.stdout, result.returncode), (f"🛡️ security – (medusa missing: {HAND})\n", 4))
        result = self.scan("--json", env={**self.env, "PATH": GIT_DIR})
        self.assertEqual(json.loads(result.stdout), {"security": None, "problem": "medusa missing"})

    def test_unreadable_report_asks_for_a_review_by_hand(self):
        self.write("app.py", "print(2)\n")
        result = self.scan(env={**self.env, "FAKE_MEDUSA_SHAPE": "other"})
        self.assertEqual(result.returncode, 4)
        self.assertRegex(result.stdout, r"^🛡️ security – \(medusa report unreadable: .*holds no findings list")

    def test_a_finding_that_names_no_file_asks_for_a_review_by_hand(self):
        self.write("app.py", "MARK-LOW\n")
        result = self.scan(env={**self.env, "FAKE_MEDUSA_SHAPE": "nofile"})
        self.assertRegex(result.stdout, r"^🛡️ security – \(medusa report unreadable: .*a finding without its file")
        self.assertEqual(result.returncode, 4)

    def test_the_empty_tree_as_base_scans_every_tracked_file_of_a_first_release(self):
        git = {"cwd": self.repo, "capture_output": True, "text": True}
        empty = subprocess.run(["git", "hash-object", "-t", "tree", "/dev/null"], check=True, **git).stdout.strip()
        tracked = subprocess.run(["git", "ls-files"], check=True, **git).stdout.split()
        result = subprocess.run(
            [sys.executable, str(SECURITY), "--repo", str(self.repo), "--base", empty],
            env=self.env, capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(result.returncode, 2, result.stderr)
        self.assertRegex(result.stdout, rf" in {len(tracked)} files?[:)]")

    def test_usage_errors_exit_2(self):
        result = subprocess.run(
            [sys.executable, str(SECURITY), "--repo", str(self.repo), "--base", "nope"],
            env=self.env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 2)
        result = subprocess.run(
            [sys.executable, str(SECURITY), "--repo", str(self.base / "absent"), "--base", "HEAD"],
            env=self.env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
