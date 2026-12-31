from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import hub_support
import queue_kit
from hub_case import HubCase
from test_hub_queue_overlay import ROWS, board_council

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-357-shots")))
RUNNING, WAITING, CARDS = 5, 5, 5
PILL = """(async () => {@HELPERS@
  await screenShown(8000);
  const halves = () => all("#tabs .badge-pill > a.badge");
  if (!(await until(() => halves().length === 2 && halves().every((half) => !half.hidden), 10000))) {
    return {error: halves().map((half) => half.outerHTML).join(" ").slice(0, 400) || "no pill"};
  }
  const [cards, running] = halves();
  const [left, right] = [cards, running].map((half) => half.getBoundingClientRect());
  const found = {
    words: [text(cards), text(running)],
    tips: [cards.getAttribute("data-tip"), running.getAttribute("data-tip")],
    joined: Math.abs(left.right - right.left) <= 1 && Math.abs(left.top - right.top) <= 1,
    colours: [getComputedStyle(cards).backgroundColor, getComputedStyle(running).backgroundColor],
  };
  running.click();
  found.queue = await until(() => location.hash.startsWith("#tasks/queue") && location.hash, 4000);
  cards.click();
  found.match = await until(() => location.hash === "#tasks/match" && location.hash, 4000);
  return found;
})()"""


def jobs() -> list[tuple[str, str]]:
    return [(f"q-{n}", "active" if n <= RUNNING else "waiting") for n in range(1, RUNNING + WAITING + 1)]


def strongest(colour: str) -> str:
    """Args:
        colour: a computed colour, as rgb(1, 2, 3).

    Returns:
        The channel with the highest value.
    """
    red, green, blue = map(int, re.findall(r"\d+", colour)[:3])
    return max({"red": red, "green": green, "blue": blue}.items(), key=lambda channel: channel[1])[0]


def council(now: float) -> dict:
    """Args:
        now: epoch seconds of the fixture.

    Returns:
        board_council() with RUNNING active and WAITING waiting queue entries.
    """
    board = board_council(now)
    entry = board["queue.json"]["entries"][0]
    board["queue.json"] = {"seq": len(jobs()), "entries": [
        {**entry, "id": job, "seq": seq, "status": status, "granted": now - 100 if status == "active" else None} for seq, (job, status) in enumerate(jobs(), 1)
    ]}
    return board


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTasksPill(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        for number in range(CARDS):
            decided = self.tool("decision_request", {"question": f"Pick {number}?", "options": hub_support.OPTIONS, "agent": "Skills", "recommended": ""})
            self.assertFalse(decided["isError"], decided)
        now = time.time()
        script = queue_kit.install(self, now)
        self.write_council(council(now))
        rows = [{**ROWS[0], "id": job, "status": status, "position": "run" if status == "active" else str(seq), "override": False} for seq, (job, status) in enumerate(jobs())]
        (script.parent / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
        self.httpd.hub.queue_order.stale()
        self.snapshot()
        self.page_url = f"http://localhost:{self.port}/"

    def test_five_cards_and_five_running_jobs_show_one_split_pill_whose_halves_open_match_and_the_queue(self):
        steps = [{"width": 1366, "height": 768, "url": f"{self.page_url}?pill#stream", "probe": PILL.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-tasks-pill.png")}]
        data = self.drive(steps, None)
        (OUT / "chromium-tasks-pill.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["words"], [str(CARDS), f"▶{RUNNING}"], found)
        words = f"{CARDS} to decide · {RUNNING} queue jobs running, {WAITING} waiting"
        self.assertEqual(found["tips"], [f"{words}: open Match", f"{words}: open Tasks › Queue"], found)
        self.assertTrue(found["joined"], found)
        self.assertEqual([strongest(colour) for colour in found["colours"]], ["blue", "green"], found)
        self.assertEqual((str(found["queue"])[:12], found["match"]), ("#tasks/queue", "#tasks/match"), found)


if __name__ == "__main__":
    unittest.main()
