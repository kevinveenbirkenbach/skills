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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-150-hide-cards-shots")))
PINS = [{"kind": "panel", "id": "tasks/match", "w": 12, "h": 8}]
HIDE = """(async () => {@HELPERS@@CARD@@STEPS@
  const paged = "@KEY@" === "tasks/match";
  const root = () => (paged ? document.getElementById("main") : document.querySelector('.home-tile[data-pin="panel:tasks/match"]'));
  const front = () => root() && root().querySelector(".match-deck > .match-card.front");
  const ids = () => [...root().querySelectorAll(".match-deck > .match-card.front, .match-deck-dot")].map((node) => node.dataset.card);
  const eyeHost = () => (paged ? document.getElementById("page-hidden") : document.querySelector('.home-tile[data-pin="panel:tasks/match"]'));
  const tally = () => text(eyeHost().querySelector('.hidden-eye[data-page="match"] .hidden-eye-count')) || "0";
  const eye = () => front() && front().querySelector(":scope > .match-head .match-tools > .match-veil");
  const shell = () => document.querySelector('details.funnel[data-funnel="page"]');
  const switchItem = () => (Funnel.open(Funnel.VIEW_CAT) ? shell().querySelector('[data-funnel-widget="tasks/match"][data-funnel-item="hidden-cards"]') : null);
  if (!(await until(() => eye(), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const box = eye().getBoundingClientRect();
  const face = front().getBoundingClientRect();
  const tools = [...eye().parentElement.children];
  const corner = box.right <= face.right + 0.5 && box.top >= face.top - 0.5 && tools.indexOf(eye()) === 1 && tools[0].classList.contains("match-size");
  const id = front().dataset.card;
  const before = {head: tally(), glyph: eye().querySelector("use").getAttribute("href")};
  eye().click();
  await until(() => !ids().includes(id), 4000);
  const hidden = {gone: !ids().includes(id), head: tally()};
  switchItem().click();
  await until(() => ids().includes(id), 4000);
  const pressed = switchItem().getAttribute("aria-pressed");
  shell().open = false;
  const peek = root().querySelector(`.match-deck-dot[data-card="${id}"]`);
  if (peek) {
    peek.click();
  }
  await until(() => front() && front().dataset.card === id, 4000);
  const marked = {veiled: front().dataset.veiled, glyph: eye().querySelector("use").getAttribute("href"), pressed: eye().getAttribute("aria-pressed")};
  eye().click();
  await until(() => front() && front().dataset.veiled === "false", 4000);
  switchItem().click();
  await sleep(400);
  shell().open = false;
  const unhidden = {shown: ids().includes(id), head: tally()};
  return {corner, before, hidden, pressed, marked, unhidden, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchHideCards(deck.ReleaseDeck):
    def setUp(self):
        super().setUp()
        status, _, body = self.call("PATCH", "/api/view", json.dumps({"set": {"home.pins": PINS}, "expect": {"home.pins": []}}).encode(), {**self.guard(self.host), "Content-Type": "application/json"})
        self.assertEqual(status, 200, body)

    def test_chromium_hides_shows_and_unhides_a_card_on_the_page_and_the_home_tile(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = []
        for width, height in ((1920, 1080), (390, 844)):
            for hash_ in ("tasks/match", "home"):
                steps.append({"width": width, "height": height, "url": f"{self.base}?{width}-{hash_.replace('/', '-')}#{hash_}", "wait": 1500,
                              "probe": deck.probe(HIDE, key=hash_), "shot": str(OUT / f"chromium-{width}-{hash_.replace('/', '-')}.png")})
        data = self.drive(steps, None, init=deck.INIT)
        (OUT / "chromium-hide-cards.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for step, found in zip(steps, data["results"], strict=True):
            with self.subTest(url=step["url"]):
                self.assertNotIn("error", found, found)
                self.assertTrue(found["corner"], found)
                self.assertEqual(found["before"]["glyph"], "#bi-eye", found)
                self.assertTrue(found["hidden"]["gone"], found)
                self.assertEqual(int(found["hidden"]["head"].split()[0]), int(found["before"]["head"].split()[0]) + 1, found)
                self.assertEqual(found["pressed"], "true", found)
                self.assertEqual(found["marked"], {"veiled": "true", "glyph": "#bi-eye-slash", "pressed": "true"}, found)
                self.assertTrue(found["unhidden"]["shown"], found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
