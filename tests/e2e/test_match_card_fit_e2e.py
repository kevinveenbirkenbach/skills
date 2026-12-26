from __future__ import annotations

import json
import time
import unittest

import hub_e2e_kit as base
import test_match_card_layout_e2e as layout
from hub_case import HubCase

OUT = base.OUT / "match-card-fit-shots"
VIEWS = ((1366, 768), (390, 844))
FIT = """(async () => {@HELPERS@@CARD@@LAYOUT@
  await screenShown(8000);
  if (!(await pick("@ID@"))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  if (full() !== "@FULL@") {
    toggle().click();
    await until(() => full() === "@FULL@" && card() && card().dataset.card === "@ID@" && toggle(), 4000);
  }
  await sleep(700);
  const front = card();
  const frame = box(front);
  const actions = document.querySelector("#main .match-stack .match-actions");
  const clips = (node) => ["auto", "scroll"].includes(getComputedStyle(node).overflowY);
  const scrollers = [...front.querySelectorAll("*")].filter(shown).filter(clips).filter((node) => node.scrollHeight > node.clientHeight + 1);
  const inside = (node) => {
    for (let up = node.parentElement; up && up !== front; up = up.parentElement) {
      if (clips(up) && box(up).bottom <= frame.bottom + 1) {
        return true;
      }
    }
    return false;
  };
  const message = front.querySelector(".commit-message");
  const pinned = [".match-bar", ".match-place", ".match-title"].map((selector) => front.querySelector(selector)).filter(Boolean);
  return {
    card: front.dataset.card, full: full(), view: [innerWidth, innerHeight],
    frameBottom: frame.bottom, actionsTop: box(actions).top,
    spilled: [...front.querySelectorAll("*")].filter(shown).filter((node) => box(node).bottom > frame.bottom + 1 && !inside(node)).map(label),
    scrollers: scrollers.map(label),
    holdsBoth: scrollers.length === 1 && Boolean(message) && scrollers[0].contains(message) && scrollers[0].contains(front.querySelector(".match-file")),
    pinnedInScroller: pinned.filter((node) => scrollers.some((scroller) => scroller.contains(node))).map(label),
    pinnedCount: pinned.length,
    inner: message ? message.scrollHeight - message.clientHeight : null,
  };
})()"""


@unittest.skipUnless(layout.CHROMIUM, "no Chromium")
class TestMatchCardFit(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.write_council(layout.claim_of(time.time() - 60))
        reviewed = self.tool(
            "review_request",
            {
                **self.arguments(
                    layout.TITLE,
                    "",
                    self.page("fit.html", "<!doctype html><title>f</title>"),
                ),
                "message": layout.MESSAGE,
                "score": layout.SCORE,
                "agent": "Skills",
                "diff": layout.diff_of(),
            },
        )
        self.assertFalse(reviewed["isError"], reviewed)
        self.card = f"review:{reviewed['structuredContent']['id']}"
        self.base = f"http://{self.host}/"

    def step(self, width: int, height: int, size: str) -> dict:
        normal = size == "false"
        return {
            "width": width,
            "height": height,
            "url": f"{self.base}?fit-{width}#tasks/match" if normal else None,
            "wait": 1500 if normal else 0,
            "probe": layout.probe(FIT, ID=self.card, FULL=size),
            "shot": str(OUT / f"chromium-{width}-commit-{'normal' if normal else 'full'}.png"),
        }

    def check_fit(self, result: dict) -> None:
        if result["full"] == "true":
            self.assertLessEqual(result["inner"], layout.SLACK, result)
            return
        self.assertLessEqual(result["frameBottom"], result["actionsTop"] + 1, result)
        self.assertEqual(result["spilled"], [], result)
        self.assertTrue(result["holdsBoth"], result)
        self.assertEqual(result["pinnedInScroller"], [], result)
        self.assertEqual(result["pinnedCount"], 3, result)

    def test_chromium_a_normal_card_scrolls_inside_its_frame_above_the_buttons(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [
            self.step(width, height, size)
            for width, height in VIEWS
            for size in (("false", "true") if width > layout.WIDE else ("false",))
        ]
        data = self.drive(steps, None)
        (OUT / "chromium-match-card-fit.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8"
        )
        self.assertEqual(
            [error for error in data["errors"] if "/favicon.ico" not in error], []
        )
        self.assertEqual(len(data["results"]), len(steps))
        for result in data["results"]:
            self.assertNotIn("error", result, result)
            with self.subTest(view=result["view"], full=result["full"]):
                self.check_fit(result)


if __name__ == "__main__":
    unittest.main()
