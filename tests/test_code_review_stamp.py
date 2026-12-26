from __future__ import annotations

import contextlib
import json
import re
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

from review_support import (
    HIGH,
    MEDIUM,
    SKILL,
    STORE,
    ReviewCase,
    change,
    git,
    script,
    session,
    starts,
)

WAIVED = "# nocheck" + ": test.text-presence -- reason"
PINNED = "// nocheck" + ": test.value-pinning"
TEST_RULES = re.compile(r"^tests\.md:\d+ #", re.MULTILINE)


class TestWaiverLens(ReviewCase):
    def test_only_added_waivers_of_presence_and_pinning_are_high_findings(self):
        diff = "\n".join([
            "+++ b/tests/test_a.py", "@@ -1,0 +1,3 @@", "+def test_a():", f"+    pass  {WAIVED}", "+X = 1  # nocheck" + ": docs.other",
            "+++ b/web/a.js", "@@ -3,2 +3,2 @@", f"-old  {PINNED}", f"+kept();  {PINNED}",
            "+++ b/tests/test_b.py", "@@ -4,1 +4,0 @@", f"-gone  {WAIVED}",
        ])
        found = script("waivers").findings(diff)
        self.assertEqual([(item["path"], item["line"], item["severity"]) for item in found], [("tests/test_a.py", 2, "high"), ("web/a.js", 3, "high")])

    def test_the_lens_runs_on_the_change_and_a_confirmed_waiver_blocks(self):
        change(self.repo, {"tests/test_x.py": f"def test_x():\n    assert True  {WAIVED}\n"}, "waive")
        self.reviewed([])
        waivers = [item for item in self.plan()["skeptics"] if item["lens"] == "waivers"]
        self.assertEqual(len(waivers), 1)
        self.judge([{"key": waivers[0]["key"], "role": role, "verdict": "confirmed", "evidence": "added line"} for role in ("lens", "blocker")])
        done = self.call("verdict", "--repo", str(self.repo), "--target", self.target)
        self.assertIn("verdict: blocked", done.stdout)
        self.assertRegex(done.stdout, re.compile(r"\| high \| waivers \| tests/test_x\.py:2 \|"))

    def test_the_pre_card_check_exits_1_on_a_staged_waiver_and_0_once_it_is_gone(self):
        command = [sys.executable, "-I", str(SKILL / "scripts" / "waivers.py"), "--repo", str(self.repo), "--staged"]
        (self.repo / "tests").mkdir(exist_ok=True)
        (self.repo / "tests" / "test_y.py").write_text(f"X = 1  {WAIVED}\n", encoding="utf-8")
        git(self.repo, "add", "tests/test_y.py")
        flagged = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual((flagged.returncode, flagged.stdout.startswith("tests/test_y.py:1: ")), (1, True))
        git(self.repo, "rm", "--cached", "-q", "tests/test_y.py")
        self.assertEqual(subprocess.run(command, capture_output=True, text=True, check=False).returncode, 0)

    def test_an_excluded_path_never_reaches_the_diff_the_lens_reads(self):
        change(self.repo, {"locale/de/LC_MESSAGES/app.po": f"{WAIVED}\n", "tests/test_z.py": f"X = 1  {WAIVED}\n"}, "waive")
        command = [sys.executable, "-I", str(SKILL / "scripts" / "waivers.py"), "--repo", str(self.repo), "--base", self.base, "--json"]

        def flagged(*extra: str) -> list[str]:
            done = subprocess.run([*command, *extra], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 1, done.stderr)
            return sorted(item["path"] for item in json.loads(done.stdout))

        self.assertEqual(flagged(), ["locale/de/LC_MESSAGES/app.po", "tests/test_z.py"])
        self.assertEqual(flagged("--exclude", "locale/*/LC_MESSAGES/*.po"), ["tests/test_z.py"])

    def test_without_an_added_waiver_the_lens_runs_and_finds_nothing(self):
        report = json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target))
        self.assertEqual(report["waivers"]["status"], "ran")
        self.assertEqual([item for item in self.plan()["skeptics"] if item["lens"] == "waivers"], [])

    def test_the_standards_and_reviewer_briefs_may_cite_the_test_rules(self):
        standards = self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards")
        self.assertRegex(standards, TEST_RULES)
        self.tier = "small"
        self.assertRegex(self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", "reviewer"), TEST_RULES)

    def test_the_autonomy_and_reviewer_briefs_may_cite_the_autonomy_checks(self):
        section = r"kvb-check-autonomy/checks\.md:\d+ ## Model calls"
        for lens, tier in (("autonomy", "medium"), ("reviewer", "small")):
            with self.subTest(lens=lens):
                self.tier = tier
                self.assertRegex(self.ok("brief", "--repo", str(self.repo), "--target", self.target, "--lens", lens), section)

    def test_changed_autonomy_checks_rerun_the_lenses_that_cite_them_and_no_other(self):
        self.reviewed([])
        checks = self.root / "skills" / "kvb-check-autonomy" / "checks.md"
        checks.write_text("# Autonomy checks\n\n## Knowledge\n\nCheck it.\n", encoding="utf-8")
        self.assertEqual([bool(self.lens(name)["missing"]) for name in ("standards", "legal", "autonomy")], [False, False, True])


class TestReviewLevels(ReviewCase):
    def planned(self, *extra: str) -> dict:
        return json.loads(self.ok("plan", "--repo", str(self.repo), "--target", self.target, *extra))

    def missing(self, lens: str, *extra: str) -> list[str]:
        return next(item for item in self.planned(*extra)["lenses"] if item["lens"] == lens)["missing"]

    def test_a_merge_reruns_what_a_medium_push_review_judged_and_a_second_merge_reruns_nothing(self):
        empty = self.root / "empty.json"
        empty.write_text("[]", encoding="utf-8")
        self.ok("run", "--repo", str(self.repo), "--target", self.target, "--tier", "medium")
        for lens in ("standards", "legal", "autonomy"):
            self.ok("record", "--repo", str(self.repo), "--target", self.target, "--lens", lens, "--findings", str(empty), "--tier", "medium")
        self.assertEqual(self.missing("standards", "--tier", "medium"), [])
        self.assertEqual(sorted(self.missing("standards", "--occasion", "merge")), sorted(self.missing("legal", "--occasion", "merge")))
        self.assertNotEqual(self.missing("standards", "--occasion", "merge"), [])
        for lens in ("standards", "legal", "autonomy"):
            self.ok("record", "--repo", str(self.repo), "--target", self.target, "--lens", lens, "--findings", str(empty), "--occasion", "merge")
        self.assertEqual((self.missing("standards", "--occasion", "merge"), self.missing("legal", "--occasion", "merge")), ([], []))
        self.assertEqual((self.missing("standards", "--tier", "medium"), self.missing("standards")), ([], []))

    def test_a_full_review_counts_for_a_later_small_one(self):
        self.reviewed([])
        self.assertEqual(self.missing("reviewer", "--tier", "small"), [])

    def test_a_verdict_counts_only_where_its_model_ranks_at_or_above_the_required_one(self):
        table = self.root / "home" / ".local" / "state" / "kvb-orchestrator" / "settings.json"
        table.parent.mkdir(parents=True)
        left = []
        for skeptic in ("sonnet", "opus"):
            lenses = {tier: {"skeptic": skeptic} for tier in ("small", "full")}
            table.write_text(json.dumps({"review": {"harnesses": {"claude-code": {"lenses": lenses}}}}), encoding="utf-8")
            if not left:
                self.reviewed([MEDIUM])
                key = self.plan()["skeptics"][0]["key"]
                self.judge([{"key": key, "role": "lens", "verdict": "confirmed", "evidence": "read"}])
            left.append([item["key"] for item in self.plan()["skeptics"]])
        self.assertEqual(left, [[], [key]])

    def test_a_second_clone_of_the_same_change_starts_no_lens(self):
        self.reviewed([])
        clone = self.root / "clone"
        git(self.root, "clone", "-q", str(self.repo), str(clone))
        (self.root / "lens.log").unlink()
        planned = json.loads(self.ok("plan", "--repo", str(clone), "--target", self.target))
        self.assertEqual([item["lens"] for item in planned["lenses"] if item["missing"]], [])
        self.ok("run", "--repo", str(clone), "--target", self.target)
        self.assertEqual(starts(self.root), [])
        self.assertIn("verdict: clean", self.ok("verdict", "--repo", str(clone), "--target", self.target))
        self.ok("stamp", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(self.ok("status", "--repo", str(clone)).strip(), "review: clean")

    def test_a_line_moved_into_another_block_reruns_the_diff_lenses(self):
        change(self.repo, {"src/app.py": "if CHECKED:\n    guard()\n    act()\n"}, "guarded")
        self.reviewed([])
        self.assertEqual(self.lens("security")["status"], "cached")
        change(self.repo, {"src/app.py": "if CHECKED:\n    guard()\nact()\n"}, "unguarded")
        self.assertEqual(self.lens("security")["status"], "run")

    def test_other_bytes_in_a_binary_file_rerun_the_diff_lenses(self):
        change(self.repo, {"src/mark.bin": "\0one"}, "binary")
        self.reviewed([])
        change(self.repo, {"src/mark.bin": "\0two"}, "other bytes")
        self.assertEqual(self.lens("security")["status"], "run")


class TestStoreMigration(ReviewCase):
    def legacy(self) -> dict:
        with contextlib.closing(sqlite3.connect(self.root / STORE)) as connection:
            rows = connection.execute("SELECT section, key, value FROM records WHERE section IN ('files', 'diffs', 'verdicts')").fetchall()
        data = {"files": {}, "diffs": {}, "verdicts": {}}
        for section, key, value in rows:
            data[section][key] = json.loads(value)
        return data

    def test_a_json_store_left_in_a_clone_is_adopted_on_first_use_and_counts_for_a_push(self):
        self.reviewed([])
        data = self.legacy()
        (self.root / STORE).unlink()
        common = self.repo / ".git"
        (common / "kvb-review-cache.json").write_text(json.dumps(data), encoding="utf-8")
        (self.root / "lens.log").unlink()
        self.assertEqual([item["lens"] for item in self.plan()["lenses"] if item["missing"]], [])
        self.assertEqual(((common / "kvb-review-cache.json").exists(), (common / "kvb-review-cache.json.migrated").is_file()), (False, True))
        self.assertNotEqual([item["lens"] for item in json.loads(self.ok("plan", "--repo", str(self.repo), "--target", self.target, "--occasion", "merge"))["lenses"] if item["missing"]], [])

    def test_migrate_imports_every_old_store_below_its_roots_once(self):
        self.reviewed([])
        data = self.legacy()
        (self.root / STORE).unlink()
        common = self.repo / ".git"
        (common / "kvb-review-cache.json").write_text(json.dumps(data), encoding="utf-8")
        (common / "kvb-review.json").write_text(json.dumps({"t" * 40: {"verdict": "clean"}}), encoding="utf-8")
        command = [sys.executable, "-I", str(self.root / "skills" / "kvb-code-review" / "scripts" / "review_store.py"), "migrate", "--root", str(self.root)]
        first = subprocess.run(command, env=self.env, capture_output=True, text=True, check=False)
        records = sum(len(section) for section in data.values()) + 1
        self.assertEqual((first.returncode, first.stdout.split(" into ")[0]), (0, f"review store: imported {records} record(s) from 1 store(s)"), first.stderr)
        again = subprocess.run(command, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(again.stdout.split(" into ")[0], "review store: imported 0 record(s) from 0 store(s)")
        self.assertEqual(sorted(path.name for path in common.glob("kvb-review*")), ["kvb-review-cache.json.migrated", "kvb-review.json.migrated"])

    def test_the_security_cache_kvb_quality_security_still_writes_stays_and_imports_once(self):
        council = Path(self.env["AGENTS_COUNCIL_ROOT"])
        (council / "security-cache.migrated").mkdir(parents=True)
        (council / "security-cache.migrated" / "old.json").write_text("[]", encoding="utf-8")
        (council / "security-cache").mkdir()
        (council / "security-cache" / "live.json").write_text("[]", encoding="utf-8")
        command = [sys.executable, "-I", str(self.root / "skills" / "kvb-code-review" / "scripts" / "review_store.py"), "migrate", "--root", str(self.root / "none")]
        first = subprocess.run(command, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual((first.returncode, first.stdout.split(" into ")[0]), (0, "review store: imported 1 record(s) from 1 store(s)"), first.stderr)
        again = subprocess.run(command, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual((again.returncode, again.stdout.split(" into ")[0]), (0, "review store: imported 0 record(s) from 0 store(s)"), again.stderr)
        self.assertTrue((council / "security-cache" / "live.json").is_file())


class TestVerdictAndStamp(ReviewCase):
    def confirm(self, roles: tuple[str, ...]) -> None:
        key = self.plan()["skeptics"][0]["key"]
        self.judge([{"key": key, "role": role, "verdict": "confirmed", "evidence": "reproduced"} for role in roles])

    def test_a_confirmed_high_finding_blocks(self):
        self.reviewed([HIGH])
        self.assertEqual(self.plan()["skeptics"][0]["roles"], ["lens", "blocker"])
        self.confirm(("lens",))
        self.assertIn("verdict: pending", self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout)
        self.confirm(("blocker",))
        done = self.call("verdict", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(done.returncode, 1)
        self.assertIn("verdict: blocked", done.stdout)
        self.assertRegex(done.stdout, re.compile(r"\| high \| standards \| src/app\.py:1 \| comment rule broken \| confirmed \|"))

    def test_only_medium_and_low_confirmed_is_clean(self):
        self.reviewed([MEDIUM, {**MEDIUM, "severity": "low", "line": 2, "message": "name"}])
        self.judge([{"key": item["key"], "role": "lens", "verdict": "confirmed", "evidence": "read"} for item in self.plan()["skeptics"]])
        self.assertIn("verdict: clean", self.ok("verdict", "--repo", str(self.repo), "--target", self.target))

    def test_a_refuted_finding_stays_in_the_table_and_does_not_block(self):
        self.reviewed([HIGH])
        key = self.plan()["skeptics"][0]["key"]
        self.judge([{"key": key, "role": "lens", "verdict": "refuted", "evidence": "the rule allows it"}])
        out = self.ok("verdict", "--repo", str(self.repo), "--target", self.target)
        self.assertIn("| refuted | the rule allows it |", out)
        self.assertIn("verdict: clean", out)

    def test_the_stamp_refuses_a_dirty_tree_and_a_target_short_of_the_push(self):
        self.reviewed([])
        (self.repo / "src" / "app.py").write_text("dirty\n", encoding="utf-8")
        dirty = self.call("stamp", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual((dirty.returncode, "dirty" in dirty.stderr), (2, True))
        git(self.repo, "checkout", "--", "src/app.py")
        change(self.repo, {"src/more.py": "M = 1\n"}, "more")
        short = self.call("stamp", "--repo", str(self.repo), "--target", "range HEAD~1..HEAD")
        self.assertEqual((short.returncode, "everything the push sends" in short.stderr), (2, True))

    def test_status_follows_the_tree_and_survives_a_signing_only_rewrite(self):
        self.assertEqual(self.call("status", "--repo", str(self.repo)).stdout.strip(), "review: missing")
        self.reviewed([])
        self.ok("stamp", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(self.ok("status", "--repo", str(self.repo)).strip(), "review: clean")
        git(self.repo, "commit", "--amend", "--no-edit", "--date", "2020-01-01T00:00:00")
        self.assertEqual(self.ok("status", "--repo", str(self.repo)).strip(), "review: clean")
        change(self.repo, {"src/app.py": "VALUE = 7\n"}, "new")
        done = self.call("status", "--repo", str(self.repo))
        self.assertEqual((done.returncode, done.stdout.strip()), (1, "review: missing"))

    def test_a_planted_high_finding_ends_blocked_and_the_same_run_again_starts_no_lens(self):
        planted = {"security": 40, "findings": [{"severity": "high", "rule": "SEC-1", "path": "src/app.py", "line": 1, "sha1": "x", "context": None}]}
        self.env["REVIEW_FAKE"] = json.dumps({"security": {"out": planted}})
        self.reviewed([])
        key = next(item["key"] for item in self.plan()["skeptics"] if item["lens"] == "security")
        self.judge([{"key": key, "role": role, "verdict": "confirmed", "evidence": "exploit"} for role in ("lens", "blocker")])
        self.assertIn("verdict: blocked", self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout)
        (self.root / "lens.log").unlink()
        self.ok("run", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(starts(self.root), [])
        self.ok("stamp", "--repo", str(self.repo), "--target", self.target)
        status = self.call("status", "--repo", str(self.repo))
        self.assertEqual((status.returncode, status.stdout.strip()), (1, "review: blocked"))


class TestStampAcrossAMovedUpstream(ReviewCase):
    def hook(self) -> subprocess.CompletedProcess:
        row = f"operator.py add skills-push --dir {self.repo} --command gipsn --reason push --check pushed:{self.repo}"
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": row}})
        path = self.root / "skills" / "kvb-code-review" / "scripts" / "review.py"
        return subprocess.run([sys.executable, "-I", str(path), "hook"], input=event, env=self.env, capture_output=True, text=True, timeout=120, check=False)

    def moved_upstream(self) -> str:
        git(self.repo, "switch", "-c", "feature")
        change(self.repo, {"src/one.py": "ONE = 1\n"}, "pushed work")
        git(self.repo, "push", "-u", "origin", "feature")
        pushed = git(self.repo, "rev-parse", "HEAD").strip()
        change(self.repo, {"src/two.py": "TWO = 2\n"}, "unpushed work")
        self.target = f"range {pushed}..HEAD"
        self.reviewed([])
        self.ok("stamp", "--repo", str(self.repo), "--target", self.target)
        peer = self.root / "peer"
        git(self.root, "clone", "-q", "--branch", "feature", str(self.root / "remote.git"), str(peer))
        change(peer, {"src/peer.py": "PEER = 1\n"}, "a peer's first push")
        change(peer, {"src/peer.py": "PEER = 2\n"}, "a peer's second push")
        git(peer, "push", "-q", "origin", "feature")
        git(self.repo, "fetch", "-q", "origin")
        return pushed

    def test_a_stamp_made_before_upstream_moved_still_verifies_after_it_moved(self):
        pushed = self.moved_upstream()
        self.assertEqual(git(self.repo, "rev-list", "--count", f"{pushed}..@{{u}}").strip(), "2")
        self.assertEqual(self.ok("status", "--repo", str(self.repo)).strip(), "review: clean")
        allowed = self.hook()
        self.assertEqual(allowed.returncode, 0, allowed.stderr)

    def test_a_range_named_from_the_moved_upstream_finds_every_lens_in_memory_and_stamps_clean(self):
        self.moved_upstream()
        self.target = "range @{u}..HEAD"
        self.assertEqual([item["lens"] for item in self.plan()["lenses"] if item["missing"]], [])
        self.ok("stamp", "--repo", str(self.repo), "--target", self.target)
        self.assertEqual(self.ok("status", "--repo", str(self.repo)).strip(), "review: clean")


class TestWaiver(ReviewCase):
    def answer(self) -> str:
        question = json.loads(self.ok("question", "--repo", str(self.repo)))["question"]
        return f"Choice for decision d1 ({question}): Waive"

    def hub_file(self, name: str, signed: object) -> str:
        path = self.root / name
        path.write_text(json.dumps(signed), encoding="utf-8")
        return str(path)

    def waive(self, message: str, answer: str, signed: object) -> subprocess.CompletedProcess:
        return self.call("waive", "--repo", str(self.repo), "--message", message, "--answer", answer, "--agent", "Skills", "--hub", self.hub_file(f"{message}.json", signed))

    def test_a_signed_waiver_records_without_any_hub_call_and_status_says_waived(self):
        answer = self.answer()
        with session(self.root, {"m1": (answer, "Skills")}) as spend:
            signed = spend("m1", answer)
        done = self.waive("m1", answer, signed)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.ok("status", "--repo", str(self.repo)).strip(), "review: waived")

    def test_an_unmatched_foreign_or_keep_blocked_answer_and_a_missing_file_refuse(self):
        answer = self.answer()
        with session(self.root, {"m1": (answer, "Skills")}) as spend:
            signed = spend("m1", answer)
        kept = answer.replace(": Waive", ": Keep blocked")
        for case, done, reason in (
            ("unmatched", self.waive("m1", answer, {**signed, "match": False, "reason": "spent"}), "matched no waiver"),
            ("other text", self.waive("m1", answer, {**signed, "text": kept}), "signed text differs"),
            ("keep blocked", self.waive("m2", kept, {**signed, "text": kept}), "does not waive tree"),
            ("no object", self.waive("m1", answer, ["match"]), "matched no waiver"),
            ("no file", self.call("waive", "--repo", str(self.repo), "--message", "m1", "--answer", answer, "--agent", "Skills", "--hub", str(self.root / "none.json")), "none.json"),
        ):
            with self.subTest(case):
                self.assertEqual(done.returncode, 2)
                self.assertIn(reason, done.stderr)
        self.assertEqual(self.call("status", "--repo", str(self.repo)).stdout.strip(), "review: missing")


if __name__ == "__main__":
    unittest.main()
