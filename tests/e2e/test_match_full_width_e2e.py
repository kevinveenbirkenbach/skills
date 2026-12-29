from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_full_size_e2e as full
import test_match_review_e2e as matched
from _probe_files import source
from hub_case import HubCase

OUT = base.OUT / "match-full-width-shots"
CHROMIUM = shutil.which("chromium")
SIZES = ((1920, 1080), (1366, 768))
SLACK = 2
MEASURE = """(async () => {@HELPERS@@CARD@@SIDE@
  await screenShown(8000);
  if (!(await until(() => front() === "@COMMIT@" && toggle(), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
  if (full() !== "true") {
    await flip("true");
  }
  await rest();
  const measure = () => {
    const header = card().querySelector(".match-head");
    const bar = header.querySelector(".match-bar") || header;
    const facts = card().querySelector(".match-facts");
    const dots = card().querySelector(".match-body .match-dots");
    const words = card().querySelector(".match-body .match-page-words");
    return {
      focus: card().dataset.focus || "", card: box(card()), body: box(body()), inner: (@INNER@)(body()), bar: box(bar),
      facts: facts ? box(facts) : null, dots: dots ? box(dots) : null, words: words ? box(words) : null,
      files: all(".match-file > summary", card()).filter(shown).map(box),
      kids: [...card().children].map((kid) => ({cls: kid.className, box: box(kid), area: getComputedStyle(kid).gridArea, display: getComputedStyle(kid).display})),
      cols: getComputedStyle(card()).gridTemplateColumns,
    };
  };
  const whole = measure();
  await pressKey("e");
  await until(() => card() && card().dataset.focus === "true", 3000);
  await rest();
  return {full: full(), view: [innerWidth, innerHeight], whole, focus: measure()};
})()"""


@unittest.skipUnless(CHROMIUM, "no Chromium")
class TestMatchFullWidth(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    cards = matched.TestMatchReview.cards
    review = matched.TestMatchReview.review
    payload = matched.TestMatchReview.payload

    def setUp(self):
        super().setUp()
        self.cards()

    def steps(self) -> list[dict]:
        OUT.mkdir(parents=True, exist_ok=True)
        probe = full.probe(MEASURE.replace("@INNER@", source("inner_edges")), COMMIT=f"review:{self.commit}")
        return [
            {
                "width": width,
                "height": height,
                "url": f"{self.base}?{width}-width#tasks/match",
                "probe": probe,
                "shot": str(OUT / f"chromium-{width}-width.png"),
            }
            for width, height in SIZES
        ]

    def check_spans(self, found: dict, shape: dict) -> None:
        """Args:
            found: the probe result of one viewport size, for the message of a failure.
            shape: what the probe measured in one view: the whole card or its file mode.
        """
        card, bar, body = shape["card"], shape["bar"], shape["body"]
        self.assertLessEqual(abs(bar["left"] - card["left"]), SLACK, found)
        self.assertLessEqual(abs(bar["right"] - card["right"]), SLACK, found)
        self.assertLessEqual(abs(body["left"] - card["left"]), SLACK, found)
        right = shape["facts"]["left"] if shape["facts"] else card["right"]
        self.assertLessEqual(abs(body["right"] - right), SLACK, found)

    def check_columns(self, found: dict) -> None:
        """Args:
            found: the probe result of one viewport size: the whole card
                shows its multi-file diff beside the facts column, which
                holds the rest of the card's width, and the file mode the
                diff alone.
        """
        whole, focus = found["whole"], found["focus"]
        self.assertGreater(len(whole["files"]), 1, found)
        self.assertEqual(len(focus["files"]), len(whole["files"]), found)
        self.assertGreater(whole["facts"]["width"], 0, found)
        self.assertLessEqual(
            abs(whole["facts"]["right"] - whole["card"]["right"]), SLACK, found
        )
        self.assertIsNone(focus["facts"], found)

    def test_chromium_full_size_head_and_diff_span_the_whole_card_width(self):
        data = self.drive(self.steps(), None)
        self.assertEqual(
            [error for error in data["errors"] if "/favicon.ico" not in error], []
        )
        for (width, _), found in zip(SIZES, data["results"]):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["full"], "true", found)
                self.assertEqual(found["whole"]["focus"], "", found)
                self.assertEqual(found["focus"]["focus"], "true", found)
                self.check_spans(found, found["whole"])
                self.check_spans(found, found["focus"])
                self.check_columns(found)
                shape = found["focus"]
                for part in (shape["dots"], shape["words"], *shape["files"]):
                    self.assertIsNotNone(part, found)
                    for edge in ("left", "right"):
                        self.assertLessEqual(
                            abs(part[edge] - shape["inner"][edge]), SLACK, found
                        )


if __name__ == "__main__":
    unittest.main()
