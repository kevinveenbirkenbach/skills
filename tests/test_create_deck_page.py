from __future__ import annotations

import base64
import copy
import datetime
import hashlib
import re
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


class TestBroughtAlong(unittest.TestCase):
    def test_every_content_file_of_the_skill_is_a_whole_deck(self):
        content = module("comic.content")
        found = [path for path in sorted((SKILL / "content").glob("*.yml")) if path.name != "frame.yml"]
        self.assertTrue(found)
        for path in found:
            with self.subTest(path=path.name):
                self.assertTrue(content.load(path)["slides"])


if __name__ == "__main__":
    unittest.main()
