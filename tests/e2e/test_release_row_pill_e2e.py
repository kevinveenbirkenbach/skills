from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import test_match_release_card_e2e as deck
import test_release_stamps_e2e as stamps
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-273-shots")))
PROBE = """(async () => {@HELPERS@@CARD@@STEPS@
  if (!(await until(() => card(), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const dotted = (selector) => all(selector).filter((node) => !["none", "normal"].includes(getComputedStyle(node, "::before").content)).map((node) => node.className);
  const deckDots = dotted("#main .match-card .match-kind");
  const deckKinds = all("#main .match-card .match-kind").length;
  const command = (await served()).find((one) => one.id === "@COMMAND@");
  if (!command || !(await decideAll())) {
    return {error: `no command card or no release card: ${text(document.getElementById("main")).slice(0, 300)}`};
  }
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "D", shiftKey: true, bubbles: true, cancelable: true}));
  await sleep(300);
  window.e2eJobs = {"@COMMAND@": {status: "running"}};
  const chips = () => all(".match-release-card .match-decision[data-release]").map((row) => row.dataset.release);
  document.querySelector("#main .match-release").click();
  if (!(await until(() => chips().length && !chips().includes("key"), 20000))) {
    return {error: `the key never answered: ${chips().join(",")}`};
  }
  window.e2eMatch = [...(await served()), {...command, id: "operator:e2e-new", ref: "e2e-new", hash: "e2e", title: "e2e: arrived after the release"}];
  if (!(await until(() => !releasing() && document.querySelector('#main [data-card="operator:e2e-new"]'), 15000)) || !(await decideAll())) {
    return {error: `the new card never came back to the release card: ${text(document.getElementById("main")).slice(0, 300)}`};
  }
  const row = (selector) => document.querySelector(`#main .match-release-card .match-decision${selector}`);
  const running = await until(() => row('[data-release="runs"]'), 15000);
  const undecided = row('[data-card="operator:e2e-new"]');
  if (!running || !undecided) {
    return {error: `rows: ${chips().join(",")}`};
  }
  const pill = running.querySelector(".match-release-state");
  const cursor = getComputedStyle(pill).cursor;
  const select = undecided.querySelector(".match-verdict");
  const [pillBox, selectBox] = [pill, select].map((node) => node.getBoundingClientRect());
  const glass = pill.querySelector(".release-glass");
  const sand = glass ? glass.querySelector(".match-glass-top") : null;
  const glassBox = glass ? glass.getBoundingClientRect() : null;
  const moving = sand ? getComputedStyle(sand).animationName : null;
  const stills = all('#main .match-release-card .match-decision[data-release]:not([data-release="runs"]) .match-release-state, #main .match-release-card .match-decision[data-release]:not([data-release="runs"]) .match-release-state *')
    .filter((node) => getComputedStyle(node).animationName !== "none").map((node) => node.className);
  const cardDots = dotted("#main .match-release-card :is(.match-decision-kind, .match-verdict, .match-release-state)");
  const glyphs = all("#main .match-release-card :is(.match-decision-kind, .match-verdict, .match-release-state)").filter((node) => /[•●·⏺]/.test(node.textContent)).map((node) => node.className);
  const submits = window.e2eSubmits.length;
  pill.click();
  pill.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
  pill.dispatchEvent(new KeyboardEvent("keydown", {key: " ", bubbles: true, cancelable: true}));
  await sleep(600);
  const inert = {submits: window.e2eSubmits.length === submits, still: Boolean(row('[data-release="runs"]')), front: releasing(), focused: document.activeElement === pill};
  document.documentElement.classList.add("calm");
  await sleep(100);
  const calmSand = pill.isConnected ? pill.querySelector(".release-glass .match-glass-top") : row('[data-release="runs"] .release-glass .match-glass-top');
  const calm = calmSand ? getComputedStyle(calmSand).animationName : null;
  document.documentElement.classList.remove("calm");
  return {
    right: [Math.round(pillBox.right), Math.round(selectBox.right)], height: [Math.round(pillBox.height), Math.round(selectBox.height)],
    tag: pill.tagName, role: pill.getAttribute("role"), tabIndex: pill.tabIndex, cursor,
    glass: glassBox ? [Math.round(glassBox.width), Math.round(glassBox.height)] : null, moving, calm, stills, inert,
    deckKinds, deckDots, cardDots, glyphs, wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestReleaseRowPill(deck.ReleaseDeck):
    def measure(self, width: int, height: int) -> dict:
        command = "operator:operator/issue"
        step = {"width": width, "height": height, "url": f"{self.base}?pill-{width}#tasks/match", "wait": 1500, "probe": deck.probe(PROBE, command=command), "shot": str(OUT / f"chromium-{width}-release-pill.png")}
        OUT.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=stamps.JOBS)
        (OUT / f"chromium-{width}-release-pill.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def check(self, found: dict) -> None:
        self.assertAlmostEqual(found["right"][0], found["right"][1], delta=2, msg=found)
        self.assertAlmostEqual(found["height"][0], found["height"][1], delta=2, msg=found)
        self.assertEqual((found["tag"], found["role"], found["tabIndex"] < 0, found["cursor"]), ("SPAN", "status", True, "default"), found)
        self.assertEqual(found["inert"], {"submits": True, "still": True, "front": True, "focused": False}, found)
        self.assertIsNotNone(found["glass"], found)
        self.assertTrue(12 <= max(found["glass"]) <= 20, found)
        self.assertEqual(found["moving"], "match-drain", found)
        self.assertEqual(found["calm"], "none", found)
        self.assertEqual(found["stills"], [], found)
        self.assertGreater(found["deckKinds"], 0, found)
        self.assertEqual((found["deckDots"], found["cardDots"], found["glyphs"]), ([], [], []), found)
        self.assertFalse(found["wide"], found)

    def test_chromium_1366_the_runs_pill_lines_up_with_the_select_and_moves(self):
        self.check(self.measure(1366, 900))

    def test_chromium_390_the_runs_pill_lines_up_with_the_select_and_moves(self):
        self.check(self.measure(390, 844))


if __name__ == "__main__":
    unittest.main()
