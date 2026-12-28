from __future__ import annotations

import itertools
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "stream-backoff-shots")))
NEWS = "backoff change arrived"
QUIET_CALLS = 9
TICK_MS = 3000
INIT = """() => {
  window.e2eTicks = 0;
  const realInterval = window.setInterval;
  window.setInterval = (callback, delay, ...rest) => realInterval.call(window, delay === @TICK@ ? () => {
    window.e2eTicks += 1;
    callback();
  } : callback, delay, ...rest);
}""".replace("@TICK@", str(TICK_MS))
FLOW = """(async () => {@HELPERS@
  if (!(await screenShown(8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await streamShowsAll();
  await rest();
  const calls = [];
  const send = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    if (!String(path).startsWith("/api/events")) {
      return send(path, init);
    }
    const call = {at: Date.now(), tick: window.e2eTicks, answered: null, status: 0};
    calls.push(call);
    const response = await send(path, init);
    Object.assign(call, {status: response.status, answered: window.e2eTicks});
    return response;
  };
  const changed = await until(() => calls.find((call, index) => index > 0 && call.status === 200 && calls[index - 1].status === 304), 90000);
  await e2eWaits.until(() => calls[calls.indexOf(changed) + 1], 10000);
  return {calls, changed: Boolean(changed)};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestStreamBackoff(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.changed_at: list[float] = []
        self.change_after_quiet_calls()

    def change_after_quiet_calls(self) -> None:
        hub = self.httpd.hub
        built = hub.events
        count = [0]
        lock = threading.Lock()

        def events(query: dict[str, list[str]]) -> dict:
            with lock:
                count[0] += 1
                if count[0] == QUIET_CALLS:
                    self.change()
            return built(query)

        patch = mock.patch.object(type(hub), "events", lambda _hub, query: events(query))
        patch.start()
        self.addCleanup(patch.stop)

    def change(self) -> None:
        now = time.time()
        self.changed_at.append(now)
        with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(self.jsonl([{"ts": now, "from": "Docs", "to": [], "text": NEWS, "class": "newsletter", "v": 2}]))
        line = {"type": "user", "sessionId": "s1", "timestamp": iso(now), "message": {"role": "user", "content": NEWS}}
        with (self.projects / "-repo" / "s1.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(self.jsonl([line]))

    def test_chromium_halves_quiet_event_polls_and_polls_every_tick_after_a_change(self):
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?backoff#stream", "probe": FLOW.replace("@HELPERS@", base.HELPERS), "shot": self.shot("stream-backoff")}
        data = self.drive([step], self.authenticator(), init=INIT)
        (OUT / "chromium-backoff.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        result = data["results"][0]
        self.assertNotIn("error", result, result)
        self.assertTrue(result["changed"], result)
        self.assertEqual(len(self.changed_at), 1, result)
        calls = result["calls"]
        first = next(index for index, call in enumerate(calls) if index > 0 and call["status"] == 200 and calls[index - 1]["status"] == 304)
        quiet = [later["tick"] - earlier["tick"] for earlier, later in itertools.pairwise(calls[: first + 1]) if earlier["status"] == 304]
        self.assertGreaterEqual(len(quiet), 2, calls)
        self.assertTrue(all(ticks >= 2 for ticks in quiet), calls)
        asked = next(call for call in reversed(calls) if call["at"] / 1000 <= self.changed_at[0])
        self.assertLessEqual(calls[first]["tick"] - asked["tick"], 2, calls)
        self.assertGreater(len(calls), first + 1, calls)
        self.assertLessEqual(calls[first + 1]["tick"] - calls[first]["answered"], 1, calls)


if __name__ == "__main__":
    unittest.main()
