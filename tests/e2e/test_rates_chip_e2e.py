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
import test_workbench_w4_e2e as w4
from hub_case import HubCase
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-header-rates-shots")))
HOUR = 3600
DAY = 86400
GIB = 1 << 30
METRICS = ["tasks", "commits", "krs", "tokens", "cpu", "ram", "vram", "swap", "disk"]
PARTS = {"presets": ["1 h", "6 h", "24 h", "7 d", "30 d", "all"], "thumbs": 2, "replay": True, "live": True, "range": ["From", "To"], "steer": "#rules/strip"}
UNITS = ["minute", "hour", "day", "week", "month", "year", "total"]
READ = """
  const card = () => document.querySelector("#main .res-metric");
  const thumb = (end) => document.querySelector(`#main .res-metric .span-slider .span-${end}`);
  const unitSelect = () => document.querySelector("#main .strip-panel select.strip-unit");
  const inStrip = (id) => document.querySelector(`#main .strip-panel label[data-metric="${id}"] input`);
  const steered = async () => {
    location.hash = "#rules/strip";
    return await until(unitSelect, 8000);
  };
  const preset = (name) => all('#main .res-metric [aria-label="Time range"] button').find((button) => text(button) === name);
  const pickMetric = (id) => document.querySelector(`#main .res-metric-pick button[data-metric="${id}"]`);
  const field = (id) => document.querySelector(`#rates summary.strip-field[data-metric="${id}"]`);
  const shown = () => all("#rates > details.strip-pop:not([data-fold]) > summary").map((node) => node.dataset.metric);
  const value = (id) => text(document.querySelector(`#rates summary[data-metric="${id}"] .rate-value`));
  const stat = (key) => text(document.querySelector(`#main .res-metric [data-stat="${key}"] dd`));
  const windowText = () => document.getElementById("rates").dataset.window || "";
  const loaded = () => Boolean(shown().length && !all("#rates .rate-value").some((node) => text(node) === "…"));
  const seen = (node) => Boolean(node) && node.getClientRects().length > 0;
  const stored = async () => (await (await fetch("/api/state", {cache: "no-store"})).json()).settings.rates;
  const storedUntil = async (test, ms) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      const found = await stored();
      if (test(found)) {
        return found;
      }
      await sleep(200);
    }
    return null;
  };
  if (!window.e2eAsked) {
    window.e2eAsked = [];
    const send = window.fetch.bind(window);
    window.fetch = (path, init) => {
      window.e2eAsked.push(String(path));
      return send(path, init);
    };
  }
  const asked = (path) => {
    const hits = window.e2eAsked.map((entry) => new URL(entry, location.href)).filter((url) => url.pathname === path);
    const last = hits[hits.length - 1];
    return last ? {from: Number(last.searchParams.get("from")), to: last.searchParams.has("to") ? Number(last.searchParams.get("to")) : null} : null;
  };
  const fits = () => {
    const bar = document.querySelector(".dock");
    const box = card();
    return {wide: document.documentElement.scrollWidth > innerWidth + 1, bar: bar.scrollWidth > bar.clientWidth + 1, card: Boolean(box) && box.scrollWidth <= box.clientWidth + 1};
  };
  const opened = async () => {
    if (!["#resources", "#resources/overview"].includes(location.hash)) {
      location.hash = "#resources/overview";
    }
    const button = await until(() => document.querySelector("#page-tools .res-metric-open"), 8000);
    if (button && button.getAttribute("aria-pressed") !== "true") {
      button.click();
    }
    return Boolean(await until(() => card() && !card().hidden && thumb("from"), 4000));
  };
"""
PANEL = """(async () => {@HELPERS@@READ@
  if (!(await until(loaded, 15000))) {
    return {error: text(document.getElementById("rates"))};
  }
  const header = {time: Boolean(document.getElementById("time")), select: all("#strip select").length, window: windowText(), table: Boolean(document.querySelector("#strip table, #strip .span-slider"))};
  const select = await steered();
  const units = select ? all("#main .strip-panel select.strip-unit option").map((option) => option.value) : [];
  if (select) {
    select.value = "day";
    select.dispatchEvent(new Event("change", {bubbles: true}));
  }
  const saved = await storedUntil((found) => found.period === "day", 8000);
  const open = await opened();
  const link = document.querySelector("#main .res-metric .res-metric-steer");
  const parts = {
    presets: all('#main .res-metric [aria-label="Time range"] button').map(text), thumbs: all("#main .res-metric .span-slider input[type=range]").length,
    replay: Boolean(document.querySelector('#main .res-metric .replay button[aria-label="Replay"]')), live: Boolean(all("#main .res-metric .replay button").find((button) => text(button) === "Live")),
    range: all('#main .res-metric .custom input[type="datetime-local"]').map((input) => input.getAttribute("aria-label")), steer: link ? link.getAttribute("href") : null,
  };
  preset("7 d").click();
  const week = Boolean(await until(() => windowText() === "7 d · /d" && loaded() && value("tokens").endsWith("/d"), 8000));
  pickMetric("tokens").click();
  await sleep(600);
  const tokens = {field: value("tokens"), average: stat("average"), window: stat("window")};
  const rates = asked("/api/rates");
  thumb("from").focus();
  return {header, units, open, parts, saved, week, tokens, rates, now: Date.now() / 1000, from: Number(thumb("from").value), focused: document.activeElement === thumb("from"), fits: fits(), violations: window.e2eViolations || null};
})()"""
STEPPED = """(async () => {@HELPERS@@READ@
  await sleep(800);
  const stepped = {from: Number(thumb("from").value), to: Number(thumb("to").value)};
  thumb("from").value = String(Number(thumb("to").value) - 1);
  thumb("from").dispatchEvent(new Event("input", {bubbles: true}));
  await sleep(800);
  thumb("from").focus();
  return {stepped, near: {from: Number(thumb("from").value), to: Number(thumb("to").value)}, focused: document.activeElement === thumb("from")};
})()"""
BLOCKED = """(async () => {@HELPERS@@READ@
  await sleep(800);
  const blocked = {from: Number(thumb("from").value), to: Number(thumb("to").value)};
  thumb("from").value = "100";
  thumb("from").dispatchEvent(new Event("input", {bubbles: true}));
  thumb("to").value = "800";
  thumb("to").dispatchEvent(new Event("input", {bubbles: true}));
  const past = Boolean(await until(() => windowText() === "7 d · past · /d" && loaded(), 8000));
  await sleep(800);
  const label = text(document.querySelector("#main .res-metric .window-label"));
  return {blocked, past, label, rates: asked("/api/rates"), state: asked("/api/state"), now: Date.now() / 1000, fits: fits(), violations: window.e2eViolations || null};
})()"""
REPLAY = """(async () => {@HELPERS@@READ@
  const play = () => document.querySelector("#main .res-metric .replay button.icon-only");
  const liveButton = () => all("#main .res-metric .replay button").find((button) => text(button) === "Live");
  const label = () => text(document.querySelector("#main .res-metric .window-label"));
  play().click();
  await sleep(1500);
  play().click();
  await sleep(800);
  const paused = label();
  await sleep(1500);
  const held = label() === paused && !liveButton().disabled;
  play().click();
  const ended = Boolean(await until(() => liveButton().disabled && label().endsWith("· live") && play().getAttribute("aria-label") === "Replay", 45000));
  return {paused: !paused.endsWith("· live"), held, ended, window: windowText(), playing: play().getAttribute("aria-label"), violations: window.e2eViolations || null};
})()"""
NINE = """(async () => {@HELPERS@@READ@
  await steered();
  for (const id of @METRICS@) {
    const box = await until(() => inStrip(id), 4000);
    if (box && !box.checked) {
      box.click();
      await storedUntil((found) => found.metrics.includes(id), 8000);
      await until(() => inStrip(id).checked && field(id), 4000);
    }
  }
  location.hash = "#home";
  await sleep(800);
  window.dispatchEvent(new Event("resize"));
  await sleep(400);
  const more = document.querySelector("#rates > .rate-more");
  return {stored: (await stored()).metrics.length, shown: shown().length, more: more.hidden ? null : text(more), dot: seen(document.getElementById("strip-dot")), fields: seen(document.getElementById("strip-fields")), fits: fits(), violations: window.e2eViolations || null};
})()"""
KEPT = """(async () => {@HELPERS@@READ@
  if (!(await until(loaded, 15000))) {
    return {error: text(document.getElementById("rates"))};
  }
  const kept = {window: windowText(), metrics: (await stored()).metrics.length};
  const narrow = innerWidth <= 640;
  const popOpen = () => (narrow ? document.querySelector("#sheet:not([hidden]) > .sheet-box.strip-pop-sheet") : document.querySelector("#rates details.strip-pop[open]"));
  const tap = async () => {
    if (narrow) {
      document.getElementById("strip-dot").click();
      await until(() => document.querySelector("#sheet:not([hidden]) .strip-sheet #rates"), 3000);
    }
    field("cpu").click();
  };
  await tap();
  const popped = Boolean(await until(popOpen, 3000));
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  const escaped = Boolean(await until(() => !popOpen(), 3000));
  await tap();
  const reopened = Boolean(await until(popOpen, 3000));
  if (narrow) {
    document.querySelector("#sheet > .sheet-box .sheet-head button").click();
  } else {
    document.getElementById("main").click();
  }
  const outside = Boolean(await until(() => !popOpen(), 3000));
  await opened();
  const fitted = fits();
  const select = await steered();
  return {kept: {...kept, unit: select ? select.value : null}, popped, escaped, reopened, outside, fits: fitted, violations: window.e2eViolations || null};
})()"""


def probe(template: str) -> str:
    names = {"@HELPERS@": base.HELPERS, "@READ@": READ, "@METRICS@": json.dumps(METRICS)}
    for key, value in names.items():
        template = template.replace(key, value)
    return template


def sample(t: int) -> dict:
    gpus = [{"name": "0000:01:00.0", "util": 30.0, "vram_used": 2 * GIB, "vram_total": 8 * GIB}]
    return {"t": t, "disks": [{"mount": "/", "used": 400 << 30, "total": 1000 << 30}], "cpu": 25.0, "ram": 40.0, "swap": 5.0, "load": 1.0, "gpus": gpus, "queue": {"waiting": 0, "active": 0}}


def token(t: int, amount: int) -> dict:
    return {"t": t, "agent": "Skills", "model": "claude-opus-5-5", "input": amount - 400_000, "output": 0, "cache_read": 400_000, "cache_write": 0}


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRatesChip(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        hour = now - now % HOUR
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([sample(now - 2 * HOUR + step * 60) for step in range(140)]), encoding="utf-8")
        tokens = [token(hour - 9 * DAY, 500_000), *(token(hour - day * DAY, 1_000_000) for day in range(7))]
        (folder / "tokens.jsonl").write_text(self.jsonl(tokens), encoding="utf-8")
        self.write_council({
            "rasci.json": {
                "work/first": {"title": "First", "status": "done", "worker": "Skills", "start": iso(now - 5 * HOUR), "end": iso(now - 3 * HOUR), "roles": {"Skills": "RA"}},
                "work/second": {"title": "Second", "status": "done", "worker": "Skills", "start": iso(now - 2 * HOUR), "end": iso(now - 1200), "roles": {"Skills": "RA"}, "key_results": [{"text": "shipped", "met": True, "met_at": iso(now - 1300)}]},
            },
            "news.jsonl": self.jsonl([{"ts": now - 10 * DAY, "from": "Skills", "to": [], "text": "the oldest record", "class": "post", "v": 2}]),
        })
        (self.council / "scores.jsonl").write_text(json.dumps({"time": now - 2 * HOUR, "remote": "example.org/skills", "path": "/repo", "branch": "main", "sha": "d" * 40, "values": {"score": 90}, "digest": "0" * 64}) + "\n", encoding="utf-8")
        self.base = f"http://{self.host}/"

    def steps(self, browser: str) -> list[dict]:
        steps = []
        for width, height in base.WIDTHS:
            shot = OUT / f"{browser}-{width}"
            steps += [
                {"width": width, "height": height, "url": f"{self.base}?{width}#home", "wait": 1200, "probe": probe(PANEL), "shot": f"{shot}-panel.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "keys": ["ArrowRight"], "probe": probe(STEPPED), "shot": None},
                {"width": width, "height": height, "url": None, "wait": 0, "keys": ["ArrowRight"], "probe": probe(BLOCKED), "shot": f"{shot}-past.png"},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(REPLAY), "shot": None},
                {"width": width, "height": height, "url": None, "wait": 0, "probe": probe(NINE), "shot": f"{shot}-nine.png"},
                {"width": width, "height": height, "url": f"{self.base}?{width}-reloaded#home", "wait": 1200, "probe": probe(KEPT), "shot": None},
            ]
        return steps

    def check(self, data: dict, browser: str) -> None:
        results = iter(data["results"])
        fitting = {"wide": False, "bar": False, "card": True}
        for width, _ in base.WIDTHS:
            panel, stepped, blocked, replay, nine, kept = (next(results) for _ in range(6))
            with self.subTest(browser=browser, width=width):
                self.assertNotIn("error", panel, panel)
                self.assertEqual((panel["header"]["time"], panel["header"]["select"], panel["header"]["table"]), (False, 0, False))
                self.assertTrue(panel["open"], panel)
                self.assertEqual((panel["parts"], panel["units"]), (PARTS, UNITS))
                self.assertEqual(panel["saved"]["period"], "day", panel)
                self.assertTrue(panel["week"], panel)
                self.assertEqual(panel["tokens"], {"field": "1.0M/d", "average": "1.0M/d", "window": "7 d"}, panel)
                self.assertLess(abs(panel["rates"]["from"] - (panel["now"] - 7 * DAY)), 120, panel["rates"])
                self.assertEqual((panel["focused"], panel["fits"], w4.quiet(panel["violations"])), (True, fitting, []))
                self.assertEqual(stepped["stepped"], {"from": panel["from"] + 1, "to": 1000}, stepped)
                self.assertEqual((stepped["near"], stepped["focused"]), ({"from": 999, "to": 1000}, True), stepped)
                self.assertEqual(blocked["blocked"], {"from": 999, "to": 1000}, blocked)
                self.assertTrue(blocked["past"], blocked)
                self.assertIn(" – ", blocked["label"])
                self.assertFalse(blocked["label"].endswith("· live"), blocked)
                self.assertEqual(panel["from"], 300, panel)
                for asked in (blocked["rates"], blocked["state"]):
                    self.assertLess(abs(asked["from"] - (blocked["now"] - 9 * DAY)), 0.01 * 10 * DAY, asked)
                    self.assertLess(abs(asked["to"] - (blocked["now"] - 2 * DAY)), 0.01 * 10 * DAY, asked)
                self.assertEqual((blocked["fits"], w4.quiet(blocked["violations"])), (fitting, []))
                self.assertEqual({key: replay[key] for key in ("paused", "held", "ended", "playing")}, {"paused": True, "held": True, "ended": True, "playing": "Replay"}, replay)
                self.assertEqual(w4.quiet(replay["violations"]), [])
                self.assertEqual(nine["stored"], 9)
                if width == 1920:
                    self.assertEqual((nine["shown"], nine["more"]), (9, None), nine)
                if width == 1366 and nine["more"] is not None:
                    self.assertEqual(nine["more"], f"+{9 - nine['shown']}", nine)
                if width == 390:
                    self.assertEqual((nine["dot"], nine["fields"]), (True, False), nine)
                self.assertEqual((nine["fits"]["wide"], nine["fits"]["bar"], w4.quiet(nine["violations"])), (False, False, []))
                self.assertNotIn("error", kept, kept)
                self.assertEqual(kept["kept"], {"window": "24 h · /d", "metrics": 9, "unit": "day"})
                self.assertEqual({key: kept[key] for key in ("popped", "escaped", "reopened", "outside")}, dict.fromkeys(("popped", "escaped", "reopened", "outside"), True))
                self.assertEqual((kept["fits"], w4.quiet(kept["violations"])), (fitting, []))
        self.assertEqual(self.httpd.hub.settings.get()["rates"], {"period": "day", "metrics": ["tasks", "tokens", "cpu", "commits", "krs", "ram", "vram", "swap", "disk"]})

    def test_chromium_keeps_the_time_range_in_the_resources_details_and_the_rate_unit_under_controls_at_three_widths(self):
        data = self.drive(self.steps("chromium"), None, init=w4.GUARD)
        (OUT / "chromium-rates.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        self.check(data, "chromium")

    def test_firefox_keeps_the_time_range_in_the_resources_details_and_the_rate_unit_under_controls_at_three_widths(self):
        data = self.drive(self.steps("firefox"), None, "bidi.mjs", os.environ.get("FIREFOX", "firefox"), init=w4.GUARD)
        (OUT / "firefox-rates.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data, "firefox")


if __name__ == "__main__":
    unittest.main()
