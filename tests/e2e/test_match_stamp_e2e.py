"""Requirement 312 in Chromium, the Match part as 393 changed it: the head's agent is a 32 px stamp inside the head bar,
not over the card's top edge, the rank badge over its bottom-right quadrant, the title clear of it; a deck token's
tooltip is its own words, not the rank of the rings inside it."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_review_e2e as matched
import test_rank_badge_e2e as rank
from hub_case import HubCase
from kvb_orchestrator.presence import BUSY

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-312-match-stamp-shots")))
WIDTHS = ((900, 900), (1440, 900))
AGENTS = (("s1", "Skills"), ("s2", "Stage"))
CONTROLS = ("", "lifted", "unplaced", "crowded")
CAUGHT = {"lifted": ("above", True), "unplaced": ("badge", False), "crowded": ("covers", True)}
BAR_STAMP = 32
STAMP = """(async () => {@HELPERS@@DRAWN@@CARD@
  await screenShown(8000);
  const face = () => card() && card().querySelector(":scope > .match-head .match-agent .avatar[data-face]");
  if (!(await until(() => face() && drawn(), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const control = "@CONTROL@";
  if (control === "lifted") {
    all("#main .match-head .avatar-stamp > *").forEach((node) => Object.assign(node.style, {position: "absolute", top: "calc(var(--avatar-stamp) / -2)"}));
  } else if (control === "unplaced") {
    all("#main .match-head .agent-avatar[data-rank-place]").forEach((node) => node.removeAttribute("data-rank-place"));
  } else if (control === "crowded") {
    const bar = card().querySelector(":scope > .match-head > .match-bar");
    bar.style.position = "relative";
    Object.assign(card().querySelector(".match-title").style, {position: "absolute", inset: "0", margin: "0"});
    bar.append(card().querySelector(".match-title"));
  }
  const growing = (node) => node.getAnimations().some((motion) => motion.playState === "running" && motion.effect.getComputedTiming().endTime !== Infinity);
  await until(() => face() && ![card(), face()].some(growing), 5000);
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const reach = px("--avatar-ring-reach");
  const clips = (node) => {
    const found = [];
    for (let up = node.parentElement; up; up = up.parentElement) {
      if (getComputedStyle(up).overflowY !== "visible") {
        found.push(up.getBoundingClientRect());
      }
    }
    return found;
  };
  const slot = slotOf(face());
  const [frame, shown, title] = [card(), face(), card().querySelector(".match-title")].map((node) => node.getBoundingClientRect());
  const ring = shown.height * reach;
  return {
    stamp: parseFloat(getComputedStyle(card().querySelector(".match-head > .match-bar")).getPropertyValue("--avatar-stamp")),
    size: shown.width,
    above: shown.top < frame.top - 1,
    inside: shown.left >= frame.left - 0.5 && shown.right <= frame.right + 0.5,
    badge: slot ? plated(face(), slot) : false,
    covers: !(title.right <= shown.left || title.left >= shown.right || title.bottom <= shown.top || title.top >= shown.bottom),
    clipped: clips(face()).some((clip) => shown.top - ring < clip.top - 0.5 || shown.left - ring < clip.left - 0.5),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""
TOKEN = """(async () => {@HELPERS@@DRAWN@
  await screenShown(8000);
  const face = await until(() => document.querySelector("#main .match-deck-strip .match-deck-dot .avatar[data-face]"), 10000);
  if (!face) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const button = face.closest(".match-deck-token");
  if (@CONTROL@) {
    [...button.children].forEach((node) => node.style.setProperty("pointer-events", "auto"));
  }
  const box = face.getBoundingClientRect();
  const reached = document.elementFromPoint((box.left + box.right) / 2, (box.top + box.bottom) / 2);
  const found = FullText.find(reached);
  return {button: Boolean(found) && found.node === button, hit: reached === button, label: button.getAttribute("aria-label"), tip: found ? found.text : "", ranked: /^.+ · Level \\d+, .+, priority \\d+, displayed as \\w+ in base 36$/.test(tipOf(face))};
})()"""


def probe(source: str, control: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@DRAWN@", rank.DRAWN).replace("@CARD@", matched.CARD).replace("@CONTROL@", control)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchStamp(HubCase):
    drive = base.OrchestratorE2ECase.drive
    cards = matched.TestMatchReview.cards
    review = matched.TestMatchReview.review
    payload = matched.TestMatchReview.payload

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.cards()
        now = time.time()
        sessions = {sid: {"name": name, "status": BUSY, "statusUpdatedAt": int(now * 1000), "running": True} for sid, name in AGENTS}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": sessions}), encoding="utf-8")

    def step(self, width: int, height: int, name: str, source: str) -> dict:
        return {"width": width, "height": height, "url": f"{self.base}?{width}-{name}#tasks/match", "wait": 1500, "probe": source, "shot": str(OUT / f"chromium-312-{width}-{name}.png")}

    def test_the_head_stamp_is_32_px_inside_the_head_bar_its_badge_bottom_right_and_its_title_clear(self):
        runs = [(width, height, control) for width, height in WIDTHS for control in CONTROLS]
        steps = [self.step(width, height, f"stamp-{control or 'shown'}", probe(STAMP, control)) for width, height, control in runs]
        data = self.drive(steps, None)
        (OUT / "chromium-312-match-stamp.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _, control), found in zip(runs, data["results"], strict=True):
            with self.subTest(width=width, control=control or "none"):
                self.check_stamp(found, control)

    def check_stamp(self, found: dict, control: str) -> None:
        """Args:
            found: what STAMP measured.
            control: one of CONTROLS; empty for the head as drawn.
        """
        self.assertNotIn("error", found, found)
        if control:
            key, caught = CAUGHT[control]
            self.assertEqual(found[key], caught, found)
            return
        self.assertEqual(found["stamp"], BAR_STAMP, found)
        self.assertAlmostEqual(found["size"], BAR_STAMP, delta=0.5)
        self.assertEqual((found["above"], found["inside"], found["badge"], found["covers"], found["clipped"], found["wide"]), (False, True, True, False, False, False), found)

    def test_a_deck_token_shows_its_own_words_over_the_rank_of_its_rings(self):
        runs = [(width, height, control) for width, height in WIDTHS for control in (False, True)]
        steps = [self.step(width, height, f"token-{control}", probe(TOKEN, json.dumps(control))) for width, height, control in runs]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _, control), found in zip(runs, data["results"], strict=True):
            with self.subTest(width=width, control=control):
                self.assertNotIn("error", found, found)
                self.assertTrue(found["ranked"], found)
                self.assertTrue(found["button"], found)
                self.assertTrue(found["tip"].startswith(found["label"]), found)
                self.assertEqual(found["hit"], not control, found)


if __name__ == "__main__":
    unittest.main()
