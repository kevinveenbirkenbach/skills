"""Requirement 300 in Chromium: a queue card slides for exactly the time the script waits for, inside a row and outside
one, and an arriving card keeps its progress across a redraw because its delay never rides on a style attribute the
page's policy refuses."""

from __future__ import annotations

import json
import os
import shutil
import time
import unittest

import _probe_files as probe_files
import hub_e2e_kit as base
import queue_kit
import test_queue_mini_e2e as mini
from hub_case import HubCase
from hub_support import server

ARRIVE = "/e2e-arrive"
FINISH = "/e2e-finish"
FINISHED = "q-1"
ARRIVAL_MS = 45000
SHARE = 0.25
SLACK_MS = 50
HALF_MS = 450
MOVES = ("is-arriving", "is-leaving")
LASTS = """(async () => {@HELPERS@@OPEN@
  const ms = (value) => parseFloat(value) * (value.trim().endsWith("ms") ? 1 : 1000);
  const plant = (move, motion) => {
    const node = document.createElement("li");
    node.className = `queue-card ${move}`;
    if (motion) {
      node.style.setProperty("--motion", motion);
    }
    document.querySelector("#main .queue-tab .queue-cards").append(node);
    const found = ms(getComputedStyle(node).animationDuration);
    node.remove();
    return found;
  };
  const moves = @MOVES@;
  return {wait: QueueTab.MOTION_MS, row: moves.map((move) => plant(move, "")), control: moves.map((move) => plant(move, "initial"))};
})()"""
SLIDE = """(async () => {@HELPERS@@OPEN@
  const refused = [];
  document.addEventListener("securitypolicyviolation", (event) => refused.push(event.violatedDirective), true);
  let now = Date.now();
  Date.now = () => now;
  const slides = new Map();
  new MutationObserver(() => {
    const node = card("@ARRIVING@");
    const slide = node && !slides.has(node) ? node.getAnimations()[0] : null;
    if (slide) {
      slide.pause();
      slides.set(node, slide);
    }
  }).observe(document.body, {childList: true, subtree: true});
  const played = (node) => {
    const timing = slides.get(node).effect.getComputedTiming();
    return timing.localTime - timing.delay;
  };
  await fetch("@ARRIVE@", {cache: "no-store"}).catch(() => null);
  await needWithin(@ARRIVAL@, "the slide of the arriving card", () => slides.size);
  const drawn = [...slides.keys()];
  const share = QueueTab.MOTION_MS * @SHARE@;
  slides.get(drawn.at(-1)).currentTime += share;
  now += share;
  const kept = played(drawn.at(-1));
  document.getElementById("queue-sub-now").click();
  const again = await need("the slide of the redrawn card", () => [...slides.keys()][drawn.length]);
  const resumed = played(again);
  const seen = refused.length;
  const planted = document.createElement("i");
  planted.setAttribute("style", "outline: 1px solid");
  document.body.append(planted);
  await need("the refusal of the planted style", () => refused.length > seen);
  planted.remove();
  return {kept, resumed, least: QueueTab.MOTION_MS * @SHARE@, arriving: again.classList.contains("is-arriving"), refused: refused.slice(0, seen), planted: refused.length - seen};
})()"""
FINISHES = f"(async () => {{@HELPERS@@OPEN@return ({probe_files.source('finished_card')})(@GIVEN@, {{all, card, need, painted, sample, waits: e2eWaits}});}})()"


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueMotion(HubCase):
    drive = base.OrchestratorE2ECase.drive
    beside = base.OrchestratorE2ECase.beside
    write_rows = mini.TestQueueMini.write_rows
    step = mini.TestQueueMini.step

    def setUp(self):
        super().setUp()
        mini.OUT.mkdir(parents=True, exist_ok=True)
        self.script = queue_kit.install(self, time.time())
        self.write_rows(False, mini.GONE)
        self.page_url = f"http://localhost:{self.port}/"

    def test_a_queue_card_slides_for_the_time_the_script_waits_and_without_motion_it_would_not(self):
        found = self.drive([self.step("lasts", mini.probe(LASTS, MOVES=json.dumps(MOVES)))], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["row"], [found["wait"]] * len(MOVES), found)
        self.assertNotIn(found["wait"], found["control"], found)

    def test_an_arriving_card_keeps_its_slide_across_a_redraw_and_the_page_refuses_no_style_but_a_planted_style_attribute(self):
        arrived = []

        def arrive() -> None:
            if not arrived and any(len(call.args) == 5 and call.args[2] == ARRIVE for call in list(server.Handler.log_message.call_args_list)):
                arrived.append(True)
                self.write_rows(True, mini.GONE)

        self.beside(arrive)
        source = mini.probe(SLIDE, ARRIVE=ARRIVE, ARRIVAL=str(ARRIVAL_MS), SHARE=str(SHARE))
        data = self.drive([self.step("slide", source)], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertGreaterEqual(found["kept"], found["least"], found)
        self.assertTrue(found["arriving"], found)
        self.assertGreaterEqual(found["resumed"], found["kept"] - SLACK_MS, found)
        self.assertEqual(found["refused"], [], found)
        self.assertGreater(found["planted"], 0, found)

    def test_a_card_whose_job_finishes_fades_and_slides_left_and_the_next_card_closes_the_gap(self):
        def finish() -> None:
            if any(len(call.args) == 5 and call.args[2] == FINISH for call in list(server.Handler.log_message.call_args_list)):
                self.write_rows(True, (FINISHED,))

        self.beside(finish)
        given = {"finish": FINISH, "finished": FINISHED, "within": ARRIVAL_MS, "half": HALF_MS}
        found = self.drive([self.step("finish", mini.probe(FINISHES, GIVEN=json.dumps(given)))], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["working"], found)
        self.assertLess(found["end"]["opacity"], found["start"]["opacity"], found)
        self.assertLess(found["end"]["x"], found["start"]["x"], found)
        self.assertLess(found["rested"]["x"], found["still"]["x"] - 100, found)
        self.assertTrue([x for x in found["next"] if found["rested"]["x"] + 1 < x < found["still"]["x"] - 1], found)
        self.assertEqual(found["tops"], 1, found)


if __name__ == "__main__":
    unittest.main()
