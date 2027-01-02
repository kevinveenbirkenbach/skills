"""Requirement 505: a deck in the browser, wide and narrow, by keyboard, in both languages."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from _deck_support import DeckCase, module
from _page_kit import PageCase, probe
from hub_e2e_browser import needs_chromium

SIZES = ((390, 844), (1920, 1080))
SEEN, CONTRAST = probe("deck_slide"), probe("deck_contrast")
LEAST = 4.5


@needs_chromium
class TestDeckInTheBrowser(DeckCase, PageCase):
    def setUp(self):
        super().setUp()
        self.page()
        self.url = (self.out / "deck.html").as_uri()
        self.ids = [slide["id"] for slide in self.content["slides"]]

    def look(self, size: tuple[int, int], *keys: str, **step: object) -> dict:
        return {"width": size[0], "height": size[1], "keys": list(keys), "probe": SEEN, **step}

    def whole(self, seen: list[dict]) -> None:
        for slide in seen:
            self.assertEqual((slide["sideways"], slide["outside"], slide["covered"], slide["narrow"], slide["apart"], slide["asked"]), (False, 0, False, 0, 0, []), slide)

    def test_a_deck_is_walked_by_keyboard_wide_and_narrow_in_both_languages(self):
        for size in SIZES:
            with self.subTest(size=size):
                there = [self.look(size, url=self.url), *[self.look(size, "ArrowRight") for _ in self.ids[1:]]]
                back = [self.look(size, "Enter", tabTo=".language"), *[self.look(size, "ArrowLeft") for _ in self.ids[1:]]]
                seen = self.walk([*there, *back])
                self.whole(seen)
                self.assertEqual([slide["id"] for slide in seen], [*self.ids, *reversed(self.ids)])
                halves = seen[:len(self.ids)], list(reversed(seen[len(self.ids):]))
                self.assertEqual({tuple({slide["language"] for slide in half}) for half in halves}, {("de",), ("en",)})
                for half in halves:
                    language = half[0]["language"]
                    self.assertEqual([slide["heading"] for slide in half], [[slide[language]["title"]] for slide in self.content["slides"]])
                    self.assertEqual(half[0]["title"], self.content[language]["title"])

    def test_the_quiz_answers_by_keyboard_and_explains_a_wrong_answer(self):
        slide = self.slide("quiz-1")
        wrong, right = (f'#quiz-1 [data-answer="{number}"]' for number in (1, slide["right"]))
        for size in SIZES:
            with self.subTest(size=size):
                before, missed, hit = self.walk([self.look(size, url=f"{self.url}#quiz-1"), self.look(size, "Enter", tabTo=wrong), self.look(size, "Space", tabTo=right)])
                self.whole([before, missed, hit])
                why = slide[before["language"]]["quiz"]["why"].split("[")[0].strip()
                self.assertEqual((before["id"], before["why"], before["status"]), ("quiz-1", [""], "status"))
                self.assertIn(why, missed["why"][0])
                self.assertIn(why, hit["why"][0])
                self.assertNotEqual(missed["why"], hit["why"])
                self.assertEqual(hit["id"], "quiz-1")

    def test_each_quiz_is_explained_on_paper_and_the_screen_keeps_its_answer(self):
        missed, paper, after = self.walk([self.look(SIZES[1], "Enter", url=f"{self.url}#quiz-1", tabTo='#quiz-1 [data-answer="1"]'), self.look(SIZES[1], paper=True, probe=probe("deck_print")), self.look(SIZES[1])])
        self.assertEqual((after["id"], after["why"]), ("quiz-1", missed["why"]))
        asked = [slide[missed["language"]]["quiz"]["why"].split("[")[0].strip() for slide in self.content["slides"] if slide["id"].startswith("quiz-")]
        self.assertEqual(len(paper), len(asked))
        for why, said in zip(asked, paper, strict=True):
            self.assertIn(why, said)

    def test_the_first_slide_names_the_ai_on_paper_in_both_languages(self):
        paper = {"paper": True, "probe": probe("deck_paper")}
        seen = self.walk([self.look(SIZES[1], url=self.url), self.look(SIZES[1], **paper), self.look(SIZES[1], "Enter", tabTo=".language"), self.look(SIZES[1], **paper)])
        frame = module("deck").framed()[0]
        for before, found in (seen[:2], seen[2:]):
            with self.subTest(language=before["language"]):
                self.assertEqual(found, {"slides": len(self.ids), "origin": [frame[before["language"]]["generated"]]})
        self.assertEqual({seen[0]["language"], seen[2]["language"]}, {"de", "en"})

    def test_a_key_turns_the_page_only_when_nothing_else_wants_it(self):
        marks = f"{self.url}#marks"
        steps = [
            self.look(SIZES[1], "End", url=self.url), self.look(SIZES[1], "Home"),
            self.look(SIZES[1], "ArrowRight", url=marks, tabTo=".slide.on .scroll"),
            self.look(SIZES[1], "Enter", "ArrowRight", url=f"{self.url}#quiz-1", tabTo="[popovertarget=index]"),
        ]
        self.assertEqual([slide["id"] for slide in self.walk(steps)], [self.ids[-1], self.ids[0], "marks", "quiz-1"])

    def test_a_finger_turns_the_page_but_not_over_a_table(self):
        after = self.ids[self.ids.index("marks") + 1]
        [seen] = self.walk([{**self.look(SIZES[0], url=f"{self.url}#marks"), "probe": probe("deck_swipe")}])
        self.assertEqual(seen, {"left": after, "right": "marks", "steep": "marks", "inside": "marks"})

    def test_three_commits_side_by_side_fit_on_the_phone(self):
        commits = [{"sha": letter * 40, "marks": {"fix": "97 %"}} for letter in "abc"]
        self.page(*self.recorded(head=commits[0]["sha"], commits=commits))
        seen = self.walk([self.look(SIZES[0], url=f"{self.url}#marks"), self.look(SIZES[0], "Enter", tabTo=".language")])
        self.whole(seen)
        self.assertEqual({slide["id"] for slide in seen}, {"marks"})

    def test_every_text_stands_out_by_day_and_by_night(self):
        for scheme, night in (("light", False), ("dark", True)):
            with self.subTest(scheme=scheme):
                how = {"media": [{"name": "prefers-color-scheme", "value": scheme}], "probe": CONTRAST}
                quiz = [self.look(SIZES[1], key, tabTo=f'#quiz-1 [data-answer="{number}"]', **how) for key, number in (("Enter", 1), ("Space", self.slide("quiz-1")["right"]))]
                steps = [self.look(size, url=f"{self.url}#{name}", **how) for size in SIZES for name in self.ids]
                for seen in self.walk([*steps, self.look(SIZES[1], url=f"{self.url}#quiz-1", **how), *quiz]):
                    self.assertGreaterEqual(seen["contrast"], LEAST, seen)
                    self.assertEqual(seen["ground"] < 0.1, night, seen)


if __name__ == "__main__":
    unittest.main()
