from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_browser import needs_chromium, shots

OUT = shots("hub-stream-signs-shots")
INIT = """() => {
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (!String(path).startsWith("/api/events")) {
      return send(path, init);
    }
    if (location.search === "?hangs") {
      return new Promise(() => {});
    }
    return location.search === "?gone" && !window.e2eBack ? Promise.reject(new TypeError("Failed to fetch")) : send(path, init);
  };
}"""
PROBE = """(async () => {@HELPERS@
  const title = () => text(document.querySelector('[data-panel="stream"] .empty h2') || document.createElement("p"));
  const shown = Boolean(await until(() => title() === @TITLE@, 15000));
  const first = title();
  await e2eWaits.until(() => title() !== first, 4000);
  const later = title();
  window.e2eBack = true;
  const back = @BACK@ && Boolean(await until(() => text(document.querySelector('#main [data-panel="stream"]')).includes("rebase please") && !title(), 15000));
  return {shown, first, later, back};
})()"""


@needs_chromium
class TestStreamSigns(base.OrchestratorE2ECase):
    def signs(self, how: str, title: str, back: str) -> dict:
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@TITLE@", json.dumps(title)).replace("@BACK@", back)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{how}#stream", "probe": probe, "shot": str(OUT / f"{how}.png")}
        data = self.drive([step], self.authenticator(), init=INIT)
        self.assertEqual(data["errors"], [])
        return data["results"][0]

    def test_chromium_says_that_the_stream_loads_from_the_first_moment_on(self):
        self.assertEqual(self.signs("hangs", "Loading …", "false"), {"shown": True, "first": "Loading …", "later": "Loading …", "back": False})

    def test_chromium_says_that_the_connection_is_gone_and_shows_the_entries_once_it_is_back(self):
        self.assertEqual(self.signs("gone", "No connection", "true"), {"shown": True, "first": "No connection", "later": "No connection", "back": True})


if __name__ == "__main__":
    unittest.main()
