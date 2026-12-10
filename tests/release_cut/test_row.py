from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from release_cut.fixture import (
    CUT,
    FOREIGN,
    NASTY,
    ROWS,
    SLOT,
    TAG,
    UPSTREAM,
    ZERO_SEVERITIES,
    Fixture,
    digest,
    load,
)


class TestRow(Fixture):
    def test_a_green_attestation_gives_one_release_row(self):
        command = self.row_command()
        self.assertTrue(command.startswith(f"printf '%s  %s\\n' {digest(self.cut)} {self.cut} | "))
        self.assertIn(f" -I {self.cut} verify --repo {self.repo} --tree {self.tree()} && ", command)
        self.assertTrue(command.endswith(f"&& {self.pkgmgr} release minor -m $'Fixed:\\n\\n- App: prints two'"))
        self.assertNotIn("cat ", command)
        self.assertTrue(command.isprintable())

    def test_the_row_names_the_slug_dir_tree_and_message_digest(self):
        self.respond(self.attestation(), 0)
        words = shlex.split(self.row()[1]["row"])
        self.assertEqual(words[2:4], ["add", f"release-repo-{self.tree()[:12]}"])
        self.assertEqual(words[words.index("--dir") + 1], str(self.repo))
        reason = words[words.index("--reason") + 1]
        self.assertIn(self.tree(), reason)
        self.assertIn(hashlib.sha256(b"Fixed:\n\n- App: prints two").hexdigest(), reason)

    def test_the_row_guard_passes_on_the_attested_tree_only(self):
        guard = " && ".join(self.row_command().split(" && ")[:2])
        self.assertEqual(self.bash(guard), 0)
        (self.repo / "app.py").write_text("print(3)\n", encoding="utf-8")
        self.assertEqual(self.bash(guard), 1)
        self.git("commit", "-q", "-am", "after the audit")
        self.assertEqual(self.bash(guard), 1)

    def test_the_row_guard_refuses_a_changed_installed_cut(self):
        guard = " && ".join(self.row_command().split(" && ")[:2])
        with self.cut.open("a", encoding="utf-8") as handle:
            handle.write("\n")
        self.assertEqual(self.bash(guard), 1)

    def test_a_cut_outside_the_installed_skill_gives_no_row(self):
        alien = self.tmp / "worktree" / "kvb-release-cut"
        (alien / "scripts").mkdir(parents=True)
        (alien / "scripts" / "cut.py").write_text(self.cut.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        shutil.copy(self.pin_file, alien / "pin.json")
        self.respond(self.attestation(), 0)
        code, document = self.cut_at(alien / "scripts" / "cut.py", "row", "--bump", "minor", "--message", str(self.message), "--pkgmgr", str(self.pkgmgr))
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn("install the skills", document["reason"])

    def test_a_pkgmgr_without_the_fix_stops_before_the_row_and_names_the_version(self):
        self.respond(self.attestation(), 0)
        self.pkgmgr_reports("2.5.0")
        code, document = self.row()
        self.assertEqual((code, document["state"]), (1, "refused"))
        self.assertIn(self.minimum, document["reason"])
        self.assertIn(str(self.pkgmgr), document["reason"])
        self.assertNotIn("row", document)

    def test_a_pkgmgr_printing_a_plain_version_gives_the_row(self):
        self.respond(self.attestation(), 0)
        self.pkgmgr.write_text(f"#!{sys.executable}\nprint({self.minimum!r})\n", encoding="utf-8")
        code, document = self.row()
        self.assertEqual((code, document["state"]), (0, "green"), document)
        self.assertIn("row", document)

    def test_no_row_without_a_green_attestation(self):
        self.respond(self.attestation(coverage={"covered": 2, "deferred": 1}), 0)
        code, document = self.row()
        self.assertEqual((code, document["state"]), (1, "partial"))
        self.assertNotIn("row", document)


class TestMessage(unittest.TestCase):
    def setUp(self):
        self.cut = load(CUT)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.mark = self.tmp / "executed"
        self.text = NASTY.format(mark=self.mark)

    def shell(self, flags: list[str], word: str) -> bytes:
        env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp)}
        return subprocess.run(["bash", "--norc", "--noprofile", *flags, f"printf %s {word}"], env=env, capture_output=True, check=True).stdout

    def test_the_message_round_trips_byte_exact_and_never_runs(self):
        for flags in (["-c"], ["-ic"]):
            with self.subTest(flags=flags):
                self.assertEqual(self.shell(flags, self.cut.ansi_c(self.text)), self.text.encode("utf-8"))
                self.assertFalse(self.mark.exists())

    def test_the_probe_sees_execution_under_double_quotes(self):
        self.shell(["-c"], json.dumps(self.text))
        self.assertTrue(self.mark.exists())

    def test_no_word_in_angle_brackets_reaches_operator_py(self):
        self.assertTrue(SLOT.search(self.text))
        self.assertIsNone(SLOT.search(self.cut.ansi_c(self.text)))

    def test_a_control_character_is_refused(self):
        with self.assertRaises(self.cut.Refused):
            self.cut.ansi_c("Fixed:\x07")


class TestJudge(unittest.TestCase):
    def setUp(self):
        self.cut = load(CUT)
        self.request = {"tree": "t" * 40, "range": f"{'a' * 40}..HEAD", "profile": "quick", "budget": 20, "upstream": UPSTREAM}
        self.base = {
            **self.request,
            "invocations": 2,
            "verdicts": {"confirmed": 0, "needs_validation": 0, "rejected": 0},
            "severities": dict(ZERO_SEVERITIES),
            "coverage": {"covered": 1},
            "accepted": [],
            "tokens": 10,
            "minutes": 1,
            "verdict": "pass",
        }

    def state(self, **changes) -> str:
        try:
            return self.cut.judged({**self.base, **changes}, self.request)["state"]
        except self.cut.Refused:
            return "refused"

    def test_a_matching_pass_is_green(self):
        self.assertEqual(self.state(), "green")

    def test_a_forged_or_retagged_range_is_refused(self):
        for value in ("b" * 40 + "..HEAD", f"{TAG}..HEAD"):
            with self.subTest(range=value):
                self.assertEqual(self.state(range=value), "refused")

    def test_a_budget_of_another_type_is_refused(self):
        for value in (True, "20", 20.0):
            with self.subTest(budget=value):
                self.assertEqual(self.state(budget=value), "refused")

    def test_a_plan_without_verdict_is_no_pass(self):
        document = {key: self.base[key] for key in ("tree", "range", "profile", "budget", "upstream")}
        plan = {**document, "out": "/x", "files": [], "seeds": [], "skill": "SKILL.md"}
        self.assertEqual(self.cut.judged(plan, self.request)["state"], "plan")

    def test_deferred_units_are_partial(self):
        self.assertEqual(self.state(coverage={"covered": 1, "deferred": 2}), "partial")

    def test_an_upstream_mismatch_is_refused(self):
        for value in (FOREIGN, None):
            with self.subTest(upstream=value):
                self.assertEqual(self.state(upstream=value), "refused")

    def test_needs_validation_under_a_pass_blocks(self):
        self.assertEqual(self.state(verdicts={"confirmed": 0, "needs_validation": 1, "rejected": 0}), "blocked")

    def test_a_count_that_is_no_whole_number_is_refused(self):
        for value in ("", None, False, 0.0, "2", -1):
            with self.subTest(value=value):
                self.assertEqual(self.state(verdicts={"confirmed": 0, "needs_validation": value, "rejected": 0}), "refused")
                self.assertEqual(self.state(severities=dict(ZERO_SEVERITIES) | {"critical": value}), "refused")
                self.assertEqual(self.state(coverage={"covered": 1, "deferred": value}), "refused")

    def test_coverage_states_are_whitelisted(self):
        cases = {"blocked": "blocked", "planned": "refused", "in_progress": "refused", "Deferred": "refused", "not_applicable": "green"}
        for status, expected in cases.items():
            with self.subTest(status=status):
                self.assertEqual(self.state(coverage={"covered": 1, status: 2}), expected)
        self.assertEqual(self.state(coverage={}), "refused")

    def test_a_verdict_spelled_otherwise_is_refused(self):
        for value in ("PASS", "pass ", None):
            with self.subTest(verdict=value):
                self.assertEqual(self.state(verdict=value), "refused")

    def test_unknown_or_missing_keys_are_refused(self):
        self.assertEqual(self.state(**{"verdict ": "blocked"}), "refused")
        document = {key: value for key, value in self.base.items() if key != "verdicts"}
        with self.assertRaises(self.cut.Refused):
            self.cut.judged(document, self.request)

    def test_a_docs_only_skip_is_green_only_with_every_count_zero(self):
        skipped = {"verdict": "skipped: docs-only", "coverage": {}, "invocations": 0, "tokens": 0, "minutes": 0}
        self.assertEqual(self.state(**skipped), "green")
        dirty = (
            {"verdicts": {"confirmed": 0, "needs_validation": 5, "rejected": 0}},
            {"severities": dict(ZERO_SEVERITIES) | {"critical": 9}},
            {"coverage": {"deferred": 4}},
            {"invocations": 1},
            {"tokens": 5},
            {"accepted": ROWS},
        )
        for changes in dirty:
            with self.subTest(changes=changes):
                self.assertEqual(self.state(**{**skipped, **changes}), "refused")



if __name__ == "__main__":
    unittest.main()
