from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import test_match_release_card_e2e as deck

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-221-hidden-eye-shots")))
EYE = """(async () => {@HELPERS@@CARD@@STEPS@
  const front = () => document.querySelector("#main .match-deck > .match-card.front");
  const veil = () => front() && front().querySelector(":scope > .match-head .match-tools > .match-veil");
  const eye = () => document.querySelector('#page-hidden .hidden-eye[data-page="match"]');
  const reset = () => eye().querySelector(".hidden-eye-reset");
  const count = () => eye().querySelector(".hidden-eye-count");
  const waits = () => text(document.querySelector("#page-tools .match-bar > span.muted"));
  const read = () => ({state: eye().dataset.state, glyph: reset().querySelector("use").getAttribute("href"), eyeTip: reset().title, countShown: !count().hidden, count: text(count()), countTip: count().title, pressed: count().getAttribute("aria-pressed")});
  if (!(await until(() => veil() && eye(), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const start = {...read(), waits: waits()};
  const hid = [];
  for (const _ of [1, 2]) {
    const id = front().dataset.card;
    veil().click();
    await until(() => front() && front().dataset.card !== id, 4000);
    hid.push(id);
  }
  await sleep(300);
  const box = eye().getBoundingClientRect();
  const gear = document.getElementById("settings-open").getBoundingClientRect();
  const hidden = {...read(), waits: waits(), besideGear: box.left >= gear.right - 0.5 && Math.abs((box.top + box.bottom) / 2 - (gear.top + gear.bottom) / 2) <= 2};
  count().click();
  await until(() => eye().dataset.state === "only", 4000);
  await sleep(300);
  const only = {...read(), waits: waits(), front: front().dataset.card};
  count().click();
  await until(() => eye().dataset.state === "hidden", 4000);
  await sleep(300);
  const back = {...read(), waits: waits(), front: front().dataset.card};
  reset().click();
  await until(() => eye().dataset.state === "shown", 4000);
  await sleep(300);
  const unhidden = {...read(), waits: waits(), eyePressed: reset().getAttribute("aria-pressed")};
  reset().click();
  await until(() => eye().dataset.state === "hidden", 4000);
  await sleep(300);
  const again = {...read(), waits: waits()};
  return {start, hid, hidden, only, back, unhidden, again, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHiddenEye(deck.ReleaseDeck):
    def test_chromium_hides_two_cards_counts_two_shows_only_them_and_the_eye_shows_and_hides_them(self):
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 900, "url": f"{self.base}?eye#tasks/match", "wait": 1500, "probe": deck.probe(EYE), "shot": str(OUT / "chromium-1366-eye.png")}
        data = self.drive([step], None, init=deck.INIT)
        (OUT / "chromium-hidden-eye.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        total = int(found["start"]["waits"].split()[0])
        grey = {"state": "none", "glyph": "#bi-eye", "eyeTip": "Nothing hidden", "countShown": False, "count": "", "countTip": "Nothing hidden", "pressed": "false"}
        self.assertEqual({key: found["start"][key] for key in grey}, grey, found)
        self.assertEqual({key: found["hidden"][key] for key in ("state", "glyph", "eyeTip", "countShown", "count", "countTip", "pressed")},
                         {"state": "hidden", "glyph": "#bi-eye-slash", "eyeTip": "Unhide", "countShown": True, "count": "2", "countTip": "Unhide", "pressed": "false"}, found)
        self.assertEqual(int(found["hidden"]["waits"].split()[0]), total - 2, found)
        self.assertTrue(found["hidden"]["besideGear"], found)
        self.assertEqual((found["only"]["state"], found["only"]["count"], found["only"]["pressed"], found["only"]["waits"]), ("only", "2", "true", "2 cards wait"), found)
        self.assertIn(found["only"]["front"], found["hid"], found)
        self.assertEqual((found["back"]["state"], found["back"]["pressed"], int(found["back"]["waits"].split()[0])), ("hidden", "false", total - 2), found)
        self.assertNotIn(found["back"]["front"], found["hid"], found)
        self.assertEqual({key: found["unhidden"][key] for key in ("state", "glyph", "eyeTip", "countShown", "count", "eyePressed")},
                         {"state": "shown", "glyph": "#bi-eye", "eyeTip": "Hide again", "countShown": True, "count": "2", "eyePressed": "true"}, found)
        self.assertEqual(int(found["unhidden"]["waits"].split()[0]), total, found)
        self.assertEqual((found["again"]["state"], found["again"]["count"], int(found["again"]["waits"].split()[0])), ("hidden", "2", total - 2), found)
        self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
