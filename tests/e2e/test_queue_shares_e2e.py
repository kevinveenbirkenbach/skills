"""The queue page draws its sizes through custom properties, as the hub's nonce CSP drops every style attribute: a time
part fills its share of the bar, the room fill its share of the gauge, the ring its value and a slider mark sits at its
mark, while the page with cards and a sheet open draws no refused style and a planted style attribute is refused."""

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

RUNNING = "q-1"
WAITING = "q-3"
PRIORITY = {"mode": "flexible", "rule": "job"}
SLACK = 1.5
REFUSED = """() => {
  window.e2eRefused = [];
  document.addEventListener("securitypolicyviolation", (event) => window.e2eRefused.push(event.violatedDirective), true);
}"""
SHARES = """(async () => {@HELPERS@@OPEN@
  const set = (node, name) => parseFloat(node.style.getPropertyValue(name));
  const share = (node) => ({set: set(node, "--share"), drawn: (100 * node.getBoundingClientRect().width) / node.parentElement.getBoundingClientRect().width});
  const parts = all("#main .queue-tab .queue-time-part").map(share);
  const fill = document.querySelector("#main .queue-room-fill");
  const room = fill ? share(fill) : null;
  card("@RUNNING@").click();
  const ring = await until(() => document.querySelector("#sheet .queue-ring"), 8000);
  const rung = ring ? {value: ring.style.getPropertyValue("--ring"), image: getComputedStyle(ring).backgroundImage} : null;
  card("@WAITING@").click();
  await until(() => !document.querySelector("#sheet .queue-ring") && document.querySelector("#sheet .queue-slider-mark"), 8000);
  await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
  const marks = all("#sheet .queue-slider-mark").map((node) => ({set: set(node, "--mark"), drawn: (100 * node.offsetLeft) / node.offsetParent.clientWidth}));
  const refused = [...window.e2eRefused];
  const planted = document.createElement("i");
  planted.setAttribute("style", "outline: 1px solid");
  document.body.append(planted);
  await until(() => window.e2eRefused.length > refused.length, 4000);
  planted.remove();
  return {parts, room, ring: rung, marks, refused, planted: window.e2eRefused.length - refused.length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueShares(HubCase):
    drive = base.OrchestratorE2ECase.drive
    step = mini.TestQueueMini.step

    def setUp(self):
        super().setUp()
        mini.OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.script = queue_kit.install(self, now)
        times = {RUNNING: {"enqueued": now - 900, "granted": now - 600, "run_s": 1200, "eta_source": "own", "priority": PRIORITY},
                 WAITING: {"enqueued": now - 60, "start_eta_s": 900, "run_s": 240, "eta_source": "kind"}}
        shown = [{**row, **times.get(row["id"], {})} for row in mini.rows(False)]
        (self.script.parent / "rows.json").write_text(json.dumps(shown), encoding="utf-8")
        self.httpd.hub.queue_order.stale()
        self.page_url = f"http://localhost:{self.port}/"

    def assert_drawn(self, found: list[dict]) -> None:
        """Args:
            found: per element the percent its custom property names and the percent of its holder it is drawn at.
        """
        self.assertTrue(any(one["set"] > 0 for one in found), found)
        for one in found:
            self.assertLessEqual(abs(one["drawn"] - one["set"]), SLACK, found)

    def test_time_parts_room_fill_ring_and_slider_marks_draw_their_custom_properties_and_no_style_is_refused_but_a_planted_one(self):
        source = mini.probe(SHARES, RUNNING=RUNNING, WAITING=WAITING)
        data = self.drive([self.step("shares", source)], None, init=REFUSED)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assert_drawn(found["parts"])
        self.assertIsNotNone(found["room"], found)
        self.assert_drawn([found["room"]])
        self.assertIsNotNone(found["ring"], found)
        self.assertIn(f"{float(found['ring']['value']):g}%", found["ring"]["image"], found["ring"])
        self.assert_drawn(found["marks"])
        self.assertEqual(found["refused"], [], found)
        self.assertGreater(found["planted"], 0, found)


if __name__ == "__main__":
    unittest.main()
