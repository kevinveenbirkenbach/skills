from __future__ import annotations

import json
import os
import unittest.mock

from _diff_support import (
    APP_CLEAR,
    APP_SHOWN,
    MASK,
    MASK_TEXT,
    MASKED,
    NEVER,
    SECRET,
    WITHHELD,
    StagedDiffCase,
    git,
    logo_note,
    staged_diff,
)
from fixture_rules import RULES
from kvb_orchestrator import diffs

mock = unittest.mock
ARMOURED = "before\n-----BEGIN EXAMPLE-----\nplain words only\n-----END EXAMPLE-----\nafter\n"


class TestStagedDiff(StagedDiffCase):
    def test_the_staged_diff_lists_each_file_once_masks_only_the_secret_rule_hit_and_seals_the_clear_patch_apart(self):
        diff, sealed = staged_diff.review_diff(self.repo, self.rules)
        found = {entry["path"]: entry for entry in diff}
        self.assertEqual(sorted(found), ["added.txt", "app.py", "gone.txt", "logo.png"])
        self.assertEqual({path: (entry["status"], entry["mode"], entry["additions"], entry["deletions"], entry["note"]) for path, entry in found.items()}, {
            "added.txt": ("A", "100644", 1, 0, ""), "app.py": ("M", "100644", 3, 1, MASKED), "gone.txt": ("D", "100644", 0, 1, ""), "logo.png": ("B", "100644", 0, 0, logo_note(self.repo)),
        })
        self.assertEqual([found[path]["patch"] for path in ("added.txt", "app.py", "gone.txt", "logo.png")], ["@@ -0,0 +1 @@\n+fresh", APP_SHOWN, "@@ -1 +0,0 @@\n-bye", ""])
        self.assertNotIn("plain-example", json.dumps(diff))
        self.assertEqual(sealed, {"app.py": APP_CLEAR})
        self.assertEqual(diffs.valid_diff(diff, NEVER), [found[path] for path in sorted(found)])
        self.assertEqual(diffs.valid_sealed(sealed, diff), sealed)

    def test_only_the_span_a_secret_rule_matches_is_masked_across_lines_and_the_rest_of_the_file_shows(self):
        (self.repo / "app.py").write_text(f'lead = 1; {SECRET}; tail = 2\napi_key =\n    "plain-other-words"\nprint(2)\n', encoding="utf-8")
        git(self.repo, "add", "app.py")
        diff, sealed = staged_diff.review_diff(self.repo, self.rules)
        app = next(entry for entry in diff if entry["path"] == "app.py")
        self.assertEqual((app["note"], app["patch"].split("\n")), (MASKED, ["@@ -1,2 +1,4 @@", "-keep = 1", "-old = 2", f"+lead = 1; {MASK_TEXT}; tail = 2", f"+{MASK_TEXT}", f"+{MASK_TEXT}", "+print(2)"]))
        self.assertNotIn("plain-", json.dumps(diff))
        self.assertEqual(sealed["app.py"].split("\n")[3:6], [f"+lead = 1; {SECRET}; tail = 2", "+api_key =", '+    "plain-other-words"'])

    def test_the_rule_cache_is_keyed_by_the_rule_files_content_not_their_names_sizes_or_times(self):
        rules = self.root / "swap-rules"
        (rules / "secrets").mkdir(parents=True)
        rule = rules / "secrets" / "swap.yaml"
        rule.write_text("rules:\n- id: SWAP-1\n  cwe: CWE-798\n  patterns:\n  - alpha\n", encoding="utf-8")
        stat = rule.stat()
        first = staged_diff.secret_rules(rules)
        rule.write_text("rules:\n- id: SWAP-1\n  cwe: CWE-798\n  patterns:\n  - bravo\n", encoding="utf-8")
        os.utime(rule, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        second = staged_diff.secret_rules(rules)
        self.assertEqual([[pattern.pattern for pattern in found[0][1]] for found in (first, second)], [["alpha"], ["bravo"]])
        self.assertNotEqual(staged_diff.rules_digest(rules), "")

    def test_a_token_shaped_secret_reads_the_mask_and_any_other_masked_span_the_text_mask(self):
        token = self.root / "token-rules"
        (token / "secrets").mkdir(parents=True)
        (token / "secrets" / "token.yaml").write_text("rules:\n- id: TOKEN-1\n  cwe: CWE-798\n  patterns:\n  - ghp_[A-Za-z0-9 :/@.]{8,}\n  file_types:\n  - '*.yaml'\n", encoding="utf-8")
        (self.repo / "config.yaml").write_text("token: ghp_" + "x" * 12 + "\nspaced: ghp_abcd efgh 12\nurl: ghp_user:pw@evil.example/x\n", encoding="utf-8")
        git(self.repo, "add", "config.yaml")
        found = {entry["path"]: entry for entry in staged_diff.review_diff(self.repo, token)[0]}
        self.assertEqual(found["config.yaml"]["patch"].split("\n")[1:], [f"+token: {MASK}", f"+spaced: {MASK_TEXT}", f"+url: {MASK_TEXT}"])

    def test_an_armour_block_in_the_old_or_the_new_blob_is_masked_from_its_begin_through_its_end_line(self):
        (self.repo / "key.txt").write_text(ARMOURED, encoding="utf-8")
        (self.repo / "plain.txt").write_text("plain\n", encoding="utf-8")
        git(self.repo, "add", "key.txt", "plain.txt")
        git(self.repo, "commit", "-q", "-m", "armour")
        (self.repo / "key.txt").write_text("before\nafter\n", encoding="utf-8")
        (self.repo / "plain.txt").write_text("plain\n-----BEGIN lowercase is no armour-----\n", encoding="utf-8")
        (self.repo / "fresh.txt").write_text(ARMOURED, encoding="utf-8")
        git(self.repo, "add", "key.txt", "plain.txt", "fresh.txt")
        diff, sealed = staged_diff.review_diff(self.repo, self.rules)
        found = {entry["path"]: entry for entry in diff}
        self.assertEqual([(found[path]["patch"], found[path]["note"], found[path]["deletions"]) for path in ("key.txt", "fresh.txt")], [
            (f"@@ -1,5 +1,2 @@\n before\n-{MASK_TEXT}\n-{MASK_TEXT}\n-{MASK_TEXT}\n after", MASKED, 3), (f"@@ -0,0 +1,5 @@\n+before\n+{MASK_TEXT}\n+{MASK_TEXT}\n+{MASK_TEXT}\n+after", MASKED, 0),
        ])
        self.assertEqual((found["plain.txt"]["note"], found["plain.txt"]["additions"]), ("", 1))
        self.assertNotIn("plain words only", json.dumps(diff))
        self.assertEqual(sorted(sealed), ["fresh.txt", "key.txt"])
        self.assertIn("-plain words only", sealed["key.txt"].split("\n"))

    def test_without_secret_rules_or_with_a_broken_rule_file_every_text_file_is_withheld_and_sealed(self):
        broken = self.root / "broken-rules"
        broken.mkdir()
        (broken / "bad.yaml").write_text("cwe: CWE-798\nrules: [unclosed\n", encoding="utf-8")
        for rules in (None, self.root / "missing", broken):
            with self.subTest(rules=str(rules)):
                found, sealed = staged_diff.review_diff(self.repo, rules)
                self.assertEqual([(entry["patch"], entry["note"]) for entry in found], [("", WITHHELD)] * 3 + [("", logo_note(self.repo))])
                self.assertEqual(sealed, {"added.txt": "@@ -0,0 +1 @@\n+fresh", "app.py": APP_CLEAR, "gone.txt": "@@ -1 +0,0 @@\n-bye"})
        self.assertIsNone(staged_diff.secret_rules(broken))

    def test_the_sealed_patches_stop_at_their_own_limit(self):
        with mock.patch.object(staged_diff, "SEALED_LIMIT", 30):
            self.assertEqual(staged_diff.review_diff(self.repo, None)[1], {"added.txt": "@@ -0,0 +1 @@\n+fresh"})

    def test_without_a_secret_pattern_no_patch_ships(self):
        empty = self.root / "empty-rules"
        empty.mkdir()
        (empty / "none.yaml").write_text("rules: []\n", encoding="utf-8")
        self.assertEqual({(entry["patch"], entry["note"]) for entry in staged_diff.review_diff(self.repo,empty)[0]}, {("", WITHHELD), ("", logo_note(self.repo))})

    def test_the_rules_are_cached_until_a_rule_file_changes(self):
        first = staged_diff.secret_rules(self.rules)
        with mock.patch.object(staged_diff, "parsed_rules", side_effect=AssertionError("parsed again")):
            self.assertEqual([[globs, [p.pattern for p in found]] for globs, found in staged_diff.secret_rules(self.rules)], [[globs, [p.pattern for p in found]] for globs, found in first])
        self.assertEqual([globs for globs, _ in first], [("*.py",)])

    def test_a_changed_rule_file_or_a_broken_cache_parses_the_rules_again(self):
        staged_diff.secret_rules(self.rules)
        rule_file = self.rules / "secrets" / "test.yaml"
        rule_file.write_text(RULES.replace("'*.py'", "'*.txt'"), encoding="utf-8")
        self.assertEqual([globs for globs, _ in staged_diff.secret_rules(self.rules)], [("*.txt",)])
        for broken in ('{"signature": "x", "rules": 1}', "[]", "{", json.dumps({"signature": json.loads(staged_diff.CACHE.read_text(encoding="utf-8"))["signature"], "rules": 1})):
            with self.subTest(cache=broken):
                staged_diff.CACHE.write_text(broken, encoding="utf-8")
                self.assertEqual([globs for globs, _ in staged_diff.secret_rules(self.rules)], [("*.txt",)])

    def test_a_rule_file_touched_without_a_content_change_keeps_the_cached_rules(self):
        staged_diff.secret_rules(self.rules)
        os.utime(self.rules / "secrets" / "test.yaml", ns=(0, 0))
        with mock.patch.object(staged_diff, "parsed_rules", side_effect=AssertionError("parsed again")):
            self.assertEqual([globs for globs, _ in staged_diff.secret_rules(self.rules)], [("*.py",)])

    @unittest.skipIf(os.geteuid() == 0, "root reads a file without read permission")
    def test_an_unreadable_rule_file_gives_no_rules_instead_of_raising(self):
        rule_file = self.rules / "secrets" / "test.yaml"
        rule_file.chmod(0)
        self.addCleanup(rule_file.chmod, 0o644)
        self.assertIsNone(staged_diff.secret_rules(self.rules))


if __name__ == "__main__":
    unittest.main()
