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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-bubble-orbit-shots")))
WINDOWS = ((1920, 1080), (1366, 768), (390, 844))
CUE = "e2e-orbit"
SPEAKERS = ("Stage", "Docs", "Quality")
SAID = "the build host is almost full so rotate the logs and retry the gate before the next push"
SILENT = """() => {
  try {
    localStorage.setItem("kvb-orchestrator.radio", JSON.stringify({mode: "silence", classes: ["mayday", "security"], muted: []}));
  } catch (error) {
    return;
  }
}"""
PROBE = """(async () => {@HELPERS@
  const layer = document.getElementById("bubbles");
  const toggle = document.getElementById("bubbles-toggle");
  const faces = () => all(".orbit-face:not(.leaving)", layer);
  const live = () => all(".speech-bubble:not(.leaving):not([data-vanishing])", layer).filter((node) => node.dataset.anchored === "true");
  const middle = (box) => ({x: box.left + box.width / 2, y: box.top + box.height / 2});
  const poll = () => window.dispatchEvent(new Event("focus"));
  const scene = () => {
    const centre = layer.querySelector(".bubble-orbit").getBoundingClientRect();
    const front = faces().find((node) => node.dataset.front === "true") || null;
    const box = front ? front.getBoundingClientRect() : null;
    return {
      faces: faces().map((node) => {
        const at = middle(node.getBoundingClientRect());
        return {who: node.dataset.who, front: node.dataset.front, label: node.getAttribute("aria-label"), reach: Math.round(Math.hypot(at.x - centre.left, at.y - centre.top)), x: Math.round(at.x), y: Math.round(at.y)};
      }),
      turning: getComputedStyle(layer.querySelector(".orbit-ring")).animationName,
      bubbles: all(".speech-bubble:not(.leaving):not([data-vanishing])", layer).map((node) => {
        const rect = node.getBoundingClientRect();
        const tail = parseFloat(getComputedStyle(node).getPropertyValue("--tail"));
        const tip = {x: rect.left + tail, y: rect.top - 10};
        return {
          who: node.dataset.who, state: node.dataset.state, anchored: node.dataset.anchored, words: Number(node.dataset.words), text: node.querySelector(".bubble-words").textContent,
          inside: rect.left >= 0 && rect.top >= 0 && rect.right <= innerWidth && rect.bottom <= innerHeight, bottom: Math.round(innerHeight - rect.bottom),
          tip: box ? {dx: Math.round(Math.abs(tip.x - (box.left + box.width / 2))), dy: Math.round(Math.abs(tip.y - box.bottom))} : null,
        };
      }),
      bar: Boolean(layer.querySelector(".bubble-bar")),
      window: [innerWidth, innerHeight],
    };
  };
  if (toggle.getAttribute("aria-pressed") !== "true") {
    toggle.click();
  }
  if (!(await until(() => toggle.getAttribute("aria-pressed") === "true" && !layer.hidden, 8000))) {
    return {error: "bubbles stay off"};
  }
  await rest();
  poll();
  await rest();
  await fetch("/api/tts", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({text: "@CUE@", voice: ""}), cache: "no-store"});
  poll();
  if (!(await until(() => faces().length === 3 && live().length === 1, 20000))) {
    return {error: "no orbit", shown: scene()};
  }
  await rest();
  const orbit = scene();
  const sampled = faces().filter((node) => node.dataset.front !== "true").map((node) => [node.dataset.who, middle(node.getBoundingClientRect())]);
  const steps = () => sampled.map(([who, at]) => {
    const node = faces().find((face) => face.dataset.who === who);
    const now = node ? middle(node.getBoundingClientRect()) : at;
    return Math.round(Math.hypot(now.x - at.x, now.y - at.y));
  });
  const moved = await need("a waiting face that moved on its ring", () => {
    const found = steps();
    return found.some((step) => step >= 1) && found;
  });
  const waiting = faces().find((node) => node.dataset.front !== "true");
  if (!waiting) {
    return {error: "nobody left in the ring", orbit};
  }
  const picked = waiting.dataset.who;
  const hit = document.elementFromPoint(...Object.values(middle(waiting.getBoundingClientRect())));
  const clickable = Boolean(hit && hit.closest(".orbit-face") === waiting);
  waiting.click();
  const shown = Boolean(await until(() => live().length === 1 && live()[0].dataset.who === picked, 3000));
  const pick = scene();
  const skip = live()[0].querySelector("button.notice-close");
  skip.click();
  const gone = Boolean(await until(() => !live().some((node) => node.dataset.who === picked) && !faces().some((node) => node.dataset.who === picked), 3000));
  return {orbit, moved, picked, clickable, shown, pick, gone};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestBubbleOrbit(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.claim("s1", "Skills session")
        self.write_council({
            f"work/s{index}/claim.json": {"office": f"work/s{index}", "session": f"s{index}", "runtime": "claude", "name": name, "since": iso(now - 7200), "beat": now - 60, "work": "x"}
            for index, name in enumerate(SPEAKERS, start=2)
        })
        hub = self.httpd.hub
        hub.settings.put({**hub.settings.get(), "bubbles": True}, hub.settings.get())

        def synthesize(body: bytes, admit: Callable[[str], None]) -> bytes:
            if json.loads(body)["text"] == CUE:
                stamp = time.time()
                rows = [{"ts": stamp - index / 1000, "from": name, "to": [], "text": f"{name}: {SAID}", "class": "broadcast", "v": 2} for index, name in enumerate(SPEAKERS)]
                with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(self.jsonl(rows))
            return base.tone(1, 8000)

        patch = mock.patch.object(hub.speech, "synthesize", synthesize)
        patch.start()
        self.addCleanup(patch.stop)
        self.base = f"http://{self.host}/"

    def steps(self) -> list[dict]:
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@CUE@", CUE)
        return [
            {"width": width, "height": height, "url": f"{self.base}?orbit-{width}#stream", "probe": probe, "shot": str(OUT / f"chromium-{width}-bubble-orbit.png")}
            for width, height in WINDOWS
        ]

    def check(self, found: dict) -> None:
        self.assertNotIn("error", found, found)
        orbit = found["orbit"]
        self.assertFalse(orbit["bar"], orbit)
        self.assertEqual(len({face["who"] for face in orbit["faces"]}), 3, orbit)
        self.assertEqual([face["front"] for face in orbit["faces"]].count("true"), 1, orbit)
        for face in orbit["faces"]:
            self.assertTrue(face["label"].endswith(": show the message"), face)
            if face["front"] != "true":
                self.assertTrue(30 <= face["reach"] <= 38, face)
        self.assertEqual(orbit["turning"], "orbit-sway", orbit)
        self.assertTrue(any(step >= 1 for step in found["moved"]), found["moved"])
        for scene in (orbit, found["pick"]):
            self.assertEqual(len(scene["bubbles"]), 1, scene)
            bubble = scene["bubbles"][0]
            self.assertEqual((bubble["anchored"], bubble["inside"]), ("true", True), bubble)
            self.assertTrue(bubble["tip"]["dx"] <= 2 and bubble["tip"]["dy"] <= 2, bubble)
            self.assertGreater(bubble["bottom"], scene["window"][1] // 2, bubble)
        bubble = found["pick"]["bubbles"][0]
        self.assertEqual((found["clickable"], found["shown"], bubble["who"]), (True, True, found["picked"]), found)
        self.assertEqual(bubble["words"], len(bubble["text"].split()), bubble)
        self.assertTrue(found["gone"], found)

    def test_chromium_circles_three_waiting_speakers_and_opens_one_anchored_bubble_inside_the_window_at_three_widths(self):
        data = self.drive(self.steps(), None, init=SILENT)
        (OUT / "chromium-bubble-orbit.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.assertEqual(len(data["results"]), len(WINDOWS), data)
        for (width, _), found in zip(WINDOWS, data["results"]):
            with self.subTest(width=width):
                self.check(found)


if __name__ == "__main__":
    unittest.main()
