"""Exercise requirement 142 in a browser: the Match filter, a chart legend and Accounts columns through one funnel."""

from __future__ import annotations

import datetime
import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_release_card_e2e as deck
import test_workbench_w4_e2e as w4
from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import accounts

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-142-funnel-shots"))
EMAIL = "one@example.org"
FUNNEL = """
  const funnel = (key) => document.querySelector(`details.funnel[data-funnel="${key}"]`);
  const item = (key, id) => (Funnel.open(key) ? funnel(key).querySelector(`[data-funnel-item="${id}"]`) : null);
  const shut = (key) => {
    if (funnel(key)) {
      funnel(key).open = false;
    }
  };
  const badge = (key) => (funnel(key) ? {count: text(funnel(key).querySelector(".funnel-count")), warn: funnel(key).dataset.warn, active: funnel(key).dataset.active} : null);
  const fits = (key) => {
    Funnel.open(key);
    const box = funnel(key).querySelector(".funnel-box").getBoundingClientRect();
    shut(key);
    return box.left >= -0.5 && box.right <= innerWidth + 0.5;
  };
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
  const deckIds = () => [...all("#main .match-deck > .match-card.front"), ...all("#main .match-peek")].map((node) => node.dataset.card);
"""
MATCH = """(async () => {@HELPERS@@CARD@@STEPS@@FUNNEL@
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(400);
  const found = {chipRow: all("#main .match-show-panel, #main .match-show-chip").length, top: Boolean(document.querySelector("#funnel-top details.funnel:not([hidden])")), head: Boolean(funnel("tasks/match"))};
  Funnel.open("tasks/match");
  found.groups = all('#main details.funnel[data-funnel="tasks/match"] .funnel-group').map((group) => group.getAttribute("aria-label"));
  shut("tasks/match");
  found.fits = fits("tasks/match");
  const waiting = (await served()).filter((one) => one.kind === "commit" && !one.stale && !one.blocked).length;
  item("tasks/match", "commit").click();
  await until(() => !deckIds().some((id) => id.startsWith("review:")), 4000);
  shut("tasks/match");
  await sleep(300);
  found.commitOff = {waiting, badge: badge("tasks/match"), top: badge("page"), color: getComputedStyle(funnel("tasks/match").querySelector("summary")).color, warn: getComputedStyle(document.body).getPropertyValue("--warn").trim()};
  Funnel.showAll(["tasks/match"]);
  await until(() => deckIds().some((id) => id.startsWith("review:")), 4000);
  found.reset = badge("tasks/match");
  found.wide = wide();
  return found;
})()"""
LONE = """(async () => {@HELPERS@@FUNNEL@
  await screenShown(8000);
  const front = () => document.querySelector("#main .match-deck > .match-card.front");
  if (!(await until(front, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  item("tasks/match", "ask").click();
  shut("tasks/match");
  const empty = await until(() => document.querySelector("#main .match-deck > .match-all-hidden"), 4000);
  const found = {badge: badge("tasks/match"), words: empty ? text(empty.querySelector("h2")) : null, button: empty ? text(empty.querySelector(".match-show-all")) : null};
  if (empty) {
    empty.querySelector(".match-show-all").click();
  }
  found.back = Boolean(await until(front, 4000));
  found.after = badge("tasks/match");
  found.wide = wide();
  return found;
})()"""
RESOURCES = """(async () => {@HELPERS@@FUNNEL@
  await screenShown(8000);
  const panel = (kind) => document.querySelector(`#main [data-panel="resources-${kind}"]`);
  const chip = () => panel("hardware") && panel("hardware").querySelector(".legend-chip[data-chip]");
  if (!(await until(() => chip() && funnel("resources-hardware") && funnel("resources-accounts") && panel("accounts").querySelector("tbody tr"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const series = chip().dataset.chip;
  const label = text(chip());
  Funnel.open("resources-hardware");
  const legend = all('[data-section="legend"][data-funnel-item]', funnel("resources-hardware"));
  const pick = legend.find((node) => text(node) === label);
  const found = {legend: legend.map((node) => text(node)), fitsLegend: fits("resources-hardware")};
  Funnel.open("resources-hardware");
  pick.click();
  await until(() => panel("hardware").querySelector(`.legend-chip[data-chip="${series}"]`).getAttribute("aria-pressed") === "false", 4000);
  shut("resources-hardware");
  found.series = {pressed: panel("hardware").querySelector(`.legend-chip[data-chip="${series}"]`).getAttribute("aria-pressed"), badge: badge("resources-hardware"), tokens: badge("resources-tokens")};
  item("resources-hardware", pick.dataset.funnelItem).click();
  shut("resources-hardware");
  const heads = () => all("#main .res-accounts thead th").filter((cell) => cell.getClientRects().length).map(text);
  found.before = heads();
  found.fitsColumns = fits("resources-accounts");
  item("resources-accounts", "email").click();
  await until(() => !heads().includes("Email"), 4000);
  shut("resources-accounts");
  const hidden = async () => (((await (await fetch("/api/view", {cache: "no-store"})).json()).funnel || {}).widgets || {})["resources-accounts"];
  for (const end = Date.now() + 8000; Date.now() < end && !JSON.stringify(await hidden() || null).includes("email");) {
    await sleep(200);
  }
  found.after = {heads: heads(), badge: badge("resources-accounts")};
  found.wide = wide();
  return found;
})()"""
KEPT = """(async () => {@HELPERS@@FUNNEL@
  await screenShown(8000);
  const heads = () => all("#main .res-accounts thead th").filter((cell) => cell.getClientRects().length).map(text);
  if (!(await until(() => heads().length, 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const found = {heads: heads(), badge: badge("resources-accounts"), stored: ViewStore.get("funnel.widgets")["resources-accounts"] || null};
  item("resources-accounts", "email").click();
  shut("resources-accounts");
  const hidden = async () => (((await (await fetch("/api/view", {cache: "no-store"})).json()).funnel || {}).widgets || {})["resources-accounts"];
  for (const end = Date.now() + 8000; Date.now() < end && JSON.stringify(await hidden() || null).includes("email");) {
    await sleep(200);
  }
  found.wide = wide();
  return found;
})()"""


def probe(template: str) -> str:
    return deck.probe(template, funnel=FUNNEL)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFunnelMatch(deck.ReleaseDeck):
    def test_chromium_filters_match_through_the_funnel_and_warns_amber_on_hidden_commit_cards(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}#tasks/match", "wait": 1500, "probe": probe(MATCH), "shot": str(OUT / f"chromium-{width}-match.png")} for width, height in base.WIDTHS]
        data = self.drive(steps, None, init=deck.INIT)
        (OUT / "chromium-funnel-match.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["chipRow"], found["top"], found["head"], found["fits"]), (0, True, True, True), found)
                self.assertEqual(found["groups"][:4], ["Source", "Kind", "State", "Cards"], found)
                off = found["commitOff"]
                self.assertGreaterEqual(off["waiting"], 1, found)
                self.assertEqual(off["badge"], {"count": str(off["waiting"]), "warn": str(off["waiting"]), "active": "1"}, found)
                self.assertEqual(off["top"]["warn"], str(off["waiting"]), found)
                self.assertEqual(found["reset"], {"count": "", "warn": "0", "active": "0"}, found)
                self.assertFalse(found["wide"], found)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFunnelLoneCard(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.create_ask({**ASK, "command": "make lone", "timeout": 3600})

    def test_chromium_names_the_one_card_hidden_by_the_filter_and_show_all_brings_it_back(self):
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 768, "url": f"http://{self.host}/?lone#tasks/match", "wait": 1500, "probe": probe(LONE), "shot": str(OUT / "chromium-lone.png")}
        data = self.drive([step], None, init=deck.INIT)
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["badge"], {"count": "1", "warn": "1", "active": "1"}, found)
        self.assertEqual((found["words"], found["button"]), ("1 card hidden by your filter", "Show all"), found)
        self.assertTrue(found["back"], found)
        self.assertEqual(found["after"], {"count": "", "warn": "0", "active": "0"}, found)
        self.assertFalse(found["wide"], found)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFunnelResources(HubCase):
    drive = base.OrchestratorE2ECase.drive
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        super().setUp()
        now = int(time.time())
        self.start = now - now % 60 - w4.ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        (folder / "samples.jsonl").write_text(self.jsonl([self.sample(index) for index in range(w4.ROWS)]), encoding="utf-8")
        (folder / "tokens.jsonl").write_text(self.jsonl([{"t": now - 60, "agent": "Skills", "model": "claude-opus-5-5", "input": 40, "output": 2, "cache_read": 0, "cache_write": 0, "account": EMAIL}]), encoding="utf-8")
        reset = {"day": (datetime.datetime.now().isoweekday() % 7 + 3) % 7, "time": "12:00"}
        self.httpd.hub.accounts.ledger.add(accounts.valid_account({"provider": "Anthropic", "email": EMAIL, "reset": reset, "resubscribe": "", "autorenew": True, "limit": 1000, "note": "seat"}))

    def test_chromium_hides_a_series_and_an_accounts_column_through_the_funnel_and_keeps_the_column_hidden(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = []
        for width, height in base.WIDTHS:
            steps += [
                {"width": width, "height": height, "url": f"http://{self.host}/?{width}#resources", "wait": 1500, "probe": probe(RESOURCES), "shot": str(OUT / f"chromium-{width}-resources.png")},
                {"width": width, "height": height, "url": f"http://{self.host}/?{width}-kept#resources", "wait": 1500, "probe": probe(KEPT), "shot": str(OUT / f"chromium-{width}-kept.png")},
            ]
        data = self.drive(steps, None, init=deck.INIT)
        (OUT / "chromium-funnel-resources.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            found, kept = next(results), next(results)
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["legend"][0], "Legend", found)
                self.assertTrue(found["fitsLegend"] and found["fitsColumns"], found)
                self.assertEqual(found["series"]["pressed"], "false", found)
                self.assertEqual(found["series"]["badge"]["active"], "1", found)
                self.assertEqual(found["series"]["tokens"]["active"], "0", found)
                self.assertIn("Email", found["before"], found)
                self.assertEqual(len(found["after"]["heads"]), len(found["before"]) - 1, found)
                self.assertEqual(found["after"]["badge"]["active"], "1", found)
                self.assertEqual((found["wide"], kept["wide"]), (False, False), found)
                self.assertNotIn("Email", kept["heads"], kept)
                self.assertEqual(kept["stored"], {"columns": ["email"]}, kept)


if __name__ == "__main__":
    unittest.main()
