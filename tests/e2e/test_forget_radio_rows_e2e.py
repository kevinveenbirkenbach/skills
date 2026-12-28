from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-193-shots")))
CUE = "e2e-forget"
OLD, FRESH = "zebra", "falcon"
AGE = 120
SPY = """() => {
  window.e2eSpoken = [];
  const fetched = window.fetch.bind(window);
  window.fetch = (input, init) => {
    if (String(input && input.url ? input.url : input) === "/api/tts" && init && typeof init.body === "string") {
      window.e2eSpoken.push(JSON.parse(init.body).text);
    }
    return fetched(input, init);
  };
}"""
CLOCK = """(async () => {@HELPERS@
  const device = await radioDevice();
  const notify = device ? await until(() => device.querySelector("details.radio-notify"), 8000) : null;
  if (!notify) {
    return {error: "no notifications fold"};
  }
  if (!notify.open) {
    notify.querySelector("summary").click();
    await rest();
  }
  const clock = () => notify.querySelector(".notify-forget");
  if (!(await until(clock, 8000))) {
    return {error: "no clock button"};
  }
  const minutes = (button) => Number((/\\d+/.exec(text(button)) || ["NaN"])[0]);
  const before = minutes(clock());
  clock().click();
  const dial = await until(() => document.querySelector('.sheet-box .forget-sheet [role="slider"]'), 4000);
  if (!dial) {
    return {before, error: "no dial sheet"};
  }
  const opened = {min: Number(dial.getAttribute("aria-valuemin")), now: Number(dial.getAttribute("aria-valuenow"))};
  dial.focus();
  dial.dispatchEvent(new KeyboardEvent("keydown", {key: "Home", bubbles: true, cancelable: true}));
  const picked = Number(dial.getAttribute("aria-valuenow"));
  document.querySelector(".sheet-box .forget-save").click();
  const saved = await until(() => clock() && minutes(clock()) !== before, 20000);
  return {before, opened, picked, after: saved ? minutes(clock()) : null};
})()"""
QUEUED = """(async () => {@HELPERS@
  const layer = document.getElementById("bubbles");
  if (!(await until(() => document.getElementById("bubbles-toggle").getAttribute("aria-pressed") === "true" && !layer.hidden, 8000))) {
    return {error: "bubbles stay off"};
  }
  const shown = new Set();
  const watch = window.setInterval(() => all(".speech-bubble", layer).forEach((node) => shown.add(text(node).toLowerCase())), 100);
  await fetch("/api/tts", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({text: "@CUE@", voice: ""}), cache: "no-store"});
  window.dispatchEvent(new Event("focus"));
  const heard = (word) => window.e2eSpoken.some((line) => String(line).toLowerCase().includes(word)) || [...shown].some((line) => line.includes(word));
  const fresh = Boolean(await until(() => heard("@FRESH@"), 20000));
  await dwell(3000, "a row the queue kept by mistake would be spoken or shown after the fresh one");
  window.clearInterval(watch);
  const mark = (word) => ({spoken: window.e2eSpoken.some((line) => String(line).toLowerCase().includes(word)), shown: [...shown].some((line) => line.includes(word))});
  return {fresh, old: mark("@OLD@"), young: mark("@FRESH@")};
})()""".replace("@CUE@", CUE).replace("@OLD@", OLD).replace("@FRESH@", FRESH)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestForgetRadioRows(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.claim("s1", "Skills session")
        self.write_council({"work/s2/claim.json": {"office": "work/s2", "session": "s2", "runtime": "claude", "name": "Stage", "since": iso(now - 7200), "beat": now - 60, "work": "x"}})
        hub = self.httpd.hub
        held = hub.settings.get()
        hub.settings.put({**held, "bubbles": True, "channels": {**held["channels"], "aloud": True}}, held)

        def synthesize(body: bytes, admit: Callable[[str], None]) -> bytes:
            if json.loads(body)["text"] == CUE:
                stamp = time.time()
                rows = [
                    {"ts": stamp - AGE, "from": "Stage", "to": [], "text": f"{OLD.capitalize()} the logs rotated an hour ago", "class": "broadcast", "v": 2},
                    {"ts": stamp, "from": "Stage", "to": [], "text": f"{FRESH.capitalize()} the gate is green now", "class": "broadcast", "v": 2},
                ]
                with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(self.jsonl(rows))
            return base.tone(1, 8000)

        patch = mock.patch.object(hub.speech, "synthesize", synthesize)
        patch.start()
        self.addCleanup(patch.stop)

    def test_chromium_sets_one_minute_on_the_clock_and_an_old_row_is_neither_spoken_nor_shown(self):
        page = f"http://localhost:{self.port}/?forget#radio"
        steps = [
            {"width": 1366, "height": 900, "url": page, "probe": CLOCK.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-forget-clock.png"), "gesture": True},
            {"width": 1366, "height": 900, "url": None, "wait": 0, "probe": QUEUED.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-forget-queue.png"), "gesture": True},
        ]
        saved = self.httpd.hub.settings.get()["forget"]
        data = self.drive(steps, self.authenticator(), init=SPY)
        (OUT / "chromium-forget-radio-rows.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        clock, queued = data["results"]
        for found in (clock, queued):
            self.assertNotIn("error", found, found)
        self.assertEqual((clock["before"], clock["opened"]["now"]), (saved // 60, saved // 60), clock)
        self.assertEqual(clock["picked"], clock["opened"]["min"], clock)
        self.assertEqual(self.httpd.hub.settings.get()["forget"], clock["picked"] * 60)
        self.assertEqual(clock["after"], clock["picked"], clock)
        self.assertLess(clock["picked"] * 60, AGE, clock)
        self.assertLess(AGE, saved, clock)
        self.assertTrue(queued["fresh"], queued)
        self.assertEqual(queued["old"], {"spoken": False, "shown": False}, queued)


if __name__ == "__main__":
    unittest.main()
