from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-queue-clock-tile-shots")
PIN = """(async () => {@HELPERS@
  await screenShown(8000);
  await ViewStore.update("home.pins", () => []);
  await queuePage();
  (await until(() => document.querySelector('#main .queue-modes [data-mode="clock"]'), 8000)).click();
  const hub = await until(() => document.querySelector("#main .queue-clock-hub"), 8000);
  hub.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, clientX: 400, clientY: 300}));
  const first = await until(() => all('.ctx-menu:not([hidden]) .ctx-item[data-scope="element"]').find((node) => /Pin to Home › /.test(text(node))), 3000);
  const label = text(first.querySelector(".ctx-label"));
  first.click();
  await sleep(600);
  location.hash = "#home";
  const look = () => {
    const dial = document.querySelector("#main .home-tile .queue-clock");
    if (!dial || !dial.querySelector(".queue-clock-item")) {
      return null;
    }
    const body = dial.closest(".home-body");
    const [round, room, pad] = [dial.getBoundingClientRect(), body.getBoundingClientRect(), 2 * parseFloat(getComputedStyle(body).paddingTop)];
    return {jobs: dial.querySelectorAll(".queue-clock-item").length, extra: all(".queue-tabs, .queue-cards, .queue-menu", body).length,
      fills: Math.abs(round.width - Math.min(room.width, room.height) + pad) <= 2, scrolls: body.scrollHeight > body.clientHeight + 1 || body.scrollWidth > body.clientWidth + 1};
  };
  const home = await until(look, 8000);
  await rest();
  const settled = look();
  location.hash = "#tasks/queue";
  const page = await until(() => document.querySelector("#main .queue-tab .queue-clock .queue-clock-item"), 8000);
  return {label, home: home && settled, page: Boolean(page), pins: ViewStore.get("home.pins").map((pin) => pin.id)};
})()"""
HOME = """(async () => {@HELPERS@
  await screenShown(8000);
  return Boolean(await until(() => document.querySelector("#main .home-tile .queue-clock .queue-clock-item"), 8000));
})()"""


@needs_chromium
class TestQueueClockTile(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def test_chromium_pins_the_clock_alone_and_keeps_it_over_a_reload_and_beside_the_clock_of_the_queue_page(self):
        OUT.mkdir(parents=True, exist_ok=True)
        queue_kit.install(self, time.time())
        routes = {"pin": ("#tasks/queue", PIN), "home": ("#home", HOME)}
        steps = [{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{name}{route}", "probe": probe.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"{name}.png")} for name, (route, probe) in routes.items()]
        data = self.drive(steps, None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        pinned, kept = data["results"]
        jobs = pinned["home"].pop("jobs")
        self.assertGreater(jobs, 0)
        self.assertEqual(pinned, {"label": "Pin to Home › Tasks: queue clock", "home": {"extra": 0, "fills": True, "scrolls": False}, "page": True, "pins": ["stream/queue-clock"]})
        self.assertIs(kept, True)


if __name__ == "__main__":
    unittest.main()
