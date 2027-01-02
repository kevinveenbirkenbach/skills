"""Requirement 505: a deck explains a pull request with real lines and measured marks."""

from __future__ import annotations

import copy
import hashlib
import html
import json
import os
import re
import time
import unittest
from pathlib import Path

from _deck_support import CONTENT, RECORD, SIDE, SLIDE, DeckCase, module, shown, sides
from review_support import GIT_ENV, STORE, change, git, stored_stamp
from stubs import stub

PICTURES = module("comic.pictures")
BLOCK = "Metrics:\n🎯 Fix: 93 %\n💥 Break: 2 %\n💸 Tokens: –\n⏱️ Velocity: 80 %\n🛡️ Security: 100 %\n🏛️ Architecture: 97 %\n✨ UX: 88 %\n🔌 Autonomy: 71 %\n🏆 Score: 91\n\n🚦 Gate: ⚠️ ask: architecture 97 % < 100"
TITLE = re.compile(r"<h[12]>(.*?)</h[12]>", re.DOTALL)


class TestExcerpt(DeckCase):
    def test_the_lines_of_an_excerpt_carry_their_number_and_lead_to_the_commit(self):
        page = self.page()
        self.assertIn('<span class="line hit"><i>1</i>check_seconds: <span class="number">1500</span></span>', page)
        self.assertIn("https://github.com/kevinveenbirkenbach/skills/blob/60bb6aca2e5e48404daed9fb8e9860a8c59b71f0/.quality/limits.yml#L1-L1", page)

    def test_a_line_the_diff_does_not_hold_stops_the_build_and_is_named(self):
        for parts, mark in (([["check_seconds: 9999", "check_seconds"]], []), ([["check_seconds", "never written"]], []), ([["check_seconds", "check_seconds"]], ["1600"])):
            wrong = mark[0] if mark else next(text for text in parts[0] if text != "check_seconds")
            with self.subTest(wrong=wrong):
                self.changed("change", code={"path": ".quality/limits.yml", "parts": parts, "mark": mark})
                self.stopped("slide change", ".quality/limits.yml", wrong)

    def test_a_file_the_change_does_not_touch_stops_the_build(self):
        self.changed("change", code={"path": "README.md", "parts": [["a", "a"]]})
        self.stopped("slide change", "README.md")

    def test_an_excerpt_over_a_gap_between_two_hunks_stops_the_build(self):
        record = self.root / "record"
        record.mkdir()
        (record / "pull.json").write_bytes((RECORD / "pull.json").read_bytes())
        (record / "change.diff").write_text(
            "diff --git a/.quality/limits.yml b/.quality/limits.yml\n--- a/.quality/limits.yml\n+++ b/.quality/limits.yml\n"
            "@@ -1,2 +1,2 @@\n-check_seconds: 600\n+check_seconds: 1500\n near\n@@ -40 +40,2 @@\n far\n+--- a dash line\n", encoding="utf-8")
        self.changed("change", code={"path": ".quality/limits.yml", "parts": [["near", "far"]]})
        self.stopped("has a gap", options=("--record", str(record)))
        self.changed("change", code={"path": ".quality/limits.yml", "parts": [["check_seconds: 1500", "near"], ["far", "a dash line"]]})
        page = self.page("--record", str(record))
        self.assertEqual(re.findall(r'<span class="line"><i>(\d+)</i>', SLIDE.findall(page)[2][1])[:4], ["1", "2", "40", "41"])

    def test_a_file_whose_folder_looks_like_a_header_stays_its_own_file(self):
        diff = module("comic.diff")
        true = 'diff --git a/x/limits.yml b/x/limits.yml\n@@ -0,0 +1 @@\n+real\n'
        found = diff.Diff(f"{true}diff --git a/z b/x/limits.yml b/z b/x/limits.yml\n@@ -0,0 +1 @@\n+forged\n")
        self.assertEqual({path: [line.text for line in lines] for path, lines in found.files.items()}, {"x/limits.yml": ["real"], "z b/x/limits.yml": ["forged"]})
        self.assertEqual(diff.named(r'"a/\303\251 \"x\".txt" "b/\303\251 \"x\".txt"'), 'é "x".txt')
        self.assertEqual([diff.named(rf'"a/\{byte}.py" "b/\{byte}.py"') for byte in ("377", "376")], ["\\xff.py", "\\xfe.py"])
        with self.assertRaisesRegex(module("comic.content").Stop, "two paths"):
            diff.named("a/one b/two")

    def test_a_file_that_became_a_link_keeps_both_halves_of_its_change(self):
        found = module("comic.diff").Diff("diff --git a/x b/x\n@@ -1,2 +0,0 @@\n-one\n-two\ndiff --git a/x b/x\n@@ -0,0 +1 @@\n+y\n")
        self.assertEqual((found.removed, found.added, [line.text for line in found.files["x"]]), ({"x": 2}, {"x": 1}, ["y"]))

    def test_an_empty_line_without_its_blank_still_counts(self):
        found = module("comic.diff").Diff("diff --git a/a b/a\n@@ -1,3 +1,4 @@\n one\n\n two\n+three\ndiff --git a/b b/b\n@@ -0,0 +1 @@\n+other\n")
        self.assertEqual({path: [tuple(line) for line in lines] for path, lines in found.files.items()}, {"a": [(1, "one"), (2, ""), (3, "two"), (4, "three")], "b": [(1, "other")]})

    def test_a_group_of_files_left_out_of_the_bars_is_named(self):
        texts = {"bars": [{"name": "Rest", "text": "x"}]}
        slide = self.slide("change")
        self.changed("change", bars=[{"start": ["docs/"]}], de={**slide["de"], **texts}, en={**slide["en"], **texts})
        self.stopped(".quality/limits.yml", "no group")


class TestLanguages(DeckCase):
    def test_both_languages_have_the_same_slides(self):
        page = self.page()
        found = [(name, [language for language, _ in SIDE.findall(part)]) for name, part in SLIDE.findall(page)]
        self.assertEqual(found, [(slide["id"], ["de", "en"]) for slide in self.content["slides"]])

    def test_a_missing_translation_stops_the_build_and_names_its_place(self):
        slide = self.slide("problem")
        whole = slide["en"]
        broken = {
            "no translation for en": None,
            "note is missing in en": {key: value for key, value in whole.items() if key != "note"},
            "points: 3 entries in de and 2 in en": {**whole, "points": whole["points"][:2]},
            "title: no text in en": {**whole, "title": " "},
        }
        for said, side in broken.items():
            with self.subTest(said=said):
                slide["en"] = side
                self.stopped("slide problem", said)

    def test_a_part_every_deck_needs_is_named_when_it_is_missing(self):
        whole = copy.deepcopy(self.content)
        for name, lose in (("home is missing", lambda: self.content.pop("home")), ("about is missing", lambda: [self.content[language].pop("about") for language in ("de", "en")]),
                           ("slide change: bars is missing", lambda: self.changed("change", bars=[{"start": [".quality/"]}])),
                           ("slide quiz-1, de, quiz: why is missing", lambda: [self.slide("quiz-1")[language]["quiz"].pop("why") for language in ("de", "en")])):
            with self.subTest(name=name):
                self.content = copy.deepcopy(whole)
                lose()
                self.stopped(name)

    def test_a_key_nobody_knows_stops_the_build(self):
        self.changed("problem", heading="x")
        self.stopped("slide problem", "heading")

    def test_a_part_built_another_way_stops_instead_of_losing_its_text(self):
        whole = copy.deepcopy(self.content)
        for said, name, parts in (("slide problem, de: unknown key pionts", "problem", {"pionts": ["x"]}), ("slide problem, de, points: must be a list", "problem", {"points": "one text"}),
                                  ("slide quiz-1, de, quiz: must be a mapping", "quiz-1", {"quiz": "x"}), ("slide problem, de, title: must not be empty", "problem", {"title": ""}), ("slide problem, de, lead: must be a text", "problem", {"lead": []})):
            with self.subTest(said=said):
                self.content = copy.deepcopy(whole)
                for language in ("de", "en"):
                    self.slide(name)[language].update(parts)
                self.stopped(said)
        for said, parts in (("slide change, code: must be a mapping", {"code": "x"}), ("bars 1, start: must be a list", {"bars": [{"start": ".docs/"}]}), ("first and its last text", {"code": {"path": ".quality/limits.yml", "parts": [["one"]]}})):
            with self.subTest(said=said):
                self.content = copy.deepcopy(whole)
                self.changed("change", **parts)
                self.stopped(said)

    def test_a_refused_build_leaves_no_older_deck(self):
        self.page()
        self.changed("problem", heading="x")
        self.stopped("heading")

    def test_a_word_of_the_glossary_may_hold_any_sign(self):
        for language in ("de", "en"):
            self.content[language]["glossary"].append({"word": "Q&A", "meaning": "x"})
            self.slide("problem")[language]["note"] = "{{Q&A}}"
        self.assertIn(">Q&amp;A</button>", self.page())

    def test_the_program_holds_no_words_of_a_deck(self):
        page, words = self.page(), json.dumps(self.content, ensure_ascii=False)
        self.content["de"]["title"] = self.content["en"]["title"] = "Another deck"
        for slide in self.content["slides"]:
            for language in ("de", "en"):
                slide[language]["title"] = f"{slide['id']} {language}"
        other = self.page()
        self.assertEqual([shown(title) for title in TITLE.findall("".join(part for _, part in SLIDE.findall(other)))], [f"{slide['id']} {language}" for slide in self.content["slides"] for language in ("de", "en")])
        self.assertNotIn(json.loads(words)["en"]["title"], other)
        self.assertIn(json.loads(words)["en"]["title"], page)


class TestMarks(DeckCase):
    def test_a_mark_reads_as_measured_and_a_missing_one_says_so(self):
        found = sides(self.page(), "marks")
        for text in ("Fix Does it do what it should? 97 %", "Tokens Does the AI work cost more afterwards? not measured", "Architecture Is it built well? not measured", "Score 96 🔌 Autonomy not measured"):
            self.assertIn(text, found["en"])
        frame = module("deck").framed()[0]
        self.assertIn(f"Autonomy {frame['de']['unmeasured']}", found["de"])

    def test_the_light_takes_the_worst_of_gate_review_and_runs(self):
        green, red, going, stopped, skipped = ({"name": "Test", "state": state, "url": "https://github.com/x"} for state in ("green", "red", "yellow", "stopped", "skipped"))
        commits = json.loads((RECORD / "pull.json").read_text(encoding="utf-8"))["commits"]
        refused = [{"sha": "b" * 40, "marks": {"gate": "⛔ fix 80 % < 90"}}]
        cases = (
            ("green", commits, "clean", [green]), ("red", commits, "clean", [green, red]), ("red", commits, "blocked", [green]),
            ("green", [*commits, *refused], "clean", [green]), ("red", [{**commits[0], "marks": refused[0]["marks"]}], "clean", [green]), ("yellow", commits, "waived", [green]), ("yellow", commits, None, [going]), ("yellow", commits, "clean", [green, stopped]), ("green", commits, "clean", [green, skipped]), ("dark", [], "clean", [green]),
            ("yellow", [{**commits[0], "marks": {"gate": "⏳ waiting"}}], "clean", [green]), ("dark", commits, None, []), ("dark", commits, None, [skipped]),
            ("dark", [{**commits[0], "sha": "a" * 40}], "clean", [green]), ("green", commits, "clean", []), ("yellow", commits, None, [green]),
        )
        for state, given, review, runs in cases:
            with self.subTest(state=state, review=review):
                page = self.page(*self.recorded(commits=given, review=review, runs=runs))
                self.assertEqual(re.findall(r'<div class="light (\w+)">', page), [state] * 2)

    def test_green_runs_alone_say_that_nobody_reviewed_the_change(self):
        frame = module("deck").framed()[0]
        for review, state in ((None, "unreviewed"), ("clean", "green")):
            page = self.page(*self.recorded(review=review))
            for language in ("de", "en"):
                with self.subTest(review=review, language=language):
                    self.assertIn(frame[language]["light"][state], sides(page, "marks")[language])

    def test_the_head_never_borrows_the_marks_of_an_earlier_commit(self):
        commits = json.loads((RECORD / "pull.json").read_text(encoding="utf-8"))["commits"]
        found = sides(self.page(*self.recorded(commits=[{**commits[0], "sha": "a" * 40}])), "marks")["en"]
        self.assertIn("Score not measured", found)
        self.assertIn("60bb6ac (now) aaaaaaa (before)", found)
        self.assertIn("Fix Does it do what it should? not measured 97 %", found)

    def test_a_value_from_a_commit_stays_text(self):
        commits = json.loads((RECORD / "pull.json").read_text(encoding="utf-8"))["commits"]
        value = "97 % [x](https://example.org/y) {{z}} %z% **b**"
        commits[0]["marks"]["fix"] = value
        self.assertIn(value, sides(self.page(*self.recorded(commits=commits)), "marks")["en"].replace("\u00a0", " "))

    def test_the_autonomy_is_read_as_its_own_program_prints_it(self):
        found = module("comic.marks").marks_of(f"feat: x\n\n{BLOCK.replace('🔌 Autonomy: 71 %', '🧹 Other: 1')}\n\n🔌 autonomy 64 % (build degraded)")
        self.assertEqual(found["autonomy"], "64 %")
        started = time.process_time()
        self.assertNotIn("autonomy", module("comic.marks").marks_of(f"feat: x{chr(10) * 60_000}{BLOCK.replace('🔌 Autonomy: 71 %', '🧹 Other: 1')}"))
        self.assertLess(time.process_time() - started, 2)

    def test_an_end_of_a_run_nobody_knows_stops_instead_of_guessing_a_light(self):
        marks = module("comic.marks")
        self.assertEqual([marks.run_state("completed", end) for end in ("success", "cancelled", "skipped")], ["green", "stopped", "skipped"])
        self.assertEqual(marks.run_state("in_progress", None), "yellow")
        with self.assertRaisesRegex(module("comic.content").Stop, "ended with melted"):
            marks.run_state("completed", "melted")

    def test_a_deck_without_a_pull_request_has_no_marks_to_show(self):
        self.stopped("slide start", "%added%", bare=True)
        self.content["slides"] = [slide for slide in self.content["slides"] if slide["id"] in ("marks", "quiz-1", "quiz-2", "quiz-3")]
        self.stopped("slide marks", "need a pull request", bare=True)


class TestPullRequest(DeckCase):
    """From a number to a deck: a clone, its commits, its stamp and a stand-in for GitHub."""

    def setUp(self):
        super().setUp()
        self.repo, self.answers = self.root / "repo", self.root / "answers"
        self.answers.mkdir()
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "remote", "add", "origin", "https://github.com/some/project.git")
        change(self.repo, {"README.md": "x\n"}, "base")
        base = git(self.repo, "rev-parse", "HEAD").strip()
        change(self.repo, {"other.txt": "y\n"}, "without a block")
        change(self.repo, {".quality/limits.yml": "check_seconds: 1500\n", "other.txt": "z\n"}, f"feat: limits\n\n{BLOCK}")
        self.head = git(self.repo, "rev-parse", "HEAD").strip()
        pull = {"html_url": "https://github.com/some/project/pull/7", "base": {"sha": base, "repo": {"full_name": "some/project"}}, "head": {"sha": self.head}}
        (self.answers / "repos-some-project-pulls-7").write_text(json.dumps(pull), encoding="utf-8")
        self.ran((2, "success", "test.yml", "main"), (1, "failure", "test.yml", "main"))
        stub("deck/gh.py", self.root / "bin" / "gh")
        self.env = {**os.environ, **GIT_ENV, "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}", "DECK_GH": str(self.answers), "HOME": str(self.root), "AGENTS_COUNCIL_ROOT": str(self.root / "council")}

    def ran(self, *runs: tuple[int, str, str, str], **odd: str) -> None:
        """Args:
            runs: per run on the head its number, its end, the file of its
                workflow and its branch; a higher number is newer, and all
                are named Test.
            odd: what each of them says instead.
        """
        own = {"name": "Test", "status": "completed", "event": "push", "commit": self.head, "home": "some/project", "source": "some/project"}
        rows = [{**own, "id": number, "conclusion": end, "url": f"https://github.com/some/project/actions/runs/{number}", "started": f"2026-12-0{number}", "file": f".github/workflows/{file}", "branch": branch, **odd} for number, end, file, branch in runs]
        (self.answers / f"repos-some-project-actions-runs-head-sha-{self.head}-per-page-100-page-1").write_text("".join(json.dumps(run) + "\n" for run in rows), encoding="utf-8")

    def deck(self) -> tuple[str, dict]:
        done = self.build("--pull", "7", "--repo", str(self.repo), env=self.env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return (self.out / "deck.html").read_text(encoding="utf-8"), json.loads((self.out / "record" / "pull.json").read_text(encoding="utf-8"))

    def test_one_command_makes_a_deck_from_the_number(self):
        page, facts = self.deck()
        found = sides(page, "marks")["en"]
        for text in (self.head[:7], "Fix Does it do what it should? 93 %", "Velocity Is it slower afterwards? 80 %", "Architecture Is it built well? 97 %", "Design (UX) Can people use it? 88 %", "Tokens Does the AI work cost more afterwards? not measured", "Score 91 🔌 Autonomy 71 %"):
            self.assertIn(text, found)
        self.assertEqual(re.findall(r'<div class="light (\w+)">', page), ["yellow"] * 2)
        self.assertEqual([commit["sha"] for commit in facts["commits"]], [self.head])
        self.assertIn("2 new line in 2 file", sides(page, "start")["en"])

    def test_the_newest_run_of_a_workflow_counts_and_a_missing_review_says_so(self):
        found = sides(self.deck()[0], "checks")["en"]
        self.assertIn("Test ✅ passed", found)
        self.assertNotIn("failed", found)
        self.assertIn("Review of the change not measured", found)

    def test_of_two_runs_that_started_in_the_same_second_the_later_one_counts(self):
        for rows in (((2, "failure", "test.yml", "main"), (1, "success", "test.yml", "main")), ((1, "success", "test.yml", "main"), (2, "failure", "test.yml", "main"))):
            with self.subTest(rows=rows):
                self.ran(*rows, started="2026-12-01")
                self.assertEqual([run["state"] for run in self.deck()[1]["runs"]], ["red"])

    def test_a_green_run_never_hides_a_red_one_of_another_workflow_with_its_name(self):
        self.ran((3, "success", "test.yml", "v1"), (2, "success", "other.yml", "main"), (1, "failure", "test.yml", "main"))
        page = self.deck()[0]
        found = sides(page, "checks")["en"]
        self.assertIn("Test (push, main, .github/workflows/test.yml) ❌ failed", found)
        for name in ("Test (push, main, .github/workflows/other.yml)", "Test (push, v1, .github/workflows/test.yml)"):
            self.assertIn(f"{name} ✅ passed", found)
        self.assertEqual(re.findall(r'<div class="light (\w+)">', page), ["red"] * 2)

    def test_a_run_counts_only_for_a_workflow_of_the_repository_on_the_head(self):
        for odd in ({"source": "fork/project"}, {"home": "other/project"}, {"commit": "a" * 40}, {"file": "dynamic/x.yml"}):
            with self.subTest(odd=odd):
                self.ran((1, "success", "test.yml", "main"), **odd)
                self.assertEqual(self.deck()[1]["runs"], [])
        self.ran((1, "success", "test.yml", "main"))
        self.assertEqual([run["state"] for run in self.deck()[1]["runs"]], ["green"])

    def test_a_refused_deck_keeps_nothing_of_the_diff_not_even_from_an_earlier_build(self):
        self.deck()
        self.assertTrue((self.out / "record" / "change.diff").is_file())
        self.slide("problem")["en"]["note"] = "password: " + "hunter" + "22"
        done = self.build("--pull", "7", "--repo", str(self.repo), env=self.env)
        self.assertEqual(done.returncode, 1)
        self.assertIn("private data", done.stderr)
        self.assertEqual([path for path in self.out.rglob("*") if path.is_file()], [])

    def test_a_line_end_inside_a_line_forges_no_other_file(self):
        forged = "x\rdiff --git a/.quality/limits.yml b/.quality/limits.yml\r@@ -0,0 +1 @@\r+check_seconds: 9\r"
        pull = json.loads((self.answers / "repos-some-project-pulls-7").read_text(encoding="utf-8"))
        (self.repo / "forged.txt").write_bytes(forged.encode())
        change(self.repo, {"z b/.quality/limits.yml": "check_seconds: 8\n"}, f"feat: more\n\n{BLOCK}")
        self.head = git(self.repo, "rev-parse", "HEAD").strip()
        (self.answers / "repos-some-project-pulls-7").write_text(json.dumps({**pull, "head": {"sha": self.head}}), encoding="utf-8")
        self.ran((1, "success", "test.yml", "main"))
        self.changed("alone", code={"path": "forged.txt", "parts": [["x", "x"]]})
        page = self.deck()[0]
        self.assertIn('check_seconds: <span class="number">1500</span>', page)
        self.assertIn("x\ufffddiff --git", page)
        self.assertIn("4 file", sides(page, "start")["en"])

    def test_a_stamp_without_a_verdict_stops_the_build(self):
        for broken, said in ((["broken"], "holds no JSON object"), ({"tier": "full"}, "stamp of the head has no verdict")):
            with self.subTest(said=said):
                stored_stamp(self.root, git(self.repo, "rev-parse", "HEAD^{tree}").strip(), broken)
                done = self.build("--pull", "7", "--repo", str(self.repo), env=self.env)
                self.assertEqual((done.returncode, len(done.stderr.splitlines())), (1, 1), done.stderr)
                self.assertIn(said, done.stderr)

    def test_the_review_reads_as_its_stamp(self):
        stored_stamp(self.root, git(self.repo, "rev-parse", "HEAD^{tree}").strip(), {"verdict": "blocked"})
        self.assertTrue((self.root / STORE).is_file())
        page, facts = self.deck()
        self.assertEqual(facts["review"], "blocked")
        self.assertIn("Review of the change ❌ blocked", sides(page, "checks")["en"])
        self.assertEqual(re.findall(r'<div class="light (\w+)">', page), ["red"] * 2)


class TestQuiz(DeckCase):
    def test_a_deck_asks_three_questions(self):
        self.content["slides"] = [slide for slide in self.content["slides"] if slide["id"] != "quiz-3"]
        self.stopped("3 questions, not 2")

    def test_the_right_answer_is_one_of_the_answers(self):
        self.changed("quiz-1", right=4)
        self.stopped("slide quiz-1", "right")

    def test_a_link_to_a_slide_that_does_not_exist_stops_the_build(self):
        self.slide("quiz-1")["en"]["quiz"]["why"] = "[back](#nowhere)"
        self.stopped("#nowhere")


class TestPictures(DeckCase):
    """Each picture is named by its role and proved by its sum; none of it is drawn or loaded."""

    def setUp(self):
        super().setUp()
        self.folder = self.root / "pictures"
        self.folder.mkdir()

    def named(self, kind: str, data: bytes) -> str:
        digest = hashlib.sha256(data).hexdigest()
        (self.folder / f"{digest}.{kind}").write_bytes(data)
        return digest

    def style(self, entry: dict, folder: Path | None) -> str:
        return PICTURES.styles({"cover": entry}, ["cover"], folder).get("cover", "")

    def test_without_a_folder_every_picture_is_a_plain_area(self):
        done = self.build()
        self.assertIn("no picture for cover,end,question,quiz", done.stdout)
        page = (self.out / "deck.html").read_text(encoding="utf-8")
        figures = [part for _, part in SLIDE.findall(page) if "<aside" in part]
        self.assertTrue(figures)
        self.assertTrue(all('<div class="panel plain"></div>' in part for part in figures))
        self.assertNotIn("<img", page)
        self.assertNotIn("data:image", page)

    def test_a_picture_is_taken_by_its_sum_and_refused_when_it_holds_something_else(self):
        digest = self.named("webp", b"a picture")
        self.assertIn("data:image/webp;base64,YSBwaWN0dXJl", self.style({"sum": digest}, self.folder))
        self.assertEqual(self.style({"sum": "0" * 64}, self.folder), "")
        (self.folder / f"{digest}.webp").write_bytes(b"another picture")
        with self.assertRaisesRegex(PICTURES.Stop, "does not have the sum"):
            self.style({"sum": digest}, self.folder)

    def test_a_moving_picture_brings_a_still_one_for_less_motion_and_print(self):
        moving, still = self.named("gif", b"GIF89a moving"), self.named("webp", b"still")
        with self.assertRaisesRegex(PICTURES.Stop, "needs a still one"):
            self.style({"sum": moving, "still": None}, self.folder)
        drawn = self.style({"sum": moving, "still": still}, self.folder)
        self.assertRegex(drawn, r"(?s)data:image/gif.*@media print, \(prefers-reduced-motion: reduce\).*data:image/webp")

    def test_a_picture_of_any_kind_that_moves_needs_a_still_one_that_does_not(self):
        size, still = (28).to_bytes(4, "big"), self.named("webp", b"RIFF\0\0\0\0WEBPVP8X\x0a\0\0\0\x10")
        for kind, moving, calm in (("webp", b"RIFF\0\0\0\0WEBPVP8X\x0a\0\0\0\x12", b"RIFF\0\0\0\0WEBPVP8 acTL avis"), ("png", b"\x89PNG\r\n\x1a\n\0\0\0\x08acTL\0IDAT", b"\x89PNG\r\n\x1a\n\0\0\0\x08IDATacTL"),
                                   ("avif", size + b"ftypavis\0\0\0\0avifmif1miaf", size + b"ftypavif\0\0\0\0avifmif1miaf avis")):
            with self.subTest(kind=kind):
                digest = self.named(kind, moving)
                self.assertNotIn("@media", self.style({"sum": self.named(kind, calm)}, self.folder))
                self.assertIn("prefers-reduced-motion: reduce", self.style({"sum": digest, "still": still}, self.folder))
                for lacking in (None, digest):
                    with self.assertRaisesRegex(PICTURES.Stop, "needs a still one"):
                        self.style({"sum": digest, "still": lacking}, self.folder)

    def test_every_picture_says_in_it_and_in_the_file_that_an_ai_made_it(self):
        deck_page = module("comic.page")
        frame = module("deck").framed()[0]
        content = module("comic.content").load(self.content, CONTENT)
        drawn = {role: f".picture-{role} {{}}" for role in ("cover", "question", "quiz", "end")}
        page = deck_page.Deck(content, frame, drawn, module("comic.record").read(RECORD)).page()
        panels = re.findall(r'<div class="panel picture-\w+"(.*?)</aside>', page, re.DOTALL)
        self.assertEqual(len(panels), sum("picture" in slide for slide in content["slides"]))
        for panel in panels:
            self.assertIn('data-digital-source-type="https://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"', panel)
            self.assertIn("AI-generated picture", panel)


class TestNothingPrivate(DeckCase):
    def test_a_deck_with_planted_sign_in_data_is_refused_without_its_value(self):
        planted = {"a token": "ghp_" + "a1B2" * 9, "a password": "password: " + "hunter" + "22", "a login in an address": "https://me:" + "secret1" + "@example.org", "a mail address": "some.body" + "@example.org"}
        for kind, value in planted.items():
            with self.subTest(kind=kind):
                self.slide("problem")["en"]["note"] = f"see {value}"
                self.assertNotIn(value, self.stopped("private data", kind))

    def test_sign_in_data_is_found_behind_marks_in_code_and_in_a_record(self):
        value = "hunter" + "22"
        for note in (f"password: `{value}`", f"password: **{value}**", f'password: "{value}"'):
            with self.subTest(note=note):
                self.slide("problem")["en"]["note"] = note
                self.assertNotIn(value, self.stopped("slide problem holds private data"))
        for language in ("de", "en"):
            self.content[language]["glossary"].append({"word": "diff", "meaning": "x"})
        for note in (f"pass**word**: {value}", f"password: [{value}](https://example.org)", f"[password](https://example.org): {value}", f"password: {{{{diff|{value}}}}}", f"password:\n{value}"):
            with self.subTest(note=note):
                for language in ("de", "en"):
                    self.slide("problem")[language]["note"] = note
                self.assertNotIn(value, self.stopped("slide problem holds private data"))
        self.slide("problem")["en"]["note"] = self.slide("problem")["de"]["note"] = "x"
        record = self.root / "record"
        record.mkdir()
        facts = json.loads((RECORD / "pull.json").read_text(encoding="utf-8"))
        (record / "pull.json").write_text(json.dumps(facts), encoding="utf-8")
        (record / "change.diff").write_text(f'diff --git a/.quality/limits.yml b/.quality/limits.yml\n@@ -0,0 +1 @@\n+check_seconds: 1500 # password = "{value}"\n', encoding="utf-8")
        self.assertNotIn(value, self.stopped("slide change holds private data", options=("--record", str(record))))
        (record / "change.diff").write_bytes((RECORD / "change.diff").read_bytes())
        facts["commits"][0]["marks"]["fix"] = f'password: "{value}"'
        (record / "pull.json").write_text(json.dumps(facts), encoding="utf-8")
        self.assertNotIn(value, self.stopped("the record holds private data", options=("--record", str(record))))

    def test_a_link_runs_nothing(self):
        for url in ("javascript:alert(1)", "data:text/html,x", "http://example.org"):
            with self.subTest(url=url):
                self.slide("problem")["en"]["note"] = f"[x]({url})"
                self.stopped("slide problem", "a link goes to")

    def test_the_address_behind_the_brand_is_a_link_like_any_other(self):
        self.content["home"] = "javascript:alert(1)"
        self.stopped("deck.yml, home: must be an https:// address")

    def test_a_mark_and_the_name_of_a_run_stay_text(self):
        said = "<b>[x](https://example.org/y) {{z}} z"
        [commit] = json.loads((RECORD / "pull.json").read_text(encoding="utf-8"))["commits"]
        runs = [{"name": said, "state": "green", "url": "https://github.com/x"}]
        page = self.page(*self.recorded(runs=runs, commits=[{**commit, "marks": {**commit["marks"], "fix": said, "score": said}}]))
        for told in (f'<a href="https://github.com/x" target="_blank" rel="noopener">{html.escape(said)}</a>', f"<td>{html.escape(said)}</td>", f"<b>{html.escape(said)}</b>"):
            self.assertIn(told, page)

    def test_text_is_never_markup(self):
        self.slide("problem")["en"]["note"] = "<script>x</script>"
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", self.page())


class TestExamples(DeckCase):
    def test_the_values_of_a_recorded_pull_request_read_as_they_did(self):
        kept = json.loads((RECORD / "slides.json").read_text(encoding="utf-8"))
        for language in ("de", "en"):
            self.slide("start")[language]["lead"] = "; ".join(f"%{name}%" for name in kept["start"])
        page, frame = self.page(), module("deck").framed()[0]["en"]
        names = {key: label if key in ("score", "autonomy") else f"{label} {question}" for key, (label, question) in frame["metrics"].items()}
        told = {
            "start": ["; ".join(kept["start"].values())],
            "marks": [frame["light"][kept["light"]], *(f"{names[key]} {frame['unmeasured'] if value is None else value}" for key, value in kept["marks"].items())],
            "checks": [f"{frame['review']} {frame['unmeasured']}", *(f"{name} {frame['runs'][state]}" for name, state in kept["runs"].items())],
        }
        for name, values in told.items():
            for value in values:
                with self.subTest(slide=name, value=value):
                    self.assertIn(value, sides(page, name)["en"])


if __name__ == "__main__":
    unittest.main()
