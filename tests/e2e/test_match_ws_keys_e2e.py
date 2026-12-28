from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_home_dashboard_e2e as dash
import test_match_release_card_e2e as deck
from hub_case import HubCase
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-match-ws-shots")))
CALM = [{"name": "prefers-reduced-motion", "value": "reduce"}]
PRESS = """
  const front = () => (card() ? card().dataset.card : null);
  const turn = async (name) => {
    const was = front();
    key(name);
    await until(() => front() !== was, 3000);
    await rest();
    return front();
  };
"""
WS = """(async () => {@HELPERS@@HOME_KIT@@CARD@@STEPS@@PRESS@
  if (@WIDGET@) {
    await ViewStore.update("home.pins", () => [{kind: "panel", id: "tasks/match", w: 12, h: 8}]);
    await go("#home");
  } else {
    await screenShown(8000);
  }
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const widen = () => (card() ? card().querySelector(".match-size") : null);
  if (@WIDEN@) {
    widen().click();
    await until(() => widen() && name(widen()) === "Size: Wide", 3000);
    await rest();
  }
  const first = front();
  const after = await turn("s");
  const before = await turn("w");
  const tally = document.querySelector("#page-tools .match-tally");
  return {first, after, before, tally: tally ? text(tally) : null, verdicts: all("#main .match-verdict").length, submits: window.e2eSubmits.length, hash: location.hash,
    widened: widen() ? name(widen()) : null, cardWidth: Math.round(card().getBoundingClientRect().width)};
})()"""
PAGES = """(async () => {@HELPERS@@CARD@@STEPS@
  await screenShown(8000);
  if (!(await until(card, 8000)) || !(await pick("@COMMIT@"))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const scroller = () => card().querySelector(".match-body");
  const files = () => all(".match-file", card());
  const edge = () => scroller().getBoundingClientRect().top;
  const below = () => {
    const found = files().find((file) => file.getBoundingClientRect().top > edge() + 1);
    return found ? found.dataset.path : null;
  };
  const above = () => {
    const found = files().filter((file) => file.getBoundingClientRect().top < edge() - 1).pop();
    return found ? found.dataset.path : null;
  };
  const at = (path) => {
    const node = files().find((one) => one.dataset.path === path);
    const box = scroller();
    return {open: node.open, offset: Math.round(node.getBoundingClientRect().top - edge()), clamped: box.scrollTop + box.clientHeight >= box.scrollHeight - 2};
  };
  const steps = [];
  for (const name of ["PageDown", "PageDown", "PageUp"]) {
    const expected = name === "PageDown" ? below() : above();
    const was = card().dataset.card;
    key(name);
    await rest();
    steps.push({name, expected, at: expected ? at(expected) : null, stayed: card().dataset.card === was});
  }
  return {files: files().map((one) => one.dataset.path), steps, verdicts: all("#main .match-verdict").length, submits: window.e2eSubmits.length};
})()"""
IDLE = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-deck .match-card.front");
  const key = (name) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  const slot = () => document.querySelector("#main .match-actions .match-pause");
  @PRESS@
  await screenShown(8000);
  if (!(await until(() => slot() && slot().dataset.slot === "pause", 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  slot().click();
  await rest();
  const paused = slot().dataset.slot;
  const first = front();
  const after = await turn("s");
  const before = await turn("w");
  await dwell(4000, "a paused deck must not play on by itself, and a playing one turns every 3 s");
  return {paused, first, after, before, still: slot().dataset.slot, kept: front()};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchWsKeys(deck.ReleaseDeck):
    def run_probe(self, name: str, source: str, media: list | None = None) -> dict:
        """Args:
            name: the screenshot and JSON name.
            source: the probe, its marks filled.
            media: emulated media features of the step.

        Returns:
            The probe's result at 1366 px on the Match screen.
        """
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"{self.base}?{name}#tasks/match", "probe": source, "shot": str(OUT / f"chromium-{name}.png"), "media": media or []}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], None, init=deck.INIT)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def ws(self, widget: bool, widen: bool = False) -> dict:
        source = deck.probe(WS, press=PRESS, home_kit=dash.HOME, widget="true" if widget else "false", widen="true" if widen else "false")
        found = self.run_probe("ws-home" if widget else "ws-wide" if widen else "ws-screen", source)
        self.assertNotEqual(found["after"], found["first"], found)
        self.assertEqual(found["before"], found["first"], found)
        self.assertEqual((found["verdicts"], found["submits"]), (0, 0), found)
        return found

    def test_chromium_s_moves_on_and_w_steps_back_on_the_match_screen_deciding_nothing(self):
        found = self.ws(widget=False)
        self.assertEqual(found["tally"], "0", found)

    def test_chromium_s_moves_on_and_w_steps_back_in_the_widened_match_view(self):
        found = self.ws(widget=False, widen=True)
        self.assertEqual((found["widened"], found["tally"]), ("Size: Wide", "0"), found)
        self.assertGreater(found["cardWidth"], 960, found)

    def test_chromium_s_and_w_move_the_cards_of_the_home_match_tile(self):
        found = self.ws(widget=True)
        self.assertEqual(found["hash"], "#home", found)

    def test_chromium_page_down_and_page_up_jump_to_the_next_and_the_previous_file_head(self):
        found = self.run_probe("ws-pages", deck.probe(PAGES, commit=f"review:{self.commit}"), CALM)
        self.assertEqual(len(found["files"]), 3, found)
        down, again, up = found["steps"]
        for step in found["steps"]:
            self.assertIsNotNone(step["expected"], found)
            self.assertTrue(step["at"]["open"], found)
            self.assertTrue(step["stayed"], found)
            self.assertTrue(abs(step["at"]["offset"]) <= 2 or (step["name"] == "PageDown" and step["at"]["clamped"]), found)
        self.assertLess(found["files"].index(down["expected"]), found["files"].index(again["expected"]), found)
        self.assertLess(found["files"].index(up["expected"]), found["files"].index(again["expected"]), found)
        self.assertEqual((found["verdicts"], found["submits"]), (0, 0), found)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestIdleDeckWsKeys(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        row = {"workdir": "/r", "description": "runs", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}}
        tasks = ("operator/deploy", "operator/build", "operator/lint")
        self.write_council({"rasci.json": {task: {**row, "title": f"make {task.split('/')[1]}"} for task in tasks}})
        for index, task in enumerate(tasks):
            fields = {"task": task, "command": f"make {task.split('/')[1]}", "directory": "/r", "sha256": "", "status": "running", "proof": None, "head": ""}
            self.httpd.hub.jobs.add({**fields, "code": None, "output": "step 1\n", "created_ts": now - 30 + index, "started": now - 30, "finished": None, "dismissed": False})
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_in_a_paused_idle_deck_s_moves_on_and_w_steps_back_without_playing(self):
        source = IDLE.replace("@PRESS@", PRESS).replace("@HELPERS@", base.HELPERS)
        step = {"width": 1366, "height": 900, "url": f"{self.page_url}?idle-ws#tasks/match", "probe": source, "shot": str(OUT / "chromium-idle-ws.png")}
        data = self.drive([step], None)
        (OUT / "chromium-idle-ws.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["paused"], "play", found)
        self.assertNotEqual(found["after"], found["first"], found)
        self.assertEqual(found["before"], found["first"], found)
        self.assertEqual((found["still"], found["kept"]), ("play", found["first"]), found)


if __name__ == "__main__":
    unittest.main()
