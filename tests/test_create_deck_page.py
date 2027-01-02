from __future__ import annotations

import base64
import copy
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import unittest

from _deck_support import SKILL, DeckCase, module, sides

POLICY = re.compile(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">')


class TestOrigin(DeckCase):
    """Article 50 of the AI Act: the deck says by itself that an AI made it."""

    def first(self, page: str) -> dict[str, str]:
        return sides(page, self.content["slides"][0]["id"])

    def test_the_first_slide_and_the_foot_name_the_ai_in_both_languages(self):
        page, frame = self.page(), module("deck").framed()[0]
        foot = page.partition('<footer class="bar">')[2]
        for language, said in self.first(page).items():
            with self.subTest(language=language):
                self.assertIn(frame[language]["generated"], said)
                self.assertIn(frame[language]["generated"], foot)

    def test_a_person_who_checked_it_is_added_and_takes_nothing_away(self):
        self.content["checked"] = "Ada <Lovelace>"
        frame = module("deck").framed()[0]
        for language, said in self.first(self.page()).items():
            with self.subTest(language=language):
                self.assertIn(f"{frame[language]['generated']}, {frame[language]['checked']} Ada <Lovelace>", said)

    def test_the_line_cannot_be_emptied_or_replaced(self):
        for empty in ("", "  ", None, ["x"]):
            with self.subTest(empty=empty):
                self.content["checked"] = empty
                self.stopped("checked must be the name")
        self.content.pop("checked")
        for language in ("de", "en"):
            self.content[language]["note"] = "Made by hand"
        self.stopped("unknown key note")


class TestPolicy(DeckCase):
    def test_the_page_runs_only_the_style_and_the_script_the_program_wrote(self):
        slide = self.slide("change")
        texts = {"bars": [{"name": "Rest", "text": "x"}]}
        self.changed("change", bars=[{"start": [".quality/"]}], de={**slide["de"], **texts}, en={**slide["en"], **texts})
        page = self.page()
        [policy] = POLICY.findall(page)
        for tag, rule in (("style", "style-src"), ("script", "script-src")):
            with self.subTest(tag=tag):
                [inner] = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.DOTALL)
                digest = base64.b64encode(hashlib.sha256(inner.encode()).digest()).decode()
                self.assertIn(f"{rule} 'sha256-{digest}';", policy)
        self.assertNotRegex(policy, r"nonce|unsafe|https?:")
        drawn = re.sub(r"<(style|script)>.*?</\1>", "", page, flags=re.DOTALL)
        self.assertIn('<rect width="100.0%"', drawn)
        self.assertNotRegex(drawn, r"<[^>]*\s(?:style|on\w+)=")


class TestLostWords(DeckCase):
    def test_words_that_no_slide_would_show_stop_the_build(self):
        whole = copy.deepcopy(self.content)
        cases = (
            ("slide marks: say needs a picture", "marks", {}, {"say": "x"}),
            ("slide change: bars needs the bars", "change", {}, {"bars": [{"name": "x", "text": "x"}]}),
            ("slide problem: right needs a quiz", "problem", {"right": 1}, {}),
            ("9 answers are too many", "quiz-1", {}, {"quiz": {"answers": list("123456789"), "why": "x"}}),
        )
        for said, name, parts, words in cases:
            with self.subTest(said=said):
                self.content = copy.deepcopy(whole)
                self.changed(name, **parts)
                for language in ("de", "en"):
                    self.slide(name)[language].update(words)
                self.stopped(said)

    def test_a_value_of_another_kind_stops_with_its_file_and_field(self):
        whole = copy.deepcopy(self.content)
        code, day = {"path": ".quality/limits.yml", "parts": [["check_seconds", "check_seconds"]]}, datetime.date(2027, 1, 1)
        cases = (
            ("deck.yml, brand: must be a text", lambda: self.content.update(brand=2027)), ("deck.yml, home: must be a text", lambda: self.content.update(home=1)),
            ("deck.yml, de, title: must be a text", lambda: [self.content[language].update(title=day) for language in ("de", "en")]), ("deck.yml, de, about: must be a text", lambda: [self.content[language].update(about=1) for language in ("de", "en")]),
            ("deck.yml, slide change, code, mark 1: must be a text", lambda: self.changed("change", code={**code, "mark": [1500]})), ("deck.yml, slide change, code, parts 1 1: must be a text", lambda: self.changed("change", code={**code, "parts": [[1500, 1500]]})),
            ("deck.yml, slide problem, kind: must be a text", lambda: self.changed("problem", kind=1)), ("deck.yml, slide problem, numbered: must be true or false", lambda: self.changed("problem", numbered="no")),
            ("deck.yml, slide problem, de, note: must be a text", lambda: [self.slide("problem")[language].update(note=5) for language in ("de", "en")]), ("deck.yml, slide quiz-1: right must be the number", lambda: self.changed("quiz-1", right=True)),
            ("deck.yml, slide problem: unknown key", lambda: self.slide("problem").update({1: "x", "other": "x"})),
        )
        for said, change in cases:
            with self.subTest(said=said):
                self.content = copy.deepcopy(whole)
                change()
                self.stopped(said)

    def test_only_a_cell_of_a_table_may_be_empty(self):
        whole, asked = copy.deepcopy(self.content), self.slide("quiz-1")["de"]["quiz"]["answers"]
        cases = (("slide quiz-1, de, quiz, answers 1", "quiz-1", {"quiz": {"answers": ["", *asked[1:]], "why": "x"}}), ("slide quiz-1, de, quiz, why", "quiz-1", {"quiz": {"answers": asked, "why": ""}}),
                 ("slide problem, de, points 1", "problem", {"points": [""]}), ("slide problem, de, lead", "problem", {"lead": ""}))
        for place, name, words in cases:
            with self.subTest(place=place):
                self.content = copy.deepcopy(whole)
                for language in ("de", "en"):
                    self.slide(name)[language].update(words)
                self.stopped(f"{place}: must not be empty")
        self.content = copy.deepcopy(whole)
        for language in ("de", "en"):
            self.slide("problem")[language]["table"] = {"head": ["", "x"], "rows": [["y", ""]]}
        self.assertIn("<td>y</td><td></td>", self.page())

    def test_a_sign_that_moves_the_terminal_is_not_printed(self):
        slide = self.slide("change")
        self.changed("change", code={**slide["code"], "path": "\x1b[2Jfine\ndeck: built", "parts": []})
        self.assertNotIn("\x1b", self.stopped("\ufffd[2Jfine\ufffddeck: built"))

    def test_a_word_of_the_glossary_in_an_address_stops(self):
        words = module("comic.text").Words("en", [{"word": "pull", "meaning": "x"}], {}, str)
        for raw in ("[here](https://example.org/{{pull}})", "{{pull|[here](https://example.org/}}x)"):
            with self.subTest(raw=raw), self.assertRaisesRegex(module("comic.content").Stop, "holds no word of the glossary"):
                words.text(raw)

    def test_an_excerpt_without_a_part_stops_with_one_line(self):
        self.changed("change", code={"path": ".quality/limits.yml", "parts": []})
        self.stopped("slide change", ".quality/limits.yml")


class TestMessages(DeckCase):
    """Why no deck is built, told without a text that may be sign-in data."""

    VALUE = "hunter" + "22"

    def test_a_file_that_is_no_yaml_is_named_with_its_line_and_without_its_text(self):
        content, path = module("comic.content"), self.root / "deck.yml"
        for text in (f"password: [{self.VALUE}}}\n", f"b: *{self.VALUE}\n", f"b: !{self.VALUE} x\n", f'b: "{self.VALUE}\\q"\n', f"b: !!int {self.VALUE}\n", f"b: !!bool {self.VALUE}\n", f"b: {self.VALUE}\x07\n", f"b: {self.VALUE}\xff"):
            with self.subTest(text=text):
                path.write_bytes(f"a: 1\n{text}".encode("latin-1"))
                with self.assertRaisesRegex(content.Stop, r"^deck\.yml, line 2: ") as stopped:
                    content.read(path)
                self.assertNotIn(self.VALUE, str(stopped.exception))

    def test_a_date_that_does_not_exist_is_named_as_one_with_its_line(self):
        content, path = module("comic.content"), self.root / "deck.yml"
        for day in ("2027-02-30", "2027-13-45"):
            path.write_text(f"a: 1\nb: {day}\n", encoding="utf-8")
            with self.subTest(day=day), self.assertRaisesRegex(content.Stop, r"^deck\.yml, line 2: .*\bdate\b") as stopped:
                content.read(path)
            self.assertNotIn(day, str(stopped.exception))

    def test_an_address_that_is_refused_is_not_printed(self):
        words = module("comic.text").Words("en", [], {}, str)
        for url, named in ((f"http://me:{self.VALUE}@example.org/", "not to http:"), ("javascript:alert(1)", "not to javascript:"), (f"{self.VALUE}:x@example.org", "begins another way"), (f"{self.VALUE}/{{{{x}}}}", "holds no word of the glossary")):
            with self.subTest(named=named), self.assertRaisesRegex(module("comic.content").Stop, named) as stopped:
                words.text(f"[x]({url})")
            self.assertNotRegex(str(stopped.exception), f"{self.VALUE}|alert|example")

    def test_a_refused_address_in_the_glossary_is_named_by_its_word(self):
        for language in ("de", "en"):
            self.content[language]["glossary"].append({"word": "odd", "meaning": "[x](http://example.org)"})
        self.stopped("the glossary, odd: a link goes to")

    def test_sign_in_data_a_message_would_quote_is_found_first(self):
        self.changed("change", code={"path": ".quality/limits.yml", "parts": [[f"password: {self.VALUE}", "x"]]})
        self.assertNotIn(self.VALUE, self.stopped("slide change holds private data: line", "a password"))

    def test_sign_in_data_is_found_before_the_content_is_checked(self):
        whole, said = copy.deepcopy(self.content), f"password={self.VALUE}"
        cases = (("slide change", lambda: self.changed("change", code={"path": said, "parts": []})), ("slide problem", lambda: self.changed("problem", **{said: "x"})), ("the deck", lambda: self.content.update({said: "x"})),
                 ("slide problem", lambda: self.slide("problem")["de"].update({said: "x"})), ("slide number 1", lambda: self.content["slides"][0].update(id=said)), ("the deck", lambda: self.content.update(slides={said: "x"})),
                 ("slide start", lambda: [self.changed("start", **{said: "x"}), self.content["slides"].append({"id": "start"})]))
        for place, plant in cases:
            with self.subTest(place=place):
                self.content = copy.deepcopy(whole)
                plant()
                self.assertNotIn(self.VALUE, self.stopped(f"{place} holds private data", "a password"))


class TestAddress(DeckCase):
    def test_a_file_is_linked_by_its_whole_name(self):
        options = self.recorded()
        with (self.root / "record" / "change.diff").open("a", encoding="utf-8") as change:
            change.write("".join(f"diff --git a/{name} b/{name}\n@@ -0,0 +1 @@\n+one line\n" for name in ("docs/a b?c#d%.txt", "docs/q?.txt")))
        self.changed("alone", code={"path": "docs/a b?c#d%.txt", "parts": [["one", "line"]]})
        self.slide("problem")["en"]["note"] = "[x](code:docs/q?.txt) [y](code:docs/q?.txt#one line)"
        page = self.page(*options)
        for name in ("docs/a%20b%3Fc%23d%25.txt#L1-L1", "docs/q%3F.txt", "docs/q%3F.txt#L1"):
            self.assertIn(f'/blob/60bb6aca2e5e48404daed9fb8e9860a8c59b71f0/{name}"', page)


class TestRuns(unittest.TestCase):
    @unittest.skipUnless(shutil.which("jq"), "jq missing")
    def test_each_run_github_lists_brings_what_tells_the_newest_one(self):
        home = {"full_name": "some/project"}
        run = {"id": 7, "name": "Test", "event": "push", "head_branch": "main", "path": ".github/workflows/test.yml", "status": "completed", "conclusion": "success", "html_url": "https://github.com/x", "run_started_at": "2026-12-01", "head_sha": "a", "repository": home, "head_repository": home}
        record = module("comic.record")
        told = json.loads(subprocess.run(["jq", "-c", record.RUNS], input=json.dumps({"workflow_runs": [run]}), capture_output=True, text=True, check=True, timeout=60).stdout)
        self.assertEqual((told["id"], told["started"], record.own(told, "some/project", "a")), (7, "2026-12-01", True))


class TestBroughtAlong(unittest.TestCase):
    def test_every_content_file_of_the_skill_is_a_whole_deck(self):
        content = module("comic.content")
        found = [path for path in sorted((SKILL / "content").glob("*.yml")) if path.name != "frame.yml"]
        self.assertTrue(found)
        for path in found:
            with self.subTest(path=path.name):
                self.assertTrue(content.load(content.read(path), path)["slides"])


if __name__ == "__main__":
    unittest.main()
