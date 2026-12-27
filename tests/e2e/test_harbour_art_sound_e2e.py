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

import harbour_kit as kit
import hub_e2e_kit as base

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-317-harbour-art-shots")
REPO = "e2e/harbour"
JOB = {"kind": "gate", "agent": "Ann", "session": "e2e-ann", "task": "e2e-t1", "reason": "", "eta_s": None, "override": False, "class": "feature", "cmd": "make test"}
LENS = {
    "nodes": [{"id": "e2e-ann", "kind": "session", "label": "Ann"}, {"id": "e2e-sub", "kind": "subagent", "label": "Helper", "parent": "e2e-ann"}],
    "presence": {"e2e-ann": "working"},
    "tasks": [{"task": "e2e-t1", "worker": "Ann", "repo": REPO, "ended": None, "kind": "work"}],
    "jobs": [{**JOB, "id": "e2e-a1", "status": "active", "position": None}, {**JOB, "id": "e2e-w1", "status": "waiting", "position": 1}],
}
COUNTED = """
      window.harbourAudio = 0;
      const Real = window.AudioContext;
      if (Real) {
        window.AudioContext = class extends Real {
          constructor(...args) {
            super(...args);
            window.harbourAudio += 1;
            window.harbourAudioLast = this;
          }
        };
      }
"""
WEATHER = {"condition": "rain", "cloud": 0.8, "rain": 4, "snow": 0, "wind": {"speed": 12, "gust": 16, "direction": 90}, "fog": 0.6, "thunder": False, "temperature": 7,
           "updated": None, "cell": "52.5/13.4", "provider": "open-meteo", "credit": "Weather: e2e provider"}
WEATHERED = f"""
      window.weather = {{state: Object.freeze({json.dumps(WEATHER)})}};
"""
LOCAL = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const outside = () => performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => new URL(name, location.href).origin !== location.origin);
  const pictures = (level) => asked().filter((key) => key.startsWith(`${level}/`)).length;
  await sleep(1500);
  const windows = [{want: levels()[0].id, level: levelId(), pictures: pictures(levelId())}];
  for (let step = 1; step < levels().length; step += 1) {
    const [x, y] = local(spotOf("agent:e2e-ann"));
    zoomTo(levels()[step].home, x, y);
    await frames(3);
    await sleep(1500);
    windows.push({want: levels()[step].id, level: levelId(), pictures: pictures(levelId())});
  }
  return {windows, outside: outside(), origin: location.origin};
})()"""
MUTED = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  const button = () => document.querySelector("#main .harbour-sound");
  await until(button, 8000);
  const state = async (wanted) => {
    await until(() => window.harbourAudioLast && window.harbourAudioLast.state === wanted, 3000);
    return window.harbourAudioLast ? window.harbourAudioLast.state : null;
  };
  const stored = async () => {
    const response = await fetch("/api/view", {headers: {"X-Kvb-Orchestrator": "1"}, cache: "no-store"});
    return response.ok ? (await response.json()).harbour.sound : null;
  };
  const settle = async (wanted) => {
    const end = Date.now() + 5000;
    let found = await stored();
    while (found !== wanted && Date.now() < end) {
      await sleep(200);
      found = await stored();
    }
    return found;
  };
  const look = async (wanted) => ({made: window.harbourAudio, pressed: button().getAttribute("aria-pressed"), stored: await settle(wanted), icon: button().querySelector("use").getAttribute("href")});
  const first = await look(false);
  await sleep(1500);
  const later = await look(false);
  button().click();
  await frames(3);
  const on = await look(true);
  location.hash = "#home";
  const closed = await state("suspended");
  location.hash = "#harbour";
  await ready();
  const reopened = await state("running");
  await until(button, 8000);
  button().click();
  await frames(3);
  const off = await look(false);
  return {first, later, on, closed, reopened, off};
})()"""
DIGEST = """
  const canvas = document.querySelector("#main .harbour-canvas");
  const digest = () => {
    const pixels = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data;
    let sum = 0;
    for (let at = 0; at < pixels.length; at += 4093) {
      sum = (sum * 31 + pixels[at]) % 1000000007;
    }
    return sum;
  };
  const credit = () => {
    const node = document.querySelector("#main .harbour-credit");
    return node && !node.hidden ? node.textContent : "";
  };
  const change = async (detail) => {
    document.dispatchEvent(new CustomEvent("weather:change", {detail}));
    await frames(3);
    await sleep(400);
    await settled();
  };
  const lean = () => {
    const wind = HarbourRegistry.entries("tween").find((one) => one.id === "art-wind");
    const skew = (name) => (wind.at({sprite: name}, Date.now()) || {skew: 0}).skew;
    return {sails: skew("ship-sails"), hull: skew("ship-hull")};
  };
"""
ABSENT = """(async () => {@HELPERS@@KIT@@DIGEST@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  await sleep(800);
  const before = digest();
  await change(null);
  return {weather: typeof window.weather === "object" && window.weather !== null && "state" in window.weather, credit: credit(), drawn: painting().count, still: digest() === before};
})()"""
PRESENT = """(async () => {@HELPERS@@KIT@@DIGEST@
  if (!(await ready())) {
    return {error: "no harbour scene with the lens"};
  }
  await sleep(800);
  await change(window.weather.state);
  const shown = {digest: digest(), credit: credit(), lean: lean()};
  const kept = window.weather;
  window.weather = undefined;
  await change(null);
  const gone = {digest: digest(), credit: credit(), lean: lean()};
  window.weather = kept;
  await change(kept.state);
  const back = {digest: digest(), credit: credit(), lean: lean()};
  return {shown, gone, back};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@KIT@", kit.KIT).replace("@DIGEST@", DIGEST)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHarbourArtSound(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def step(self, name: str, template: str, **extra: object) -> dict:
        """Args:
            name: the step's slug in its URL and screenshot.
            template: the probe, before probe() fills it.
            extra: driver keys that replace the defaults of a 1366 x 768 step on #harbour.

        Returns:
            One step of the CDP driver.
        """
        return {"width": 1366, "height": 768, "url": f"{self.base}?317-art-{name}#harbour", "wait": 2000, "probe": probe(template), "shot": str(OUT / f"chromium-{name}.png"), **extra}

    def results(self, name: str, steps: list[dict], extra: str = "") -> list[dict]:
        """Args:
            name: the slug of the run's JSON and screenshots.
            steps: the CDP driver's steps.
            extra: script run once the registry is loaded, beside the scene spy.

        Returns:
            Every step's probe result, each a dict without an error, the page without an uncaught exception.
        """
        data = self.drive(steps, None, init=kit.INIT.replace("@LENS@", json.dumps(LENS)).replace("@EXTRA@", extra))
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            self.assertIsInstance(result, dict, data["results"])
            self.assertNotIn("error", result, result)
        return data["results"]

    def test_chromium_draws_every_level_from_the_hubs_own_atlas_and_asks_no_other_host(self):
        (found,) = self.results("local", [self.step("local", LOCAL)])
        for window in found["windows"]:
            with self.subTest(level=window["want"]):
                self.assertEqual(window["level"], window["want"], window)
                self.assertGreater(window["pictures"], 0, window)
        self.assertEqual(found["outside"], [], found)

    def test_chromium_starts_muted_with_no_audio_context_until_the_switch_turns_the_sound_on(self):
        (found,) = self.results("muted", [self.step("muted", MUTED, gesture=True)], COUNTED)
        for look in (found["first"], found["later"]):
            self.assertEqual((look["made"], look["pressed"], look["stored"], look["icon"]), (0, "false", False, "#bi-volume-mute"), found)
        self.assertEqual((found["on"]["made"], found["on"]["pressed"], found["on"]["stored"], found["on"]["icon"]), (1, "true", True, "#bi-volume-up"), found)
        self.assertEqual((found["closed"], found["reopened"]), ("suspended", "running"), found)
        self.assertEqual((found["off"]["made"], found["off"]["pressed"], found["off"]["stored"]), (1, "false", False), found)

    def test_chromium_draws_the_harbour_without_the_weather_layer_and_without_an_error(self):
        (found,) = self.results("weather-absent", [self.step("weather-absent", ABSENT, media=[{"name": "prefers-reduced-motion", "value": "reduce"}])])
        self.assertEqual((found["weather"], found["credit"]), (False, ""), found)
        self.assertGreater(found["drawn"], 0, found)
        self.assertTrue(found["still"], found)

    def test_chromium_draws_the_weather_of_the_layer_with_its_credit_and_drops_it_when_the_layer_goes(self):
        (found,) = self.results("weather-present", [self.step("weather-present", PRESENT, media=[{"name": "prefers-reduced-motion", "value": "reduce"}])], WEATHERED)
        self.assertEqual(found["shown"]["credit"], WEATHER["credit"], found)
        self.assertEqual(found["gone"]["credit"], "", found)
        self.assertNotEqual(found["shown"]["digest"], found["gone"]["digest"], found)
        self.assertGreater(found["shown"]["lean"]["sails"], 0, found)
        self.assertEqual(found["shown"]["lean"]["hull"], 0, found)
        self.assertEqual(found["gone"]["lean"], {"sails": 0, "hull": 0}, found)
        self.assertEqual(found["back"], found["shown"], found)


if __name__ == "__main__":
    unittest.main()
