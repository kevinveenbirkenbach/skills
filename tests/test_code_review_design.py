"""Requirement 516: the review asks the page skeptic when a page changed, and only then."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys

from _design_support import (
    CAMERA,
    NAMES_CAMERA,
    PAGE,
    SITE,
    SKILL,
    STYLE,
    answer,
    module,
)
from review_support import ReviewCase, change, git


class TestDesignLens(ReviewCase):
    def setUp(self):
        super().setUp()
        installed = self.root / "skills" / SKILL.name
        shutil.rmtree(installed)
        shutil.copytree(SKILL, installed, ignore=shutil.ignore_patterns("__pycache__"))
        self.program = installed / "scripts" / "design.py"
        change(self.repo, SITE, "site")
        self.base = git(self.repo, "rev-parse", "HEAD").strip()
        change(self.repo, {STYLE: "h1 { color: navy; }\n"}, "navy")
        self.target = f"range {self.base}..HEAD"

    def design(self, step: str, *options: str) -> str:
        done = subprocess.run([sys.executable, "-I", str(self.program), step, "--repo", str(self.repo), *options], env=self.env, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def read(self, before: dict, after: dict) -> None:
        """Args:
            before: what the stand-in reader answers for the page as it was.
            after: what it answers for the page as it is.
        """
        ends = ("--own", "--base", self.base, "--head", "HEAD")
        for state in ("before", "after"):
            self.design("take", *ends, "--state", state, "--", sys.executable, "-I", str(CAMERA))
        total = module("look.pictures").total
        sums = [total(self.repo / "build" / "design" / state / PAGE) for state in ("before", "after")]
        path = self.root / "marks.json"
        path.write_text(json.dumps(dict(zip(sums, (before, after), strict=True))), encoding="utf-8")
        self.design("record", "--marks", str(path))

    def verdict(self) -> tuple[dict, str]:
        """Returns:
            The entry of the lens in the report and the verdict of the review.
        """
        report = json.loads(self.call("run", "--repo", str(self.repo), "--target", self.target).stdout)
        self.record("standards", [])
        self.record("legal", [])
        return report["design"], self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout

    def test_a_reader_that_gives_good_marks_lets_the_change_pass(self):
        self.read(answer(80), answer(82))
        lens, verdict = self.verdict()
        self.assertEqual((lens["status"], lens["findings"]), ("ran", 0))
        self.assertIn("design ran", verdict)
        self.assertIn("verdict: clean", verdict)

    def test_a_reader_that_gives_a_bad_mark_stops_the_change_with_its_sentence(self):
        self.read(answer(90), answer(95, colour=30))
        lens, verdict = self.verdict()
        self.assertEqual((lens["status"], lens["findings"]), ("ran", 1))
        self.assertIn("colour 30 of 100, wide-light: In the left column", verdict)
        self.assertIn("verdict: blocked", verdict)

    def refuted(self) -> str:
        """Returns:
            The verdict once a skeptic said refuted, in every role, to every
            finding of the lens.
        """
        findings = json.loads(self.ok("findings", "--repo", str(self.repo), "--target", self.target))
        keys = [one["key"] for one in findings if one["lens"] == "design"]
        self.assertEqual((len(keys), self.plan()["skeptics"]), (1, []))
        self.judge([{"key": key, "role": role, "verdict": "refuted", "evidence": "looks fine"} for key in keys for role in ("lens", "blocker")])
        return self.call("verdict", "--repo", str(self.repo), "--target", self.target).stdout

    def test_no_skeptic_clears_a_bad_mark(self):
        self.read(answer(90), answer(95, colour=30))
        self.verdict()
        verdict = self.refuted()
        self.assertIn("only the operator clears it", verdict)
        self.assertIn("verdict: blocked", verdict)

    def without_camera(self, files: dict[str, str], later: dict[str, str]) -> tuple[dict, str]:
        """Args:
            files: what the base holds beside the site, which names no camera.
            later: what the change brings.

        Returns:
            As verdict().
        """
        (self.repo / NAMES_CAMERA).unlink()
        change(self.repo, files, "no camera")
        self.base = git(self.repo, "rev-parse", "HEAD").strip()
        change(self.repo, later, "later")
        self.target = f"range {self.base}..HEAD"
        return self.verdict()

    def test_a_repository_without_a_camera_is_told_so_and_not_stopped(self):
        lens, verdict = self.without_camera({}, {STYLE: "h1 { color: black; }\n"})
        self.assertEqual(lens["status"], "skipped")
        self.assertIn("skipped: design: not looked at: this repository names no camera", verdict)
        self.assertNotIn("unreviewed: design", verdict)
        self.assertIn("verdict: clean", verdict)

    def test_work_nobody_here_wrote_is_told_and_neither_stops_nor_counts_as_looked_at(self):
        git(self.repo, "commit", "-q", "--amend", "--no-edit", "--author", "Stranger <stranger@example.org>")
        lens, verdict = self.verdict()
        self.assertEqual((lens["status"], lens["reason"]), ("skipped", "not looked at: foreign work, nobody looked"))
        self.assertIn("skipped: design: not looked at: foreign work, nobody looked", verdict)
        self.assertNotIn("design ran", verdict)

    def test_whoever_asks_for_the_lenses_must_name_the_deleted_files(self):
        lenses = module("review_lenses")
        self.assertIn(lenses.DESIGN, lenses.every([], "full", [], False, [STYLE]))
        with self.assertRaises(TypeError):
            lenses.every([], "full", [], False)

    def test_a_lowered_limit_stops_without_a_camera_and_no_skeptic_clears_it(self):
        limits = json.loads((SKILL / "limits.json").read_text(encoding="utf-8"))
        name = "skills/kvb-check-design/limits.json"
        _, verdict = self.without_camera({name: json.dumps(limits)}, {name: json.dumps({**limits, "total": 10}), STYLE: "h1 { color: black; }\n"})
        self.assertIn("total is not what it was", verdict)
        self.assertIn("verdict: blocked", self.refuted())

    def test_without_a_mark_the_review_is_pending_and_names_page_and_picture(self):
        lens, verdict = self.verdict()
        self.assertEqual(lens["status"], "failed")
        self.assertIn(f"not looked at {PAGE}: no picture wide-light.png", lens["reason"])
        self.assertIn("unreviewed: design", verdict)
        self.assertNotIn("verdict: clean", verdict)

    def test_marks_given_after_a_pending_review_count_in_the_next_run(self):
        self.verdict()
        self.read(answer(80), answer(82))
        self.assertEqual(self.verdict()[0]["status"], "ran")

    def test_a_change_that_only_deletes_a_style_is_looked_at_too(self):
        (self.repo / STYLE).unlink()
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "gone")
        self.target = "range HEAD~1..HEAD"
        lens, verdict = self.verdict()
        self.assertIn(f"not looked at {PAGE}", lens["reason"])
        self.assertNotIn("verdict: clean", verdict)

    def test_an_answer_holds_for_the_whole_page_and_not_for_the_patch(self):
        self.read(answer(80), answer(82))
        self.assertEqual(self.verdict()[0]["status"], "ran")
        git(self.repo, "checkout", "-q", "-b", "moved", self.base)
        change(self.repo, {"site/act.js": "document.body.hidden = true;\n"}, "hidden")
        self.target = f"range {git(self.repo, 'rev-parse', 'HEAD').strip()}..HEAD"
        change(self.repo, {STYLE: "h1 { color: navy; }\n"}, "navy")
        lens, verdict = self.verdict()
        self.assertIn("are not the ones taken", lens["reason"])
        self.assertNotIn("verdict: clean", verdict)

    def test_a_conflict_elsewhere_stops_no_review_of_a_staged_change(self):
        (self.repo / "tool.py").write_text("x = 1\n", encoding="utf-8")
        git(self.repo, "add", "tool.py")
        blob = git(self.repo, "rev-parse", f":{STYLE}").strip()
        subprocess.run(["git", "update-index", "--index-info"], cwd=self.repo, env=self.env, input=f"0 {'0' * 40}\t{STYLE}\n" + "".join(f"100644 {blob} {stage}\t{STYLE}\n" for stage in (1, 2, 3)), text=True, check=True)
        self.target = "staged"
        self.assertEqual(json.loads(self.call("plan", "--names", "--repo", str(self.repo), "--target", self.target).stdout)["files"], 1)

    def test_an_answer_ends_with_each_part_of_the_skill_that_made_it(self):
        def version() -> str:
            plan = json.loads(self.call("plan", "--names", "--repo", str(self.repo), "--target", self.target).stdout)
            return next(lens["version"] for lens in plan["lenses"] if lens["lens"] == "design")

        seen = [version()]
        for name in ("scripts/look/pages.py", "limits.json", "reader.md", "../kvb-code-review/scripts/review_scope.py"):
            with (self.program.parents[1] / name).open("a", encoding="utf-8") as part:
                part.write("\n")
            seen.append(version())
        self.assertEqual(len(set(seen)), len(seen))

    def test_a_change_without_a_page_has_no_such_lens(self):
        change(self.repo, {"notes.md": "# Notes\n"}, "notes")
        self.target = "range HEAD~1..HEAD"
        report = json.loads(self.ok("run", "--repo", str(self.repo), "--target", self.target))
        self.assertNotIn("design", report)
