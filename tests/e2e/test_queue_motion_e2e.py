"""Requirement 300 in Chromium: a queue card slides for exactly the time the script waits for, inside a row and outside
one, and an arriving card keeps its progress across a redraw because its delay never rides on a style attribute the
page's policy refuses."""

from __future__ import annotations

import json
import os
import shutil
import time
import unittest

import hub_e2e_kit as base
import queue_kit
import test_queue_mini_e2e as mini
from hub_case import HubCase
from hub_support import server

ARRIVE = "/e2e-arrive"
ARRIVAL_MS = 45000
SHARE = 0.25
SLACK_MS = 50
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
  const frame = () => new Promise((done) => requestAnimationFrame(done));
  const watch = async (check, ms) => {
    const end = performance.now() + ms;
    while (performance.now() < end) {
      const found = check();
      if (found) {
        return found;
      }
      await frame();
    }
    return null;
  };
  const played = (node) => {
    const slide = node ? node.getAnimations()[0] : null;
    if (!slide) {
      return null;
    }
    const timing = slide.effect.getComputedTiming();
    return timing.localTime - timing.delay;
  };
  await fetch("@ARRIVE@", {cache: "no-store"}).catch(() => null);
  const first = await watch(() => card("@ARRIVING@"), @ARRIVAL@);
  if (!first) {
    return {error: "no arriving card", main: text(document.getElementById("main"))};
  }
  await watch(() => played(first) >= QueueTab.MOTION_MS * @SHARE@, QueueTab.MOTION_MS);
  const kept = played(first);
  document.getElementById("queue-sub-now").click();
  const again = await watch(() => card("@ARRIVING@") !== first && card("@ARRIVING@"), QueueTab.MOTION_MS);
  const resumed = played(again);
  const seen = refused.length;
  const planted = document.createElement("i");
  planted.setAttribute("style", "outline: 1px solid");
  document.body.append(planted);
  await watch(() => refused.length > seen, QueueTab.MOTION_MS);
  planted.remove();
  return {kept, resumed, least: QueueTab.MOTION_MS * @SHARE@, arriving: again ? again.classList.contains("is-arriving") : null, refused: refused.slice(0, seen), planted: refused.length - seen};
})()"""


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
        self.write_rows(False)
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
                self.write_rows(True)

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


if __name__ == "__main__":
    unittest.main()
