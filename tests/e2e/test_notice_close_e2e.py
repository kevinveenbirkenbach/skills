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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-137-notice-shots")))
CUE = "e2e-notice"
BESIDE = HERE / "probes" / "close_all_bubble.js"
SPEAKERS = ("Stage", "Docs")
SAID = "the build host is almost full so rotate the logs and retry the gate"
BOOKMARK = "Nothing to bookmark"
TIMER_WINDOW = 86400.0
AI_OFF = "AI command is off"
SILENT = """() => {
  try {
    localStorage.setItem("kvb-orchestrator.radio", JSON.stringify({mode: "silence", classes: ["mayday", "security"], muted: []}));
  } catch (error) {
    return;
  }
}"""
KIT = """
  const stack = document.getElementById("toasts");
  const open = () => all("#toasts > .notice:not([data-vanishing])");
  const titled = (title) => open().filter((node) => text(node.querySelector(".notice-title")) === title);
  const closeAll = () => stack.querySelector(".notice-all:not([hidden])");
  const settle = () => until(() => !all("#toasts > .notice[data-vanishing]").length, 3000);
  const esc = () => document.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  const look = (node) => {
    const close = node.querySelector(".notice-close");
    const style = getComputedStyle(close);
    return {
      label: close.getAttribute("aria-label"), type: close.getAttribute("type"), icon: close.querySelector("use") ? close.querySelector("use").getAttribute("href") : null,
      size: [close.offsetWidth, close.offsetHeight], borders: [style.borderTopWidth, style.borderLeftWidth], radius: style.borderRadius, background: style.backgroundColor, color: style.color,
    };
  };
  const bookmark = async (count) => {
    document.getElementById("task-bookmark").click();
    return until(() => titled("@BOOKMARK@").find((node) => (count < 2 ? true : text(node.querySelector(".notice-count")) === `×${count}`)), 4000);
  };
  const aiOff = async () => {
    document.getElementById("palette-open").click();
    const input = await until(() => document.querySelector("#palette input, #palette textarea"), 4000);
    input.value = "zz notice 137";
    input.dispatchEvent(new Event("input", {bubbles: true}));
    await rest();
    input.dispatchEvent(new KeyboardEvent("keydown", {key: "Tab", bubbles: true, cancelable: true}));
    const shown = await until(() => titled("@AI_OFF@")[0], 4000);
    esc();
    await until(() => document.getElementById("palette").hidden, 3000);
    return shown;
  };
""".replace("@BOOKMARK@", BOOKMARK).replace("@AI_OFF@", AI_OFF)
STACKED = """(async () => {@HELPERS@@KIT@
  if (!(await until(() => document.getElementById("task-bookmark"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  if (closeAll()) {
    closeAll().click();
  }
  open().forEach((node) => node.querySelector(".notice-close").click());
  await settle();
  const first = await bookmark(1);
  const alone = {open: open().length, all: closeAll() ? "shown" : "hidden"};
  const merged = await bookmark(2);
  const twins = titled("@BOOKMARK@").length;
  const ai = await aiOff();
  await rest();
  const inside = open().every((node) => {
    const box = node.getBoundingClientRect();
    return box.left >= 0 && box.right <= innerWidth + 1 && box.bottom <= innerHeight + 1;
  });
  const button = closeAll();
  const allBox = button ? button.getBoundingClientRect() : null;
  return {
    first: Boolean(first), alone, merged: merged ? text(merged.querySelector(".notice-count")) : null, twins, ai: Boolean(ai), afterPaletteEsc: open().map((node) => text(node.querySelector(".notice-title"))),
    tones: open().map((node) => node.dataset.tone), all: button ? {label: button.getAttribute("aria-label"), above: allBox.bottom <= open()[0].getBoundingClientRect().top + 1} : null,
    looks: open().map(look), inside, wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()""".replace("@BOOKMARK@", BOOKMARK)
CLOSING = """(async () => {@HELPERS@@KIT@
  const ai = titled("@AI_OFF@")[0];
  ai.querySelector(".notice-close").click();
  await settle();
  const afterX = open().map((node) => text(node.querySelector(".notice-title")));
  await aiOff();
  await settle();
  esc();
  await settle();
  const afterEsc = open().map((node) => text(node.querySelector(".notice-title")));
  await aiOff();
  await settle();
  const before = open().length;
  closeAll().click();
  await settle();
  return {afterX, afterEsc, before, afterAll: open().length, allHidden: !closeAll()};
})()""".replace("@AI_OFF@", AI_OFF)
BUBBLE = """(async () => {@HELPERS@@KIT@
  const layer = document.getElementById("bubbles");
  const toggle = document.getElementById("bubbles-toggle");
  const anchored = () => all('.speech-bubble[data-anchored="true"]:not(.leaving):not([data-vanishing])', layer);
  const poll = () => window.dispatchEvent(new Event("focus"));
  if (!(await until(() => toggle.getAttribute("aria-pressed") === "true" && !layer.hidden, 8000))) {
    return {error: "bubbles stay off"};
  }
  await rest();
  await fetch("/api/tts", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({text: "@CUE@", voice: ""}), cache: "no-store"});
  poll();
  const bubble = await until(() => anchored()[0], 20000);
  if (!bubble) {
    return {error: "no anchored bubble"};
  }
  await rest();
  const who = bubble.dataset.who;
  const shown = {notice: bubble.classList.contains("notice"), face: Boolean(bubble.querySelector(".notice-head .avatar[data-face]")), look: look(bubble)};
  bubble.querySelector(".notice-close").click();
  const gone = Boolean(await until(() => !anchored().some((node) => node.dataset.who === who), 3000));
  return {...shown, gone};
})()""".replace("@CUE@", CUE)
TIMER = """(async () => {@HELPERS@@KIT@
  const timer = await until(() => open().find((node) => node.hasAttribute("data-undo")), 15000);
  if (!timer || !(await until(() => document.getElementById("task-bookmark"), 8000))) {
    return {error: "no undo notice or no bookmark button"};
  }
  const toasted = await bookmark(1);
  await rest();
  const shown = {tone: timer.dataset.tone, look: look(timer), toast: toasted ? look(toasted) : null, all: Boolean(closeAll())};
  if (@ALL@) {
    closeAll().click();
  } else {
    timer.querySelector(".notice-close").click();
  }
  await settle();
  return {...shown, left: open().map((node) => (node.hasAttribute("data-undo") ? "undo" : text(node.querySelector(".notice-title")))), allHidden: !closeAll()};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@KIT@", KIT)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestNoticeClose(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.claim("s1", "Skills session")
        self.write_council({
            "work/s2/claim.json": {"office": "work/s2", "session": "s2", "runtime": "claude", "name": "Stage", "since": iso(now - 7200), "beat": now - 60, "work": "x"},
            "work/s3/claim.json": {"office": "work/s3", "session": "s3", "runtime": "claude", "name": "Docs", "since": iso(now - 7200), "beat": now - 60, "work": "x"},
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
        found = []
        for width, height in base.WIDTHS:
            shot = OUT / f"chromium-{width}"
            found += [
                {"width": width, "height": height, "url": f"{self.base}?{width}#tasks/list", "probe": probe(STACKED), "shot": f"{shot}-notices.png", "gesture": True},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(CLOSING), "shot": f"{shot}-closed.png", "gesture": True},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(BUBBLE), "shot": f"{shot}-bubble-closed.png"},
            ]
        return found

    def test_chromium_notices_share_one_x_count_duplicates_and_close_by_x_esc_and_close_all_at_every_width(self):
        data = self.drive(self.steps(), None, init=SILENT)
        (OUT / "chromium-notice-close.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        looks = []
        for width, _ in base.WIDTHS:
            stacked, closing, bubble = next(results), next(results), next(results)
            with self.subTest(width=width, part="stack"):
                self.assertNotIn("error", stacked, stacked)
                self.assertEqual((stacked["first"], stacked["alone"], stacked["merged"], stacked["twins"], stacked["ai"]), (True, {"open": 1, "all": "hidden"}, "×2", 1, True), stacked)
                self.assertEqual(stacked["afterPaletteEsc"], [BOOKMARK, AI_OFF], stacked)
                self.assertEqual(stacked["tones"], ["bad", "bad"], stacked)
                self.assertEqual(stacked["all"], {"label": "Close all", "above": True}, stacked)
                self.assertEqual((stacked["inside"], stacked["wide"]), (True, False), stacked)
            with self.subTest(width=width, part="closing"):
                self.assertEqual(closing["afterX"], [BOOKMARK], closing)
                self.assertEqual(closing["afterEsc"], [BOOKMARK], closing)
                self.assertEqual((closing["before"], closing["afterAll"], closing["allHidden"]), (2, 0, True), closing)
            with self.subTest(width=width, part="bubble"):
                self.assertNotIn("error", bubble, bubble)
                self.assertEqual((bubble["notice"], bubble["face"], bubble["gone"]), (True, True, True), bubble)
            looks += [*stacked["looks"], bubble["look"]]
        first = looks[0]
        self.assertEqual((first["label"], first["type"], first["icon"], first["borders"], first["radius"]), ("Close", "button", "#bi-x-lg", ["0px", "0px"], "50%"), first)
        self.assertTrue(all(side >= 32 for side in first["size"]), first)
        self.assertEqual([look for look in looks if look != first], [], looks)

    def test_chromium_close_all_beside_a_speech_bubble_takes_both(self):
        flow = f"(async () => {{{base.HELPERS}return ({BESIDE.read_text(encoding='utf-8')})({{all, sleep, text, until}}, {json.dumps({'cue': CUE})});}})()"
        step = {
            "width": 1366,
            "height": 768,
            "url": f"{self.base}?beside#tasks/list",
            "probe": flow,
            "shot": str(OUT / "chromium-1366-beside.png"),
        }
        (found,) = self.drive([step], None, init=SILENT)["results"]
        self.assertEqual(
            found,
            {
                "alone": False,
                "shown": True,
                "bubble": True,
                "gone": True,
                "left": [],
                "after": False,
            },
        )

    def test_chromium_an_undo_timer_closes_alone_by_its_x_and_with_the_rest_by_close_all_at_every_width(self):
        hub = self.httpd.hub
        with mock.patch.object(hub.batches, "window", lambda: TIMER_WINDOW):
            batch = hub.batches.add([{"kind": "ask", "id": "e2e-undo", "verb": "approve", "label": "", "title": "make e2e-undo"}], "operator", None, lambda applied: None)
        self.addCleanup(hub.batches.undo, batch["id"])
        steps = []
        for width, height in base.WIDTHS:
            shot = OUT / f"chromium-{width}"
            for closer in ("x", "all"):
                url = f"{self.base}?{width}-{closer}#tasks/list"
                steps.append({"width": width, "height": height, "url": url, "probe": probe(TIMER).replace("@ALL@", "true" if closer == "all" else "false"), "shot": f"{shot}-timer-{closer}.png", "gesture": True})
        data = self.drive(steps, None, init=SILENT)
        (OUT / "chromium-notice-timer.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            by_x, by_all = next(results), next(results)
            with self.subTest(width=width):
                for found in (by_x, by_all):
                    self.assertNotIn("error", found, found)
                    self.assertEqual((found["tone"], found["all"]), ("wait", True), found)
                    self.assertEqual(found["look"], found["toast"], found)
                self.assertEqual((by_x["left"], by_x["allHidden"]), ([BOOKMARK], True), by_x)
                self.assertEqual((by_all["left"], by_all["allHidden"]), ([], True), by_all)


if __name__ == "__main__":
    unittest.main()
