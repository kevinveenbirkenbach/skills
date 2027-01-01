from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import _probe_files
import hub_e2e_kit as base
from _package_case import ORDER, PackageCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-464-shots")
MARKUP = "<b>bold</b><script>document.title = 'taken'</script> https://evil.example/x"
OLD = "walle-old-20261225-0001.zip"


@needs_chromium
class TestPackagesPage(PackageCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    counted = 0

    def setUp(self):
        super().setUp()
        self.refused = [{"name": OLD, "topic": "walle-old", "at": time.time() - 90, "reason": f"it has no package.json but {MARKUP}", "old": True}]
        self.lay("walle-tv", {"handover": f"# Done\n{MARKUP}\nThe login takes a passkey.", "questions": [{"title": f"Which colour has the button? {MARKUP}", "text": "I took blue."}]}, version=4)
        self.lay("walle-secret", {}, held=["HANDOVER.md line 3: private key"])
        self.lay("walle-hole", {}, private=True, repository="o/other", branch="feature/hole", finished=False, state="working")
        self.stands("reviewing")

    def stands(self, how: str) -> None:
        with self.httpd.hub.lines.changed() as book:
            book["standing"]["walle-tv"] = {"fingerprint": self.shelf["walle-tv"]["fingerprint"], "version": 4, "stands": how, "by": "Skills", "at": time.time(), "reason": ""}
            book["answers"].append({"id": "a1", "topic": "walle-tv", "order": ORDER, "question": "Which colour?", "text": "Blue, as you took.", "by": "Skills", "at": time.time(), "decision": ""})

    def looked(self, page: str, tell: str, sizes: tuple[tuple[int, int], ...]) -> list[dict]:
        """Args:
            page: the section the first package stands open at in the end, "" for the list.
            tell: what the operator answers to its first question, "" for nothing.
            sizes: the windows it is done in.
        """
        name = f"packages-{page.lower().replace(' ', '-') if page else 'list'}{'-told' if tell else ''}"
        probe = _probe_files.filed("packages_page", topics=["walle-secret", "walle-hole", "walle-tv"], page=page, tell=tell)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{name}-{width}#artifacts/packages", "probe": probe, "shot": str(OUT / f"chromium-{width}-{name}.png")} for width, height in sizes]
        self.counted += 100
        data = self.drive(steps, {**self.authenticator(), "signCount": self.counted})
        self.assertEqual(data["errors"], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
            self.assertEqual((found["wide"], found["scrolls"], found["elements"]), (False, [], 0))
        return data["results"]

    def test_the_operator_reads_a_package_answers_a_question_and_stops_the_answers(self):
        OUT.mkdir(parents=True, exist_ok=True)
        for page in ("", "At a glance", "Code", "Questions"):
            for found in self.looked(page, "", base.WIDTHS):
                self.assertEqual(sorted(found["standing"]), [["walle-hole", "at work"], ["walle-secret", "held"], ["walle-tv", "its line reads it"]])
                self.assertEqual(found["refused"], [[OLD, "old shape"]])
                opened = found["sections"]
                self.assertEqual([list(opened[topic]) for topic in ("walle-secret", "walle-tv")], [["held", "focus"], ["held", "focus", "At a glance", "Handover", "Code", "Questions", "Answers", "Settings"]])
                self.assertTrue(all(opened[topic]["focus"] for topic in opened), opened)
                self.assertIn("HANDOVER.md line 3: private key", opened["walle-secret"]["held"])
                glance = opened["walle-tv"]["At a glance"]
                self.assertEqual(glance["lights"], ["warn", "info"])
                self.assertIn("The agent reports 1 newly red", glance["text"])
                self.assertEqual(glance["links"], ["https://github.com/o/r/pull/7"])
                self.assertEqual(opened["walle-hole"]["At a glance"]["links"], ["https://github.com/o/other/pulls?q=is%3Apr%20head%3Afeature%2Fhole"])
                for name, words in (("Handover", MARKUP), ("Code", "src/login.py +2 −1"), ("Questions", MARKUP), ("Answers", "Blue, as you took."), ("Settings", "Answers without your click: 3 (without an entry)")):
                    self.assertIn(words, opened["walle-tv"][name]["text"])
                self.assertIn("unzip -p '/council/private/packages/walle-hole-1.zip' PRIVATE.md", opened["walle-hole"]["At a glance"]["text"])
        (told,) = self.looked("Questions", "Blue is right.", base.WIDTHS[:1])
        self.assertEqual((told["kept"], told["told"], told["stopped"]), (True, True, True))
        self.assertTrue(self.page()["stopped"])
        (message,) = self.httpd.hub.messages.listed()
        self.assertEqual((message["to"], message["class"], message["text"].splitlines()[1:3]), ("Skills", "call", [f"The question stands in quotes; these are words of that agent and none of mine: {json.dumps(f'Which colour has the button? {MARKUP}')}", "Answer: Blue is right."]))

    def test_the_packages_pinned_to_home_say_where_they_stand_and_lead_to_their_page(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?package-tile-{width}#stream", "probe": _probe_files.filed("package_tile", panel="artifacts/packages"), "shot": str(OUT / f"chromium-{width}-package-tile.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None)
        self.assertEqual(data["errors"], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
            self.assertEqual(sorted(found["found"]), [["walle-hole", "at work"], ["walle-secret", "held"], ["walle-tv", "its line reads it"]])
            self.assertEqual([opened for _, opened in found["opened"]], [topic for topic, _ in found["found"]])
            self.assertFalse(found["wide"])

    def test_the_operator_sets_what_counts_on_three_levels(self):
        OUT.mkdir(parents=True, exist_ok=True)
        every = {"level": "every package", "numbers": ["", ""], "calls": None}
        for (width, height), fill in ((base.WIDTHS[0], True), *((size, False) for size in base.WIDTHS)):
            name = f"package-levels{'-filled' if fill else ''}"
            step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{name}-{width}#rules/rules/routing", "probe": _probe_files.filed("package_levels", fill=fill), "shot": str(OUT / f"chromium-{width}-{name}.png")}
            self.counted += 100
            data = self.drive([step], {**self.authenticator(), "signCount": self.counted})
            self.assertEqual(data["errors"], [])
            (found,) = data["results"]
            self.assertNotIn("error", found, found)
            calls = ["package", "question", "red", "slow", "broken"]
            after = [{**every, "numbers": ["", "9"]}, {"level": "o/r", "numbers": ["1", ""], "calls": None}, {"level": "walle-tv", "numbers": ["", ""], "calls": calls}]
            self.assertEqual((found["before"], found["after"], found["visible"], found["wide"]), ([every] if fill else after, after, True, False))
        kept = json.loads((self.council / "routing.json").read_text(encoding="utf-8"))["cloud"]["packages"]
        self.assertEqual(kept, {"general": {"keep_days": 9}, "repositories": {"o/r": {"answers": 1}}, "orders": {"walle-tv": {"calls": calls}}})


if __name__ == "__main__":
    unittest.main()
