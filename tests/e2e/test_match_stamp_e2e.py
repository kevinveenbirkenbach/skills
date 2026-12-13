"""Requirement 312 in Chromium, the Match part: the head's agent is a 40 px stamp half above the card's top edge with its
left edge inside, the rank badge over its bottom-right quadrant, the title clear of it; a deck token's tooltip is its
own words, not the rank of the rings inside it."""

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
CONTROLS = ("", "unstamped", "unplaced", "crowded")
STAMP = """(async () => {@HELPERS@@DRAWN@@CARD@
  await screenShown(8000);
  const face = () => card() && card().querySelector(":scope > .match-head .match-agent .avatar[data-face]");
  if (!(await until(() => face() && drawn(), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const control = "@CONTROL@";
  if (control === "unstamped") {
    all("#main .match-head .avatar-stamp").forEach((node) => node.classList.remove("avatar-stamp"));
  } else if (control === "unplaced") {
    all("#main .match-head .agent-avatar[data-rank-place]").forEach((node) => node.removeAttribute("data-rank-place"));
  } else if (control === "crowded") {
    const top = card().querySelector(":scope > .match-head");
    const title = top.querySelector(".match-title");
    top.style.setProperty("padding-top", "0px", "important");
    title.style.justifySelf = "stretch";
    top.prepend(title);
  }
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
    stamp: px("--avatar-stamp"),
    size: shown.width,
    above: shown.top < frame.top - 1,
    inside: shown.left >= frame.left - 0.5 && shown.right <= frame.right + 0.5,
    badge: slot ? overlaps(face(), slot) : false,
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
  const found = FullText.find(document.elementFromPoint((box.left + box.right) / 2, (box.top + box.bottom) / 2));
  return {button: Boolean(found) && found.node === button, label: button.getAttribute("aria-label"), tip: found ? found.text : "", ranked: RANKED.test(tipOf(face))};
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

    def test_the_head_stamp_is_40_px_half_above_the_top_edge_its_badge_bottom_right_and_its_title_clear(self):
        runs = [(width, height, control) for width, height in WIDTHS for control in CONTROLS]
        steps = [self.step(width, height, f"stamp-{control or 'shown'}", probe(STAMP, control)) for width, height, control in runs]
        data = self.drive(steps, None)
        (OUT / "chromium-312-match-stamp.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _, control), found in zip(runs, data["results"], strict=True):
            with self.subTest(width=width, control=control or "none"):
                self.assertNotIn("error", found, found)
                if not control:
                    self.assertAlmostEqual(found["size"], found["stamp"], delta=0.5)
                    self.assertEqual((found["above"], found["inside"], found["badge"], found["covers"], found["clipped"], found["wide"]), (True, True, True, False, False, False), found)
                elif control == "unstamped":
                    self.assertFalse(found["above"], found)
                elif control == "unplaced":
                    self.assertFalse(found["badge"], found)
                else:
                    self.assertTrue(found["covers"], found)

    def test_a_deck_token_shows_its_own_words_over_the_rank_of_its_rings(self):
        runs = [(width, height, control) for width, height in WIDTHS for control in (False, True)]
        steps = [self.step(width, height, f"token-{control}", probe(TOKEN, json.dumps(control))) for width, height, control in runs]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _, control), found in zip(runs, data["results"], strict=True):
            with self.subTest(width=width, control=control):
                self.assertNotIn("error", found, found)
                self.assertTrue(found["ranked"], found)
                if control:
                    self.assertFalse(found["button"], found)
                else:
                    self.assertTrue(found["button"], found)
                    self.assertTrue(found["tip"].startswith(found["label"]), found)


if __name__ == "__main__":
    unittest.main()
