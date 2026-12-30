"""The plan of a review: its models from the routing matrix, and its length."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

from review_support import SKILL, ReviewCase, TierCase, change, review

sys.path.insert(0, str(SKILL / "scripts"))

import review_tiers as tiers


class TestPlanLength(ReviewCase):
    def test_the_plan_counts_files_and_names_them_only_when_asked(self):
        (self.repo / "beaver.blend").write_bytes(b"BLENDER\x00\x01\x02" * 8)
        change(self.repo, {f"src/part{number}.py": f"N = {number}\n" for number in range(5)}, "inputs")
        named = self.plan()
        short = self.ok("plan", "--repo", str(self.repo), "--target", self.target)
        counted = json.loads(short)
        self.assertEqual(counted["left_out"], len(named["left_out"]))
        self.assertEqual([item["missing"] for item in counted["lenses"]], [len(item["missing"]) for item in named["lenses"]])
        self.assertGreater(max(item["missing"] for item in counted["lenses"]), 4)
        self.assertNotIn("part3.py", short)
        self.assertNotIn("beaver.blend", short)


class TestPlanModels(TierCase):
    def route(self, *args: str) -> str:
        """Returns:
            The model route.py resolve names for a class on a harness, None
            where it names none.
        """
        script = self.root / "skills" / "kvb-org-route" / "scripts" / "route.py"
        env = {key: value for key, value in self.env.items() if key != "CLAUDE_CODE_REMOTE"}
        done = subprocess.run([sys.executable, str(script), "resolve", *args], env=env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return re.search(r"; model (\S+) \(", done.stdout).group(1)

    def named(self, tier: str, harness: str) -> dict[str, tuple[str | None, str | None]]:
        """Returns:
            Per part of the review the plan prints its model and the
            sentence it prints instead of one, a critical finding recorded
            so that both skeptics stand in the plan.
        """
        found = self.plan("--tier", tier, "--runtime", harness)
        parts = {item["lens"]: (item["model"], item.get("problem")) for item in found["lenses"] if not item["script"]}
        for item in found["skeptics"]:
            parts.update({"blocker" if role == "blocker" else "skeptic": (model, item.get("problem")) for role, model in item["models"].items()})
        return parts

    def test_the_plan_names_for_each_part_the_model_the_router_names_before_and_after_one_edit_of_the_matrix(self):
        finding = self.root / "finding.json"
        finding.write_text(json.dumps([{"severity": "critical", "rule": "R", "path": "src/app.py", "line": 1, "message": "broken", "evidence": "read"}]), encoding="utf-8")
        path = self.root / "skills" / "kvb-org-route" / "matrix.json"
        matrix = json.loads(path.read_text(encoding="utf-8"))
        classes = {cell["part"]: name for name, cell in matrix["classes"].items() if "part" in cell}
        parts = {tiers.SMALL: {"reviewer", "skeptic", "blocker"}, tiers.MEDIUM: {"standards", "legal", "skeptic", "blocker"}, tiers.FULL: {"standards", "legal", "skeptic", "blocker"}}
        seen = []
        for model in (None, "fable"):
            if model:
                matrix["adapters"]["claude-code"]["tiers"]["balanced"] = model
                path.write_text(json.dumps(matrix), encoding="utf-8")
            wanted = {part: self.route(name, "--harness", "claude-code") for part, name in classes.items()}
            seen.append(wanted["standards"])
            for tier, lens in ((tiers.SMALL, "reviewer"), (tiers.FULL, "standards")):
                done = review(self.root, self.env, "record", "--repo", str(self.repo), "--target", self.target, "--lens", lens, "--findings", str(finding), "--tier", tier)
                self.assertEqual(done.returncode, 0, done.stderr)
            for tier, held in parts.items():
                with self.subTest(tier=tier, edited=model):
                    self.assertEqual(self.named(tier, "claude-code"), {part: (wanted[part], None) for part in held})
        self.assertEqual(seen, ["opus", "fable"])

    def test_each_harness_gets_a_model_or_the_sentence_that_none_is_set_and_there_the_review_stops(self):
        self.assertEqual(self.named(tiers.FULL, "codex")["standards"], (self.route("review-standards", "--harness", "codex"), None))
        for harness, words in (("gemini-cli", "gemini-cli has no model for the tier balanced of review-standards"), ("aider", "aider has no column in the routing matrix")):
            with self.subTest(harness=harness):
                model, problem = self.named(tiers.FULL, harness)["standards"]
                self.assertIsNone(model)
                self.assertIn(words, problem)
                done = review(self.root, self.env, "brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards", "--tier", "full", "--runtime", harness)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn(f"the review stops: {problem}", done.stderr)

    def notice(self, text: str) -> subprocess.CompletedProcess:
        """Args:
            text: the Orchestrator's settings.json the install finds.

        Returns:
            The finished run of the notice an install prints.
        """
        saved = self.root / "settings.json"
        saved.write_text(text, encoding="utf-8")
        script = self.root / "skills" / "kvb-code-review" / "scripts" / "review_table.py"
        done = subprocess.run([sys.executable, "-I", str(script), "--settings", str(saved)], env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(saved.read_text(encoding="utf-8"), text)
        return done

    def test_the_install_names_each_model_edited_by_hand_with_its_row_and_nothing_else(self):
        lenses = {"small": {"reviewer": "haiku", "gone": "opus"}, "medium": {"standards": "sonnet", "legal": "haiku"}, "full": {"standards": "opus", "blocker": "fable"}}
        done = self.notice(json.dumps({"review": {"lines": 250, "harnesses": {"claude-code": {"models": ["opus"], "lenses": lenses}, "gemini-cli": {"lenses": {"full": {"legal": "pro"}}}}}}))
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(done.stdout.splitlines()[1:], ["  claude-code small gone: opus, a part the routing matrix has no row for", "  claude-code medium standards: sonnet, row review-standards of the routing matrix names opus",
                                                         "  claude-code full blocker: fable, row review-blocker of the routing matrix names opus", "  gemini-cli full legal: pro, row review-legal of the routing matrix names no model"])

    def test_the_install_compares_the_other_harnesses_where_an_older_hub_wrote_no_tiers_for_one(self):
        council = Path(self.env["AGENTS_COUNCIL_ROOT"])
        council.mkdir(parents=True, exist_ok=True)
        (council / "models.json").write_text(json.dumps({"tiers": {"claude-code": {"fast": "haiku", "standard": "", "deep": "", "local": ""}}}), encoding="utf-8")
        done = self.notice(json.dumps({"review": {"harnesses": {"gemini-cli": {"lenses": {"full": {"legal": "pro", "standards": "pro"}}}, "claude-code": {"lenses": {"full": {"blocker": "fable"}}}}}}))
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        said = done.stdout.splitlines()[1:]
        self.assertEqual((len(said), said[1]), (2, "  claude-code full blocker: fable, row review-blocker of the routing matrix names opus"))
        self.assertRegex(said[0], r"^  gemini-cli: not compared, .*no tier table for gemini-cli")

    def test_a_part_keeps_its_model_between_its_brief_and_its_record_whatever_the_next_logged_run_says(self):
        log = self.root / "spawns.jsonl"
        self.env["SUBAGENT_MODEL_LOG"] = str(log)
        before = self.named(tiers.FULL, "claude-code")
        runs = [{"kind": "run", "task_class": "review-legal", "task": f"t{number}", "tier": "fast", "minutes": 1.0, "tokens": 10, "outcome": "failed"} for number in range(40)]
        log.write_text("".join(json.dumps(run) + "\n" for run in runs), encoding="utf-8")
        self.assertEqual(self.named(tiers.FULL, "claude-code"), before)
        self.assertEqual(self.route("review-legal", "--harness", "claude-code"), before["legal"][0])

    def test_the_install_is_silent_without_an_edited_model_and_says_an_unreadable_file(self):
        for text in (json.dumps({"review": {"lines": 250}}), json.dumps({"review": {"harnesses": {"claude-code": {"lenses": {"full": {"standards": "opus"}}}}}}), "{}"):
            with self.subTest(text=text):
                done = self.notice(text)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        done = self.notice("{")
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("settings.json: ", done.stderr)

    def test_a_pin_to_another_harness_stops_the_part_and_one_to_its_own_names_the_model(self):
        path = self.root / "skills" / "kvb-org-route" / "matrix.json"
        matrix = json.loads(path.read_text(encoding="utf-8"))
        matrix["classes"]["review-legal"]["pin"] = "codex:gpt-next"
        path.write_text(json.dumps(matrix), encoding="utf-8")
        self.assertEqual(self.named(tiers.FULL, "codex")["legal"], ("gpt-next", None))
        self.assertEqual(self.named(tiers.FULL, "claude-code")["legal"], (None, "review-legal is pinned to codex, which a review on claude-code cannot run"))

    def test_the_effort_is_the_one_of_the_occasion_also_where_the_hub_sets_one_for_the_class(self):
        routing = self.root / "council" / "routing.json"
        routing.parent.mkdir(parents=True, exist_ok=True)
        routing.write_text(json.dumps({"general": {"classes": {"review-standards": {"tier": "fast", "effort": "low"}}}}), encoding="utf-8")
        for occasion, effort in ((tiers.PUSH, "low"), (tiers.MERGE, "high"), (tiers.RELEASE, "max")):
            with self.subTest(occasion=occasion):
                done = review(self.root, self.env, "brief", "--repo", str(self.repo), "--target", self.target, "--lens", "standards", "--tier", "full", "--occasion", occasion)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn(f"task-class: review-standards\nmodel: haiku; effort: {effort}\n", done.stdout)


if __name__ == "__main__":
    unittest.main()
