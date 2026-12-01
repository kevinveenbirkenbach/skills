"""Requirement 106 in Chromium: the arrows scroll and switch the front card's files, Tab closes one, Shift+D only on the release card."""

from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import test_match_release_card_e2e as released

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-106-shots"))
KEYS = """(async () => {@HELPERS@@CARD@@STEPS@
  const press = (name, shift) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, shiftKey: shift, bubbles: true, cancelable: true}));
  const tally = () => text(document.querySelector("#main .match-tally"));
  const only = async (index) => {
    all(".match-file", card()).forEach((file, at) => {
      file.open = at === index;
    });
    await sleep(200);
  };
  await screenShown(8000);
  if (!(await until(card, 8000)) || (card().dataset.card !== "@COMMIT@" && !(await pick("@COMMIT@")))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(500);
  const found = {files: all(".match-file", card()).map((file) => file.dataset.path), tally: tally()};
  await only(1);
  press("ArrowRight", false);
  await sleep(400);
  found.next = opened();
  await only(1);
  press("ArrowLeft", false);
  await sleep(400);
  found.previous = opened();
  press("Tab", false);
  await sleep(300);
  found.closed = opened();
  press("Tab", true);
  await sleep(300);
  found.reopened = opened();
  body().scrollTop = 0;
  press("ArrowDown", false);
  await sleep(700);
  found.down = body().scrollTop;
  press("ArrowUp", false);
  await sleep(700);
  found.up = body().scrollTop;
  press("D", true);
  await sleep(400);
  found.stayed = [card().dataset.card, tally(), window.e2eSubmits.length];
  if (!(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  const risk = () => document.querySelector('#main .match-decision[data-card="@RED@"] .match-accept-risk');
  const release = () => document.querySelector("#main .match-release");
  found.before = [risk().getAttribute("aria-pressed"), release().disabled];
  press("ArrowRight", false);
  press("ArrowLeft", false);
  await sleep(600);
  found.arrows = [releasing(), window.e2eSubmits.length];
  press("D", true);
  await until(() => risk() && risk().getAttribute("aria-pressed") === "true", 4000);
  await sleep(1500);
  found.after = [risk().getAttribute("aria-pressed"), release().disabled, releasing(), window.e2eSubmits.length];
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchKeys(released.ReleaseDeck):
    def test_chromium_arrows_scroll_and_switch_files_tab_closes_and_shift_d_accepts_only_on_the_release_card(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}-keys#tasks/match", "wait": 1500, "shot": str(OUT / f"chromium-{width}-keys.png"),
                  "probe": released.probe(KEYS, commit=f"review:{self.commit}", red=f"review:{self.red}")} for width, height in ((390, 844), (1920, 1080))]
        data = self.drive(steps, None, init=released.INIT)
        (OUT / "chromium-keys.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(((390, 844), (1920, 1080)), data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                first, second, third = found["files"]
                self.assertEqual(found["tally"], "0", found)
                self.assertIn(third, found["next"], found)
                self.assertNotIn(second, found["next"], found)
                self.assertIn(first, found["previous"], found)
                self.assertNotIn(first, found["closed"], found)
                self.assertIn(first, found["reopened"], found)
                self.assertGreater(found["down"], 0, found)
                self.assertLess(found["up"], found["down"], found)
                self.assertEqual(found["stayed"], [f"review:{self.commit}", "0", 0], found)
                self.assertEqual(found["before"], ["false", True], found)
                self.assertEqual(found["arrows"], [True, 0], found)
                self.assertEqual(found["after"], ["true", False, True, 0], found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
