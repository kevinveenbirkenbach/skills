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
import queue_kit
import test_board_running_e2e as running
import test_queue_mini_e2e as mini
from hub_case import HubCase
from hub_support import HUB

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "inward-pulse-shots")))
REAL_STORE = (HUB / "templates" / "view-store.js").exists()
HOME_PINS = [{"kind": "panel", "id": "stream/queue", "w": 12, "h": 3}]
BOX = """(async () => {@HELPERS@@PREPARE@
  const visible = (node) => node.getClientRects().length > 0;
  const working = await until(() => {
    const found = all("#main .is-working").filter(visible);
    return found.length ? found : null;
  }, 10000);
  if (!working) {
    return {error: text(document.getElementById("main"))};
  }
  await sleep(300);
  const family = (node) => [node, node.previousElementSibling, node.nextElementSibling, node.parentElement].filter(Boolean);
  const nodes = [...new Set(working.flatMap(family))];
  const rect = (node) => {
    const box = node.getBoundingClientRect();
    return [box.left, box.top, box.width, box.height].map((value) => Math.round(value * 100) / 100);
  };
  const first = nodes.map(rect);
  const drift = [];
  const end = performance.now() + 1300;
  while (performance.now() < end) {
    nodes.forEach((node, at) => {
      const now = node.isConnected ? rect(node) : null;
      if (now && now.some((value, key) => value !== first[at][key])) {
        drift.push({node: `${node.tagName}.${node.className}`, first: first[at], now});
      }
    });
    await new Promise((done) => requestAnimationFrame(done));
  }
  const beating = document.getAnimations().filter((motion) => motion.animationName === "lub-dub-glow").length;
  return {working: working.length, nodes: nodes.length, beating, drift: drift.slice(0, 5)};
})()"""
PREPARE_BOARD = ""
PREPARE_QUEUE = """
  await screenShown(8000);
  await queuePage();
"""
PREPARE_HOME = """
  await ViewStore.update("home.pins", () => @PINS@);
  location.hash = "#home";
  await screenShown(8000);
"""


def probe(prepare: str) -> str:
    """Args:
        prepare: JavaScript that opens the view whose working cards are measured.

    Returns:
        The box probe: every working card and its siblings and parent keep their getBoundingClientRect over 1.3 s.
    """
    return BOX.replace("@PREPARE@", prepare.replace("@PINS@", json.dumps(HOME_PINS))).replace("@HELPERS@", base.HELPERS)


class BoxProbe:
    drive = base.OrchestratorE2ECase.drive

    def measure(self, view: str, prepare: str, browser: str) -> dict:
        """Args:
            view: the page hash to open, such as tasks/board.
            prepare: JavaScript run before the measurement.
            browser: chromium or firefox.

        Returns:
            The probe result, asserted free of errors and drift while at least one lub-dub-glow animation ran.
        """
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{browser}-{view.replace('/', '-')}#{view}", "wait": 1500,
                "probe": probe(prepare), "shot": str(OUT / f"{browser}-{view.replace('/', '-')}.png")}
        if browser == "firefox":
            data = self.drive([step], None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"))
        else:
            data = self.drive([step], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertGreaterEqual(found["working"], 1, found)
        self.assertGreaterEqual(found["beating"], 1, found)
        self.assertEqual(found["drift"], [], found)
        return found


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestInwardPulseBoard(BoxProbe, HubCase):
    def setUp(self):
        super().setUp()
        now = time.time()
        self.write_council(running.board_council(now))
        sessions = {"s-docs": {"name": "Docs session", "status": "busy", "statusUpdatedAt": int((now - 120) * 1000), "running": True}}
        self.httpd.hub.agent_sessions.write_text(json.dumps({"written": now, "sessions": sessions}), encoding="utf-8")

    def test_chromium_a_working_board_card_and_its_neighbours_keep_their_boxes_over_a_beat(self):
        self.measure("tasks/board", PREPARE_BOARD, "chromium")

    def test_firefox_a_working_board_card_and_its_neighbours_keep_their_boxes_over_a_beat(self):
        self.measure("tasks/board", PREPARE_BOARD, "firefox")


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestInwardPulseQueueAndHome(BoxProbe, HubCase):
    def setUp(self):
        super().setUp()
        self.script = queue_kit.install(self, time.time())
        (self.script.parent / "rows.json").write_text(json.dumps(mini.rows(False)), encoding="utf-8")
        self.httpd.hub.queue_order.stale()

    def test_chromium_a_working_queue_card_and_its_neighbours_keep_their_boxes_over_a_beat(self):
        self.measure("tasks/queue", PREPARE_QUEUE, "chromium")

    def test_firefox_a_working_queue_card_and_its_neighbours_keep_their_boxes_over_a_beat(self):
        self.measure("tasks/queue", PREPARE_QUEUE, "firefox")

    @unittest.skipUnless(REAL_STORE, "view-store.js is not on this branch")
    def test_chromium_a_working_card_on_the_home_view_and_its_neighbours_keep_their_boxes_over_a_beat(self):
        self.measure("home", PREPARE_HOME, "chromium")

    @unittest.skipUnless(REAL_STORE, "view-store.js is not on this branch")
    def test_firefox_a_working_card_on_the_home_view_and_its_neighbours_keep_their_boxes_over_a_beat(self):
        self.measure("home", PREPARE_HOME, "firefox")


if __name__ == "__main__":
    unittest.main()
