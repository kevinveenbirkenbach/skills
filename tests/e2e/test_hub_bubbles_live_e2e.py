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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-bubbles-live-shots")))
SENDERS = ["Stage", "Docs", "Build", "Team", "Cosmos", "Store"]
CAP = 1
AGENTS = 3
LATE_TICKS = 50
SLACK_TICKS = 20
GUARD = """() => {
  window.e2eRejections = [];
  window.addEventListener("unhandledrejection", (event) => window.e2eRejections.push(String((event.reason && event.reason.stack) || event.reason)));
  const fetched = window.fetch.bind(window);
  let open = 0;
  window.e2eTicks = 0;
  setInterval(() => {
    window.e2eTicks += open ? 0 : 1;
  }, 100);
  window.fetch = async (input, init) => {
    if (window.e2eOffline && String(input).includes("/api/state")) {
      throw new Error("offline");
    }
    open += 1;
    try {
      return await fetched(input, init);
    } finally {
      open -= 1;
    }
  };
  try {
    localStorage.setItem("kvb-orchestrator.radio", JSON.stringify({mode: "auto"}));
  } catch (error) {
    return;
  }
}"""
PROBE = """(async () => {@HELPERS@
  const keys = @KEYS@;
  const toggle = document.getElementById("bubbles-toggle");
  const layer = document.getElementById("bubbles");
  const live = () => all(".speech-bubble:not(.leaving)", layer);
  const log = [];
  let most = 0;
  new MutationObserver((records) => {
    for (const record of records) {
      const nodes = [...record.addedNodes].filter((node) => node instanceof Element && node.matches(".speech-bubble"));
      const changed = record.type === "attributes" && record.target.matches(".speech-bubble") ? [record.target] : [];
      [...nodes, ...changed].forEach((node) => log.push({t: performance.now(), tick: window.e2eTicks, who: node.dataset.who || null, state: node.dataset.state || null}));
    }
    most = Math.max(most, live().length);
  }).observe(layer, {subtree: true, childList: true, attributes: true, attributeFilter: ["data-state", "class"]});
  const cue = (word) => fetch("/api/tts", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({text: word, voice: ""}), cache: "no-store"});
  const poll = () => window.dispatchEvent(new Event("focus"));
  const lost = () => text(document.getElementById("updated")).startsWith("No connection");
  const cleared = () => until(() => !layer.querySelector(".speech-bubble"), 30000);
  document.dispatchEvent(new PointerEvent("pointerdown", {bubbles: true}));
  if (toggle.getAttribute("aria-pressed") !== "true") {
    toggle.click();
  }
  const on =Boolean(await until(() => toggle.getAttribute("aria-pressed") === "true" && !layer.hidden, 8000));
  await rest();
  poll();
  await rest();
  const loaded = log.length;
  window.e2eOffline = true;
  poll();
  await e2eWaits.until(lost, 8000);
  await cue("e2e-backlog");
  poll();
  await rest();
  const offline = lost();
  window.e2eOffline = false;
  poll();
  await e2eWaits.until(() => !lost(), 8000);
  await rest();
  poll();
  await rest();
  const resumed = log.length - loaded;
  let from = log.length;
  await cue("e2e-live");
  poll();
  await until(() => [keys.Stage, keys.Docs, keys.Build].every((who) => log.slice(from).some((entry) => entry.who === who && entry.state === "quiet")), 20000);
  const classes = Object.fromEntries(["Stage", "Docs", "Build"].map((name) => [name, log.slice(from).some((entry) => entry.who === keys[name] && entry.state === "quiet")]));
  await cleared();
  most = 0;
  from = log.length;
  await cue("e2e-burst");
  poll();
  const agents = () => new Set(log.slice(from).filter((entry) => entry.state === "quiet").map((entry) => entry.who)).size;
  await e2eWaits.until(agents, 12000);
  await e2eWaits.until(() => agents() === Object.keys(keys).length, 12000);
  const burst = {most, agents: agents()};
  toggle.click();
  await until(() => toggle.getAttribute("aria-pressed") === "false", 8000);
  toggle.click();
  await until(() => toggle.getAttribute("aria-pressed") === "true", 8000);
  await cleared();
  const timed = async (word) => {
    const start = log.length;
    await cue(word);
    performance.clearResourceTimings();
    const [asked, tick] = [performance.now(), window.e2eTicks];
    poll();
    const spoke = await until(() => log.slice(start).find((entry) => entry.who === keys.Docs && entry.state === "speaking"), 20000);
    const quiet = log.slice(start).filter((entry) => entry.state === "quiet" && spoke && entry.t <= spoke.t);
    const fetches = performance.getEntriesByType("resource").filter((entry) => /\\/api\\/(state|tts)/.test(entry.name)).map((entry) => [entry.name.includes("/api/tts") ? "tts" : "state", Math.round(entry.startTime - asked), Math.round(entry.requestStart - entry.startTime), Math.round(entry.responseEnd - entry.startTime)]);
    await cleared();
    return {delay: spoke ? Math.round(spoke.t - asked) : null, ticks: spoke ? spoke.tick - tick : null, firstQuiet: quiet.length ? Math.round(quiet[0].t - asked) : null, quietBefore: new Set(quiet.map((entry) => entry.who)).size, fetches};
  };
  const speech = await timed("e2e-speech");
  const alone = await timed("e2e-alone");
  return {on, loaded, offline, resumed, classes, burst, speech, alone, rejections: window.e2eRejections};
})()"""


@unittest.skipUnless(
    shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium"
)
class TestLiveBubbles(HubCase):
    drive = base.OrchestratorE2ECase.drive
    beside = base.OrchestratorE2ECase.beside

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        claims = {
            f"work/s{index}/claim.json": {
                "office": f"work/s{index}",
                "session": f"s{index}",
                "runtime": "claude",
                "name": name,
                "since": iso(now - 7200),
                "beat": now - 60,
                "work": "x",
            }
            for index, name in enumerate(SENDERS[:2], start=2)
        }
        backlog = [
            {
                "ts": now - 5,
                "from": name,
                "to": [],
                "text": f"backlog from {name}",
                "class": "broadcast",
                "v": 2,
            }
            for name in SENDERS
        ]
        self.write_council({**claims, "news.jsonl": self.jsonl(backlog)})
        self.keys = {row["from"]: row["source"] for row in self.snapshot()["radio"]}
        self.host_cpu(95.0, 0)
        self.beside(lambda: self.host_cpu(95.0, 0))
        hub = self.httpd.hub
        spoken = base.tone(1, 8000)
        cues = {
            "e2e-backlog": [
                ("post", "Stage", ["Docs"], "posted while the page was offline"),
                ("broadcast", "Docs", [], "broadcast while the page was offline"),
            ],
            "e2e-live": [
                ("post", "Stage", ["Docs"], "rebase please, the gate is red"),
                ("broadcast", "Docs", [], "docs are green for everyone"),
                ("newsletter", "Build", [], "build cache trimmed"),
            ],
            "e2e-burst": [
                ("post", SENDERS[index % len(SENDERS)], ["Stage"], f"burst row {index}")
                for index in range(30)
            ],
            "e2e-speech": [
                *(
                    ("post", SENDERS[at], ["Docs"], f"silent row {index}")
                    for index, at in enumerate((0, 2, 3, 4, 5) * 2)
                ),
                ("security", "Docs", [], "Disk almost full on the build host"),
            ],
            "e2e-alone": [
                ("security", "Docs", [], "Disk almost full on the backup host"),
            ],
        }

        def synthesize(body: bytes, admit: Callable[[str], None]) -> bytes:
            word = json.loads(body)["text"]
            if word in cues:
                stamp = time.time()
                rows = [
                    {
                        "ts": stamp - (len(cues[word]) - 1 - index) / 1000,
                        "from": sender,
                        "to": to,
                        "text": text,
                        "class": cls,
                        "v": 2,
                    }
                    for index, (cls, sender, to, text) in enumerate(cues[word])
                ]
                with (self.council / "news.jsonl").open(
                    "a", encoding="utf-8"
                ) as handle:
                    handle.write(self.jsonl(rows))
            else:
                admit(word)
            return spoken

        patch = mock.patch.object(hub.speech, "synthesize", synthesize)
        patch.start()
        self.addCleanup(patch.stop)
        self.base = f"http://localhost:{self.port}/"

    def steps(self, browser: str) -> list[dict]:
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace(
            "@KEYS@", json.dumps(self.keys)
        )
        return [
            {
                "width": width,
                "height": height,
                "url": f"{self.base}?{width}#stream",
                "probe": probe,
                "shot": str(OUT / f"{browser}-{width}-live-bubbles.png"),
                "gesture": True,
            }
            for width, height in base.WIDTHS
        ]

    def check(self, data: dict) -> None:
        self.assertEqual(len(data["results"]), len(base.WIDTHS), data)
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.check_width(found)

    def check_width(self, found: dict) -> None:
        self.assertNotIn("error", found, found)
        self.assertTrue(found["on"], found)
        self.assertEqual(
            (found["loaded"], found["offline"], found["resumed"]), (0, True, 0), found
        )
        self.assertEqual(
            found["classes"], {"Stage": True, "Docs": True, "Build": True}, found
        )
        self.assertTrue(
            found["burst"]["most"] <= CAP and found["burst"]["agents"] >= AGENTS, found
        )
        speech, alone = found["speech"], found["alone"]
        self.assertEqual((speech["quietBefore"], alone["quietBefore"]), (0, 0), found)
        self.assertIsNotNone(speech["ticks"], found)
        self.assertIsNotNone(alone["ticks"], found)
        self.assertLess(speech["ticks"], LATE_TICKS, found)
        self.assertLess(alone["ticks"], LATE_TICKS, found)
        self.assertLess(speech["ticks"] - alone["ticks"], SLACK_TICKS, found)
        self.assertEqual(found["rejections"], [], found)

    def test_chromium_bubbles_every_live_row_but_no_backlog_caps_a_burst_and_never_delays_speech(
        self,
    ):
        data = self.drive(self.steps("chromium"), None, init=GUARD)
        (OUT / "chromium-live-bubbles.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8"
        )
        self.assertEqual(data["errors"], [])
        self.check(data)

    def test_firefox_bubbles_every_live_row_but_no_backlog_caps_a_burst_and_never_delays_speech(
        self,
    ):
        data = self.drive(
            self.steps("firefox"),
            None,
            "bidi.mjs",
            os.environ.get("FIREFOX", "firefox"),
            init=GUARD,
        )
        (OUT / "firefox-live-bubbles.json").write_text(
            json.dumps(data, indent=1), encoding="utf-8"
        )
        self.assertEqual(
            [error for error in data["errors"] if "/favicon.ico" not in error], []
        )
        self.check(data)


if __name__ == "__main__":
    unittest.main()
