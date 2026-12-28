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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "workbench-w6-shots")))
CUE = "e2e-bubbles"
FIRST = "Disk almost full on the build host, the gate waits for space now"
SECOND = "Gate green for the merge"
LONG = (
    "Reconfiguration of the infrastructure monitoring dashboards requires acknowledgement from administrators before synchronization across distributed environments, "
    "otherwise notifications accumulate indefinitely throughout overnight maintenance windows affecting availability measurements considerably and delaying deployments"
)
READING = max(1.5, len(FIRST.split()) * 60 / 180)
EARLY = 0.1
LATE = 2.0
VIEWS = {1920: "agents/orbit", 1366: "radio", 390: "agents/hierarchy"}
SECOND_FROM = {1920: "Skills", 1366: "Skills", 390: "Docs"}
CALM = [{"name": "prefers-reduced-motion", "value": "reduce"}]
FADE_MS = 400
FADE_SLACK = 50
GUARD = """() => {
  window.e2eViolations = [];
  document.addEventListener("securitypolicyviolation", (event) => window.e2eViolations.push(`${event.violatedDirective} ${event.blockedURI}`));
  try {
    localStorage.setItem("kvb-orchestrator.radio", JSON.stringify({mode: "silence", classes: ["broadcast"]}));
  } catch (error) {
    return;
  }
}"""
HOOKED = f"() => {{\n  ({GUARD})();\n  ({base.GRAPH_HOOK})();\n}}"
READ = """
  const toggle = document.getElementById("bubbles-toggle");
  const layer = document.getElementById("bubbles");
  const live = () => all(".speech-bubble:not(.leaving)", layer);
  const speaking = () => live().find((node) => node.dataset.state === "speaking") || null;
  const faces = () => all(".orbit-face:not(.leaving)", layer);
  const ringed = () => faces().filter((node) => node.dataset.front !== "true").map((node) => node.dataset.who);
  const read = (node) => {
    if (!node) {
      return null;
    }
    const style = getComputedStyle(node);
    const box = node.getBoundingClientRect();
    const lead = faces().find((face) => face.dataset.front === "true" && face.dataset.who === node.dataset.who);
    const anchor = lead ? lead.getBoundingClientRect() : null;
    return {
      who: node.dataset.who, state: node.dataset.state, words: Number(node.dataset.words), text: text(node.querySelector(".bubble-words")),
      anchored: node.dataset.anchored === "true", transition: style.transitionProperty, font: getComputedStyle(node.querySelector(".bubble-words") || node).fontFamily,
      box: {left: box.left, top: box.top, right: box.right, bottom: box.bottom}, inside: box.left >= 0 && box.top >= 0 && box.right <= innerWidth && box.bottom <= innerHeight,
      aim: {tip: box.left + (parseFloat(node.style.getPropertyValue("--tail")) || 0), top: box.top - 10, mid: anchor ? anchor.left + anchor.width / 2 : null, bottom: anchor ? anchor.bottom : null},
    };
  };
  const frame = () => {
    const css = getComputedStyle(layer);
    return {position: css.position, events: css.pointerEvents, bar: Boolean(layer.querySelector(".bubble-bar"))};
  };
  const cue = (word) => fetch("/api/tts", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({text: word, voice: ""}), cache: "no-store"});
"""
BUBBLES_ON = """(async () => {@HELPERS@@READ@
  const before = [toggle.getAttribute("aria-pressed"), layer.hidden];
  window.e2eBubbleLog = [];
  const note = (node) => window.e2eBubbleLog.push({
    t: performance.now(), who: node.dataset.who, state: node.dataset.state || null, words: Number(node.dataset.words || 0),
    leaving: node.classList.contains("leaving"), read: node.dataset.read === undefined ? null : Number(node.dataset.read), removed: !node.isConnected,
  });
  window.e2eFades = [];
  window.e2eSpoken = {};
  const watched = new Map();
  const fading = (node) => {
    const css = getComputedStyle(node);
    const times = css.transitionDuration.split(", ");
    const fade = {who: node.dataset.who, removed: null, reference: null, seconds: parseFloat(times[css.transitionProperty.split(", ").indexOf("opacity")] ?? "NaN"), start: performance.now()};
    watched.set(node, fade);
    window.setTimeout(() => {
      fade.reference = Math.round(performance.now() - fade.start);
    }, @FADE@);
    window.e2eFades.push(fade);
  };
  new MutationObserver((records) => {
    for (const record of records) {
      const gone = [...record.removedNodes].filter((node) => node instanceof Element && node.matches(".speech-bubble") && !node.isConnected);
      [...(record.type === "attributes" && record.target.matches(".speech-bubble") ? [record.target] : []), ...gone].forEach(note);
      if (record.type === "attributes" && record.target.matches(".speech-bubble.leaving") && !watched.has(record.target)) {
        fading(record.target);
      }
      if (record.type === "attributes" && record.target.isConnected && record.target.matches('.speech-bubble[data-state="speaking"]:not(.leaving)')) {
        window.e2eSpoken[record.target.dataset.who] = read(record.target);
      }
      gone.filter((node) => watched.has(node)).forEach((node) => {
        const fade = watched.get(node);
        fade.removed = Math.round(performance.now() - fade.start);
      });
    }
  }).observe(layer, {subtree: true, childList: true, attributes: true, attributeFilter: ["class", "data-state", "data-words", "data-read"]});
  toggle.click();
  const on = Boolean(await until(() => toggle.getAttribute("aria-pressed") === "true" && !layer.hidden, 8000));
  await cue("@CUE@");
  if (!(await until(() => speaking() && ringed().length, 25000))) {
    return {before, on, error: "no speaker with a waiting agent in the ring", bubbles: live().map(read), ring: ringed(), toasts: all("#toasts .toast").map(text)};
  }
  await need("the bubble that is read, beside its agent", () => speaking() && speaking().dataset.anchored === "true" && Number(speaking().dataset.words));
  return {before, on, first: read(speaking()), bubbles: live().length, ring: ringed(), layer: frame()};
})()"""
BUBBLES_GROW = """(async () => {@HELPERS@@READ@
  const log = window.e2eBubbleLog || [];
  const who = (log.find((entry) => entry.state === "speaking") || {}).who || null;
  const mine = () => log.filter((entry) => entry.who === who);
  const left = await until(() => mine().find((entry) => entry.leaving), 15000);
  let grown = null;
  if (left) {
    grown = await e2eWaits.until(() => Object.values(window.e2eSpoken || {}).find((seen) => seen.who !== who), 4000);
    await until(() => mine().some((entry) => entry.removed), 4000);
    await until(() => (window.e2eFades || []).some((entry) => entry.who === who && entry.removed !== null && entry.reference !== null), 2000);
  }
  const fading = (window.e2eFades || []).find((entry) => entry.who === who) || null;
  const entries = mine();
  const fade = entries.findIndex((entry) => entry.leaving);
  const reading = entries.slice(0, fade < 0 ? entries.length : fade).filter((entry) => entry.state === "speaking").map((entry) => entry.words);
  const start = entries.find((entry) => entry.state === "speaking");
  return {
    who, words: reading.filter((value, index) => value !== reading[index - 1]), read: left ? left.read : null,
    seconds: start && left ? Math.round(left.t - start.t) / 1000 : null,
    faded: fade > 0 && entries.slice(fade).every((entry) => entry.leaving), gone: entries.some((entry) => entry.removed), grown, fading,
  };
})()"""
BUBBLES_DONE = """(async () => {@HELPERS@@READ@
  const cleared = Boolean(await until(() => !layer.querySelector(".speech-bubble"), 10000));
  const fonts = [...document.fonts].filter((face) => face.family.replace(/["']/g, "") === "Comic Neue").map((face) => face.status);
  return {cleared, faces: fonts, hidden: layer.hidden, violations: window.e2eViolations || null};
})()"""
BUBBLES_LONG = """(async () => {@HELPERS@@READ@
  await cue("@CUE@-long");
  const node = await until(() => live().find((entry) => entry.dataset.state === "speaking" && text(entry.querySelector(".bubble-words")).startsWith("Reconfiguration")), 25000);
  if (!node) {
    return {error: "no long bubble", bubbles: live().map(read)};
  }
  const words = node.querySelector(".bubble-words");
  const line = parseFloat(getComputedStyle(words).lineHeight);
  const samples = [];
  const end = Date.now() + 30000;
  while (node.isConnected && Date.now() < end) {
    samples.push({top: words.scrollTop, client: words.clientHeight, full: words.scrollHeight, count: Number(node.dataset.words), text: text(words)});
    await painted(1);
  }
  const total = Math.max(...samples.map((sample) => sample.count));
  const final = samples.filter((sample) => sample.count === total);
  return {
    text: final.length ? final.at(-1).text : null, lines: Math.max(...samples.map((sample) => sample.client)) / line,
    overflow: samples.some((sample) => sample.full > sample.client + line / 2), scrolled: samples.some((sample) => sample.top > 0),
    gap: final.length ? Math.min(...final.map((sample) => sample.full - sample.client - sample.top)) : null, gone: !node.isConnected,
  };
})()"""
BUBBLES_3D = """(async () => {@HELPERS@@READ@
  const canvas = Boolean(await until(() => document.querySelector("#main .graph3d canvas"), 15000));
  await until(() => {
    const graph = (window.e2eGraphs || []).at(-1);
    const nodes = graph ? graph.graphData().nodes : [];
    const frame = document.querySelector("#main .graph3d").getBoundingClientRect();
    return nodes.length && nodes.every((node) => {
      const at = Number.isFinite(node.x) ? graph.graph2ScreenCoords(node.x, node.y, node.z) : {x: -1, y: -1};
      return at.x >= 0 && at.y >= 0 && at.x <= frame.width && at.y <= frame.height;
    });
  }, 15000);
  await cue("@CUE@");
  if (!(await until(speaking, 25000))) {
    return {canvas, error: "no bubble in 3D", bubbles: live().map(read)};
  }
  const scene = (window.e2eGraphs || []).at(-1);
  const track = async () => {
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
    return read(speaking());
  };
  const first = await track();
  const camera = scene.cameraPosition();
  scene.cameraPosition({x: camera.z, y: camera.y, z: -camera.x});
  await painted(5);
  const later = await track();
  return {canvas, first, later, mode: text(document.querySelector("#main .space-note"))};
})()"""
BUBBLES_KEPT = """(async () => {@HELPERS@@READ@@UNLABELLED@
  await rest();
  const kept = [toggle.getAttribute("aria-pressed"), layer.hidden, toggle.title, toggle.getAttribute("aria-label")];
  const control = [Boolean(toggle.querySelector('svg.bi use[href="#bi-chat-quote"]')), text(toggle)];
  const head = document.querySelector("header.top");
  const labels = {header: head ? unlabelled(head) : null, layer: unlabelled(layer)};
  toggle.click();
  const off = Boolean(await until(() => toggle.getAttribute("aria-pressed") === "false" && layer.hidden, 8000));
  return {kept, control, labels, off, display: getComputedStyle(layer).display, bubbles: layer.querySelectorAll(".speech-bubble").length, violations: window.e2eViolations || null};
})()"""
SWITCHED = {"kept": ["true", False, "Speech bubbles · B", "Speech bubbles"], "control": [True, ""], "labels": {"header": [], "layer": []}, "off": True, "display": "none", "bubbles": 0, "violations": []}


def probe(template: str, cue: str = CUE) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@READ@", READ).replace("@UNLABELLED@", base.UNLABELLED).replace("@CUE@", cue).replace("@FADE@", str(FADE_MS))


def quiet(found: dict) -> dict:
    violations = found["violations"]
    return {**found, "violations": None if violations is None else [seen for seen in violations if not seen.endswith("/favicon.ico")]}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestWorkbenchBubbles(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({
            "work/s2/claim.json": {"office": "work/s2", "session": "s2", "runtime": "claude", "name": "Stage", "since": iso(now - 7200), "beat": now - 60, "work": "x"},
            "chair/claim.json": {"office": "chair", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 7200), "beat": now, "work": "allocate"},
            "news.jsonl": self.jsonl([
                {"ts": now - 600, "from": "Skills session", "to": ["Stage"], "text": "rebase please", "class": "post", "v": 2},
                {"ts": now - 500, "from": "Stage", "to": ["Skills session"], "text": "gate red", "class": "call", "v": 2},
                {"ts": now - 400, "from": "Docs", "to": [], "text": "docs are green", "class": "newsletter", "v": 2},
            ]),
        })
        self.keys = {row["from"]: row["source"] for row in self.snapshot()["radio"]}
        hub = self.httpd.hub
        spoken = base.tone(1, 8000)

        def synthesize(body: bytes, admit: Callable[[str], None]) -> bytes:
            word = json.loads(body)["text"]
            if word == f"{CUE}-long":
                with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(self.jsonl([{"ts": time.time(), "from": "Stage", "to": [], "text": LONG, "class": "broadcast", "v": 2}]))
            elif word.startswith(CUE):
                now = time.time()
                rows = [
                    {"ts": now - 0.01, "from": "Stage", "to": [], "text": FIRST, "class": "broadcast", "v": 2},
                    {"ts": now, "from": "Docs" if word.endswith("-docs") else "Skills session", "to": [], "text": SECOND, "class": "broadcast", "v": 2},
                ]
                with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(self.jsonl(rows))
            return spoken

        patch = mock.patch.object(hub.speech, "synthesize", synthesize)
        patch.start()
        self.addCleanup(patch.stop)
        self.base = f"http://{self.host}/"

    def steps(self, browser: str, calm: bool, three: bool) -> list[dict]:
        steps = []
        for width, height in base.WIDTHS:
            view = VIEWS[width]
            media = CALM if calm and width == 390 else []
            cue = f"{CUE}-docs" if SECOND_FROM[width] == "Docs" else CUE
            shot = str(OUT / f"{browser}-{width}-bubbles")
            steps += [
                {"width": width, "height": height, "url": f"{self.base}?{width}#{view}", "probe": probe(BUBBLES_ON, cue), "shot": f"{shot}-pair.png", "media": media},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(BUBBLES_GROW), "shot": f"{shot}-grown.png", "media": media},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(BUBBLES_DONE), "shot": None, "media": media},
            ]
            if width == 1366:
                steps.append({"width": width, "height": height, "url": None, "wait": 0, "probe": probe(BUBBLES_LONG), "shot": None, "media": media})
            if three and width == 1366:
                steps.append({"width": width, "height": height, "url": f"{self.base}?3d#agents/3d", "probe": probe(BUBBLES_3D), "shot": f"{shot}-3d.png"})
            steps.append({"width": width, "height": height, "url": f"{self.base}?{width}-reloaded#{view}", "probe": probe(BUBBLES_KEPT), "shot": f"{shot}-off.png", "media": media})
            if width == 1366:
                steps += [
                    {"width": width, "height": height, "url": f"{self.base}?{width}-stream#stream", "probe": probe(BUBBLES_ON), "shot": f"{shot}-stream.png", "media": media},
                    {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(BUBBLES_DONE), "shot": None, "media": media},
                    {"width": width, "height": height, "url": f"{self.base}?{width}-stream-reloaded#stream", "probe": probe(BUBBLES_KEPT), "shot": None, "media": media},
                ]
        return steps

    def aimed(self, found: dict) -> None:
        aim = found["aim"]
        self.assertEqual((found["anchored"], found["inside"]), (True, True), found)
        self.assertIsNotNone(aim["mid"], found)
        self.assertAlmostEqual(aim["tip"], aim["mid"], delta=2, msg=found)
        self.assertAlmostEqual(aim["top"], aim["bottom"], delta=2, msg=found)

    def check(self, data: dict, browser: str, calm: bool, three: bool) -> None:
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            on, grow, done = next(results), next(results), next(results)
            long = next(results) if width == 1366 else None
            solid = next(results) if three and width == 1366 else None
            kept = next(results)
            stream = [next(results), next(results), next(results)] if width == 1366 else None
            first_key, second_key = self.keys["Stage"], self.keys[SECOND_FROM[width]]
            with self.subTest(browser=browser, width=width, part="unlabelled controls"):
                self.assertNotIn("error", kept, kept)
                self.assertEqual((kept["control"], kept["labels"]), (SWITCHED["control"], SWITCHED["labels"]), kept)
            with self.subTest(browser=browser, width=width, part="anchor"):
                self.assertNotIn("error", on, on)
                self.assertEqual(on["layer"]["position"], "fixed")
                self.assertEqual(on["layer"]["events"], "none")
                self.assertFalse(on["layer"]["bar"], on["layer"])
                self.aimed(on["first"])
                self.assertEqual(on["bubbles"], 1, on)
                self.assertIn(second_key, on["ring"], on)
            with self.subTest(browser=browser, width=width, part="fade"):
                fading = grow["fading"]
                self.assertIsNotNone(fading, grow)
                self.assertIsNotNone(fading["reference"], fading)
                self.assertIsNotNone(fading["removed"], fading)
                self.assertTrue(0 <= fading["seconds"] <= FADE_MS / 1000 and (fading["seconds"] > 0 or (calm and width == 390)), fading)
                self.assertLessEqual(fading["removed"], fading["reference"] + FADE_SLACK, fading)
            if stream is not None:
                with self.subTest(browser=browser, width=width, view="stream"):
                    shown, cleared, switched = stream
                    self.assertNotIn("error", shown, shown)
                    self.assertEqual((shown["before"], shown["on"]), (["false", True], True))
                    self.assertEqual((shown["first"]["who"], shown["first"]["state"], shown["bubbles"]), (first_key, "speaking", 1), shown)
                    self.assertIn(self.keys["Skills"], shown["ring"], shown)
                    self.aimed(shown["first"])
                    self.assertTrue(quiet(cleared)["cleared"], cleared)
                    self.assertEqual(quiet(switched), SWITCHED)
            with self.subTest(browser=browser, width=width):
                self.assertNotIn("error", on, on)
                self.assertEqual((on["before"], on["on"]), (["false", True], True))
                first = on["first"]
                self.assertEqual((first["who"], first["state"], first["anchored"]), (first_key, "speaking", True), first)
                self.assertTrue(0 < first["words"] < len(FIRST.split()), first)
                self.assertEqual(first["text"], " ".join(FIRST.split()[: first["words"]]))
                self.assertEqual(first["font"].replace('"', "").split(",")[0], "Comic Neue", first["font"])
                self.assertEqual(first["transition"], "opacity", first)
                self.assertEqual(grow["who"], first_key)
                self.assertGreaterEqual(len(grow["words"]), 2, grow)
                self.assertEqual(grow["words"], sorted(grow["words"]), grow)
                self.assertEqual(grow["read"], len(FIRST.split()), grow)
                self.assertEqual((grow["faded"], grow["gone"]), (True, True), grow)
                self.assertTrue(READING - EARLY <= grow["seconds"] <= READING + LATE, grow)
                grown = grow["grown"]
                self.assertEqual((grown["who"], grown["state"], grown["anchored"]), (second_key, "speaking", True), grown)
                self.assertEqual(grown["text"], " ".join(SECOND.split()[: grown["words"]]))
                self.assertEqual(quiet(done), {"cleared": True, "faces": ["loaded"], "hidden": False, "violations": []})
                self.assertEqual(quiet(kept), SWITCHED)
            if long is not None:
                with self.subTest(browser=browser, width=width, bubble="long"):
                    self.assertNotIn("error", long, long)
                    self.assertEqual((long["text"], long["overflow"], long["scrolled"], long["gone"]), (LONG, True, True, True), long)
                    self.assertTrue(5.5 < long["lines"] <= 6.05, long)
                    self.assertLessEqual(long["gap"], 2, long)
            if solid is not None:
                with self.subTest(browser=browser, view="3d"):
                    self.assertNotIn("error", solid, solid)
                    for read in (solid["first"], solid["later"]):
                        self.assertEqual(read["who"], first_key, solid)
                        self.aimed(read)
                    later, first = solid["later"], solid["first"]
                    self.assertLessEqual(abs(later["aim"]["tip"] - first["aim"]["tip"]) + abs(later["box"]["top"] - first["box"]["top"]), 2, solid)
        self.assertFalse(self.httpd.hub.settings.get()["bubbles"])

    def test_chromium_reads_two_rows_without_tts_as_growing_bubbles_keeps_the_switch_and_hides_the_layer_at_three_widths(self):
        data = self.drive(self.steps("chromium", True, True), None, init=HOOKED)
        (OUT / "chromium-bubbles.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data, "chromium", True, True)

    def test_firefox_reads_two_rows_without_tts_as_growing_bubbles_keeps_the_switch_and_hides_the_layer_at_three_widths(self):
        data = self.drive(self.steps("firefox", False, False), None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"), init=GUARD)
        (OUT / "firefox-bubbles.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "firefox", False, False)


if __name__ == "__main__":
    unittest.main()
