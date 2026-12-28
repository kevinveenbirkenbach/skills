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
import test_home_bookmarks_e2e as bm
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-059-shots")))
INIT = """() => {
  window.e2eViolations = [];
  document.addEventListener("securitypolicyviolation", (event) => window.e2eViolations.push(`${event.violatedDirective} ${event.blockedURI}`));
  window.e2eHidden = false;
  Object.defineProperty(Document.prototype, "hidden", {configurable: true, get: () => window.e2eHidden});
  window.e2eAudio = {starts: 0, stops: 0};
  const start = OscillatorNode.prototype.start;
  const stop = OscillatorNode.prototype.stop;
  OscillatorNode.prototype.start = function (...args) { window.e2eAudio.starts += 1; return start.apply(this, args); };
  OscillatorNode.prototype.stop = function (...args) { window.e2eAudio.stops += 1; return stop.apply(this, args); };
}"""
POLLS = """(async () => {@HELPERS@
  await streamShowsAll();
  const list = await until(() => document.querySelector('#main [data-panel="stream"]') && document.querySelector('#main [data-panel="stream"] li.entry') ? document.querySelector('#main [data-panel="stream"]') : null, 10000);
  if (!list) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
  const first = list.querySelector("li.entry");
  let replaced = 0;
  new MutationObserver((records) => { replaced += records.length; }).observe(list, {childList: true});
  await dwell(11500, "one read of the state every 10 s and three of the stream every 3 s pass meanwhile, and the rows have to stay");
  const kept = {connected: first.isConnected, replaced};
  kept.rows = (await pagedAll(() => all('#main [data-panel="stream"] li.entry').map((node) => node.dataset.item || text(node)))).length;
  await rest();
  const note = document.getElementById("sky-note");
  let sky = 0;
  new MutationObserver((records) => { sky += records.length; }).observe(note, {childList: true, characterData: true, subtree: true});
  window.e2eHidden = true;
  document.dispatchEvent(new Event("visibilitychange"));
  await dwell(11500, "a hidden page would draw the sky with the read of the state that comes every 10 s");
  const hidden = sky;
  window.e2eHidden = false;
  document.dispatchEvent(new Event("visibilitychange"));
  await need("the sky drawn again once the page shows", () => sky > hidden);
  return {kept, hidden, shown: sky - hidden, violations: window.e2eViolations};
})()"""
MUSIC = """(async () => {@HELPERS@
  const audio = () => ({...window.e2eAudio});
  const toggle = () => document.querySelector(".radio-music .music-on");
  const knob = () => document.querySelector('.radio-music input[aria-label="Overall volume"]');
  const shown = () => text(knob().parentElement.querySelector(".knob-value"));
  const save = async (on, volume) => {
    if (!toggle()) {
      await radioDevice();
      await rest();
    }
    if (!(await until(() => toggle() && knob(), 5000))) {
      return false;
    }
    if (toggle().getAttribute("aria-pressed") !== String(on)) {
      toggle().click();
      if (!(await until(() => toggle().getAttribute("aria-pressed") === String(on), 8000))) {
        return false;
      }
    }
    if (shown() !== volume.toFixed(2)) {
      knob().value = String(volume);
      knob().dispatchEvent(new Event("change", {bubbles: true}));
      return Boolean(await until(() => shown() === volume.toFixed(2), 8000));
    }
    return true;
  };
  const before = audio();
  const on = await save(true, 0.5);
  const started = await until(() => window.e2eAudio.starts >= before.starts + 4, 8000);
  const loud = audio();
  const quiet = await save(true, 0);
  await rest();
  await need("the stop of the four voices", () => window.e2eAudio.stops >= loud.stops + 4);
  const stopped = audio();
  await dwell(6000, "music that still ran would start its next note 2.4 to 8.5 s after the last one");
  const later = audio();
  const rose = await save(true, 0.5);
  const restarted = await until(() => window.e2eAudio.starts >= later.starts + 4, 8000);
  const off = await save(false, 0.5);
  return {saved: [on, quiet, rose, off], started: Boolean(started), restarted: Boolean(restarted), before, loud, stopped, later, violations: window.e2eViolations};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestPollCost(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"news.jsonl": self.jsonl([{"ts": now - 60 * n, "from": "One", "to": [], "text": f"row {n}"} for n in range(1, 6)])})
        self.page_url = f"http://localhost:{self.port}/"

    def test_chromium_keeps_stream_rows_across_polls_stops_the_sky_hidden_and_the_music_at_level_zero_at_three_widths(self):
        steps = []
        for width, height in base.WIDTHS:
            at = {"width": width, "height": height}
            shot = OUT / f"chromium-{width}"
            steps += [
                {**at, "url": f"{self.page_url}?{width}-clear#stream", "probe": bm.CLEAR, "shot": None},
                {**at, "url": f"{self.page_url}?{width}#stream", "probe": probe(POLLS), "shot": f"{shot}-stream.png"},
                {**at, "url": None, "wait": 0, "probe": probe(MUSIC), "shot": None},
            ]
        data = self.drive(steps, None, init=INIT)
        (OUT / "chromium-poll-cost.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            _, polls, music = next(results), next(results), next(results)
            with self.subTest(width=width):
                self.assertNotIn("error", polls, polls)
                self.assertEqual((polls["kept"]["connected"], polls["kept"]["replaced"]), (True, 0), polls)
                self.assertGreaterEqual(polls["kept"]["rows"], 5, polls)
                self.assertEqual(polls["hidden"], 0, polls)
                self.assertGreaterEqual(polls["shown"], 1, polls)
                self.assertEqual(polls["violations"], [])
                self.assertEqual(music["saved"], [True, True, True, True], music)
                self.assertTrue(music["started"], music)
                self.assertGreaterEqual(music["stopped"]["stops"] - music["loud"]["stops"], 4, music)
                self.assertEqual(music["later"]["starts"], music["stopped"]["starts"], music)
                self.assertTrue(music["restarted"], music)
                self.assertEqual(music["violations"], [])


if __name__ == "__main__":
    unittest.main()
