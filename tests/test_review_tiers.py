"""Exercise requirement 159: review tiers by size, risk and destination, and the model table."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from review_support import SKILL, change, fixture, git, install, review

sys.path.insert(0, str(SKILL / "scripts"))

import hub_support  # noqa: F401
import review_memory
import review_stamp
import review_tiers as tiers
from kvb_orchestrator import reviewmodels
from kvb_orchestrator.errors import ToolError

BLOCKING = ("critical", "high")
LIMIT = 400


class TestTierChoice(unittest.TestCase):
    def test_size_risk_and_occasion_pick_the_tier(self):
        cases = [
            (LIMIT, ["src/app.py"], tiers.PUSH, tiers.SMALL),
            (LIMIT + 1, ["src/app.py"], tiers.PUSH, tiers.MEDIUM),
            (3, ["skills/kvb-org-organize/scripts/hooks.py"], tiers.PUSH, tiers.MEDIUM),
            (3, [".github/workflows/test.yml"], tiers.PUSH, tiers.MEDIUM),
            (3, [".claude/settings.json"], tiers.PUSH, tiers.MEDIUM),
            (3, ["orchestrator/client/signing.py"], tiers.PUSH, tiers.MEDIUM),
            (3, ["src/app.py"], tiers.MERGE, tiers.FULL),
            (3, ["src/app.py"], tiers.RELEASE, tiers.FULL),
        ]
        for lines, paths, occasion, tier in cases:
            with self.subTest(lines=lines, paths=paths, occasion=occasion):
                self.assertEqual(tiers.tier_of(lines, paths, occasion, LIMIT, None), tier)

    def test_the_operator_override_wins(self):
        self.assertEqual(tiers.tier_of(5_000, [".github/workflows/x.yml"], tiers.PUSH, LIMIT, tiers.SMALL), tiers.SMALL)
        self.assertEqual(tiers.tier_of(1, ["a.py"], tiers.PUSH, LIMIT, tiers.FULL), tiers.FULL)

    def test_effort_follows_the_occasion(self):
        self.assertEqual(tiers.EFFORT, {tiers.PUSH: "low", tiers.MERGE: "high", tiers.RELEASE: "max"})

    def test_harness_skills_by_tier(self):
        names = [tiers.CODE_REVIEW, tiers.SECURITY_REVIEW]
        self.assertEqual(tiers.harness_lenses(tiers.SMALL, names, ["hooks/x.sh"]), [])
        self.assertEqual(tiers.harness_lenses(tiers.MEDIUM, names, ["src/app.py"]), [tiers.CODE_REVIEW])
        self.assertEqual(tiers.harness_lenses(tiers.MEDIUM, names, ["hooks/x.sh"]), names)
        self.assertEqual(tiers.harness_lenses(tiers.FULL, names, ["src/app.py"]), names)

    def test_skeptics_below_full_only_for_critical_and_high(self):
        self.assertEqual(tiers.skeptic_roles("medium", tiers.SMALL, BLOCKING), ())
        self.assertEqual(tiers.skeptic_roles("high", tiers.SMALL, BLOCKING), ("lens", "blocker"))
        self.assertEqual(tiers.skeptic_roles("medium", tiers.FULL, BLOCKING), ("lens",))


class TestDestination(unittest.TestCase):
    def test_the_push_command_and_branch_name_the_occasion(self):
        cases = [
            ("git push --no-verify origin 1a2b:refs/heads/master", "feature/x", tiers.MERGE),
            ("git push origin master", "feature/x", tiers.MERGE),
            ("git push origin HEAD:refs/heads/feature/x", "master", tiers.PUSH),
            ("git push --follow-tags", "feature/x", tiers.RELEASE),
            ("git push origin v1.2.0:refs/tags/v1.2.0", "master", tiers.RELEASE),
            ("gipsn", "master", tiers.MERGE),
            ("gipsn", "feature/x", tiers.PUSH),
            ("", "master", tiers.MERGE),
        ]
        for command, branch, occasion in cases:
            with self.subTest(command=command, branch=branch):
                self.assertEqual(tiers.occasion_of(command, branch, "master"), occasion)

    def test_a_stamp_covers_only_the_occasions_its_tier_allows(self):
        cases = [
            ({"tier": tiers.SMALL, "occasion": tiers.PUSH}, tiers.PUSH, True),
            ({"tier": tiers.SMALL, "occasion": tiers.PUSH}, tiers.MERGE, False),
            ({"tier": tiers.FULL, "occasion": tiers.MERGE}, tiers.MERGE, True),
            ({"tier": tiers.FULL, "occasion": tiers.MERGE}, tiers.RELEASE, False),
            ({"tier": tiers.FULL, "occasion": tiers.RELEASE}, tiers.RELEASE, True),
            ({}, tiers.PUSH, True),
            ({}, tiers.MERGE, False),
        ]
        for entry, occasion, covered in cases:
            with self.subTest(entry=entry, occasion=occasion):
                self.assertEqual(tiers.covers(entry, occasion), covered)


class TestModelTable(unittest.TestCase):
    def test_defaults_name_haiku_sonnet_and_opus_for_claude_code(self):
        found = tiers.table(Path("/nonexistent/settings.json"))
        self.assertEqual(tiers.model(found, tiers.RUNTIME, tiers.SMALL, "reviewer"), "haiku")
        self.assertEqual(tiers.model(found, tiers.RUNTIME, tiers.MEDIUM, "standards"), "sonnet")
        self.assertEqual(tiers.model(found, tiers.RUNTIME, tiers.FULL, "legal"), "haiku")
        self.assertEqual(tiers.model(found, tiers.RUNTIME, tiers.FULL, "blocker"), "opus")
        self.assertEqual(tiers.model(found, "codex", tiers.FULL, "standards"), tiers.DEFAULT_MODEL)
        self.assertEqual(tiers.limit_of(found), LIMIT)

    def test_a_hand_edit_overrides_one_lens_and_keeps_the_rest(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps({"review": {"lines": 250, "harnesses": {"codex": {"models": ["codex-model"], "lenses": {"full": {"standards": "codex-model"}}}}}}), encoding="utf-8")
            found = tiers.table(path)
        self.assertEqual(tiers.model(found, "codex", tiers.FULL, "standards"), "codex-model")
        self.assertEqual(tiers.model(found, tiers.RUNTIME, tiers.FULL, "standards"), "sonnet")
        self.assertEqual(tiers.limit_of(found), 250)


class TestHubSetting(unittest.TestCase):
    def test_the_hub_and_the_skill_share_one_default_table(self):
        self.assertEqual(reviewmodels.DEFAULTS, tiers.DEFAULTS)
        self.assertEqual(reviewmodels.review_setting(reviewmodels.DEFAULTS), reviewmodels.DEFAULTS)

    def test_a_lens_model_outside_its_harness_list_is_refused(self):
        bad = {"lines": 400, "harnesses": {"codex": {"models": ["a"], "lenses": {"full": {"standards": "b"}}}}}
        with self.assertRaises(ToolError):
            reviewmodels.review_setting(bad)
        with self.assertRaises(ToolError):
            reviewmodels.review_setting({**reviewmodels.DEFAULTS, "lines": 0})

    def test_a_new_harness_with_its_own_models_is_kept(self):
        given = {"lines": 300, "harnesses": {"aider": {"models": ["m1", "m2"], "lenses": {"small": {"reviewer": "m1"}}}}}
        self.assertEqual(reviewmodels.review_setting(given), given)


class TestReviewCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = install(self.root, False)
        self.repo = fixture(self.root)
        self.target = f"range {git(self.repo, 'rev-parse', '@{u}').strip()}..HEAD"

    def plan(self, *extra: str) -> dict:
        done = review(self.root, self.env, "plan", "--repo", str(self.repo), "--target", self.target, *extra)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_small_push_runs_one_haiku_reviewer_at_low_effort_and_no_harness(self):
        found = self.plan("--harness", "code-review", "--harness", "security-review")
        judges = {item["lens"]: (item["model"], item["effort"]) for item in found["lenses"] if not item["script"]}
        self.assertEqual((found["tier"], found["effort"]), (tiers.SMALL, "low"))
        self.assertEqual(judges, {"reviewer": ("haiku", "low")})

    def test_a_hook_change_runs_medium_with_security_review(self):
        change(self.repo, {"hooks/pre-push.sh": "#!/bin/sh\nexit 0\n"}, "hook")
        found = self.plan("--harness", "code-review", "--harness", "security-review")
        names = [item["lens"] for item in found["lenses"]]
        self.assertEqual(found["tier"], tiers.MEDIUM)
        self.assertIn("harness:security-review", names)
        self.assertIn("standards", names)

    def test_a_merge_is_full_at_high_effort_and_a_release_at_max(self):
        self.assertEqual((self.plan("--occasion", "merge")["tier"], self.plan("--occasion", "merge")["effort"]), (tiers.FULL, "high"))
        self.assertEqual(self.plan("--occasion", "release")["effort"], "max")

    def test_the_push_hook_refuses_a_small_stamp_for_a_push_to_master(self):
        tree = git(self.repo, "rev-parse", "HEAD^{tree}").strip()
        stamps = Path(git(self.repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()) / review_memory.STAMPS
        row = f"operator.py add --dir {self.repo} --command 'git push origin HEAD:refs/heads/master' --check manual"
        for tier, occasion, refused in ((tiers.SMALL, tiers.PUSH, True), (tiers.FULL, tiers.MERGE, False)):
            with self.subTest(tier=tier, occasion=occasion):
                stamps.write_text(json.dumps({tree: {"verdict": review_stamp.CLEAN, "tier": tier, "occasion": occasion}}), encoding="utf-8")
                [(directory, pushed)] = review_stamp.pushed_rows(row)
                reason = review_stamp.refusal(directory, pushed)
                self.assertEqual(reason is not None, refused, reason)

    def test_the_table_file_sets_the_model_the_codex_brief_names(self):
        table = self.root / "home" / ".local" / "state" / "kvb-orchestrator" / "settings.json"
        table.parent.mkdir(parents=True)
        table.write_text(json.dumps({"review": {"harnesses": {"codex": {"models": ["codex-model"], "lenses": {"full": {"standards": "codex-model"}}}}}}), encoding="utf-8")
        done = review(self.root, self.env, "brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards", "--tier", "full", "--runtime", "codex")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("model: codex-model; effort: low", done.stdout)


if __name__ == "__main__":
    unittest.main()
