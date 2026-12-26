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

import test_match_release_card_e2e as deck
from hub_support import ASK

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-097-show-shots")))
KEY = "kvb-orchestrator.match-show"
MENU = """
  const shownMenu = () => document.querySelector(".ctx-menu:not([hidden])");
  const showItems = () => all('.ctx-item[data-scope="match-show"]', shownMenu() || document.createElement("div"));
  const showRead = () => showItems().map((node) => [text(node.querySelector(".ctx-label")), text(node.querySelector(".muted")), node.getAttribute("role"), node.getAttribute("aria-checked")]);
  const showItem = (label) => showItems().find((node) => text(node.querySelector(".ctx-label")) === label);
  const rightClick = (node) => {
    const box = node.getBoundingClientRect();
    return !node.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, clientX: box.left + 8, clientY: box.top + 4}));
  };
  const closeMenu = async () => {
    if (shownMenu()) {
      shownMenu().dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
    }
    await until(() => !shownMenu(), 3000);
  };
  const deckIds = () => [...new Set(all("#main .match-stack [data-card]").map((node) => node.dataset.card))];
  const hiddenHead = () => {
    const eye = document.querySelector('#page-hidden .hidden-eye[data-page="match"]');
    return eye ? [eye.dataset.state, text(eye.querySelector(".hidden-eye-count"))] : null;
  };
"""
FIRST = """(async () => {@HELPERS@@CARD@@STEPS@@MENU@
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(400);
  const found = {head: hiddenHead(), asks: deckIds().filter((id) => id.startsWith("ask:")).length};
  found.prevented = rightClick(card().querySelector(".match-title"));
  await until(shownMenu, 3000);
  found.menu = showRead();
  showItem("Ask").click();
  await sleep(400);
  found.open = Boolean(shownMenu());
  found.ask = showItem("Ask") ? showItem("Ask").getAttribute("aria-checked") : null;
  await closeMenu();
  await until(() => !deckIds().some((id) => id.startsWith("ask:")), 4000);
  await sleep(400);
  found.after = {asks: deckIds().filter((id) => id.startsWith("ask:")).length, head: hiddenHead(), stored: JSON.stringify((ViewStore.get("funnel.widgets")["tasks/match"] || {}).show || [])};
  for (let tries = 0; tries < 6 && !card().querySelector(".match-file tr[data-line]"); tries += 1) {
    const id = card().dataset.card;
    key("q");
    await until(() => card() && card().dataset.card !== id, 3000);
    await sleep(250);
  }
  const row = card().querySelector(".match-file tr[data-line]");
  if (row) {
    rightClick(row);
    found.comment = {field: Boolean(await until(() => card().querySelector(".match-comment textarea"), 3000)), menu: Boolean(shownMenu())};
    card().querySelector(".match-comment .btn.ghost").click();
    await sleep(300);
  }
  return found;
})()"""
SECOND = """(async () => {@HELPERS@@CARD@@STEPS@@MENU@
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(400);
  const found = {reloaded: {asks: deckIds().filter((id) => id.startsWith("ask:")).length, head: hiddenHead(), stored: JSON.stringify((ViewStore.get("funnel.widgets")["tasks/match"] || {}).show || [])}};
  const decidedId = await walkCard("d");
  await until(() => !card() || card().dataset.card !== decidedId, 4000);
  await sleep(300);
  const funnel = () => document.querySelector("#dock-filter details#task-filter");
  Funnel.open(Funnel.VIEW_CAT);
  found.opened = Boolean(await until(() => funnel() && funnel().open, 3000));
  for (const id of ["commit", "command"]) {
    funnel().querySelector(`[data-funnel-widget="tasks/match"][data-funnel-item="${id}"]`).click();
    await sleep(300);
  }
  funnel().open = false;
  await until(releasing, 4000);
  await sleep(400);
  found.release = {front: releasing(), listed: all("#main .match-decision").map((node) => node.dataset.card), decided: decidedId, head: hiddenHead()};
  key("Backspace");
  const empty = await until(() => document.querySelector("#main .match-deck > .match-empty"), 4000);
  await sleep(300);
  const glass = empty ? empty.querySelector("button.match-glass") : null;
  found.empty = empty ? {glass: Boolean(glass), running: glass ? glass.getAnimations({subtree: true}).length > 0 : false, lines: all("#main .match-show-all, #main .match-hidden-badge, #main .match-all-hidden").length,
    said: /show all|[0-9]+ (cards? )?hidden/i.test(`${text(empty)} ${empty.title || ""}`), head: hiddenHead(), stored: JSON.stringify((ViewStore.get("funnel.widgets")["tasks/match"] || {}).show || [])} : null;
  Funnel.open(Funnel.VIEW_CAT);
  const showAll = await until(() => funnel() && funnel().open && funnel().querySelector(".funnel-all"), 3000);
  found.menuShowAll = Boolean(showAll);
  if (showAll) {
    showAll.click();
  }
  funnel().open = false;
  await until(card, 4000);
  await sleep(400);
  found.restored = {cards: deckIds().filter((id) => id !== "release").length, asks: deckIds().filter((id) => id.startsWith("ask:")).length, head: hiddenHead(), stored: JSON.stringify((ViewStore.get("funnel.widgets")["tasks/match"] || {}).show || [])};
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchShowFilter(deck.ReleaseDeck):
    def setUp(self):
        super().setUp()
        self.ask = self.create_ask({**ASK, "command": "make show", "timeout": 3600})

    def step(self, name: str, template: str) -> dict:
        probe = deck.probe(template.replace("@MENU@", MENU), key=KEY)
        return {"width": 1366, "height": 900, "url": f"{self.base}?{name}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{name}.png")}

    def test_chromium_hides_a_kind_remembers_it_across_a_reload_draws_no_count_or_show_all_on_the_empty_deck_and_the_menus_show_all_restores_it(self):
        OUT.mkdir(parents=True, exist_ok=True)
        data = self.drive([self.step("show-first", FIRST), self.step("show-reload", SECOND)], None, init=deck.INIT)
        (OUT / "chromium-show.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        first, second = data["results"]
        self.assertNotIn("error", first, first)
        self.assertNotIn("error", second, second)
        self.assertEqual((first["head"], first["asks"], first["prevented"]), (["none", ""], 1, True), first)
        menu = first["menu"]
        self.assertEqual([row[0] for row in menu], ["Commit", "Command", "Ask", "Decision", "Rule", "Bind", "Expired", "Stale", "Failed", "Waiting", "Greyed", "CLI only", "Agents", "GitHub PRs", "GitHub issues", "Show all"], first)
        kinds = menu[:-1]
        self.assertEqual([row[2] for row in menu], ["menuitemcheckbox"] * len(kinds) + ["menuitem"], first)
        self.assertEqual([row[3] for row in kinds], ["true"] * len(kinds), first)
        counts = {row[0]: row[1] for row in kinds}
        self.assertEqual({label: counts[label] for label in ("Commit", "Command", "Ask", "Decision", "Rule", "Stale", "Agents", "GitHub PRs", "GitHub issues")}, {"Commit": "3", "Command": "1", "Ask": "1", "Decision": "0", "Rule": "0", "Stale": "1", "Agents": "5", "GitHub PRs": "0", "GitHub issues": "0"}, first)
        self.assertTrue(all(counts[label].isdigit() for label in ("Expired", "Greyed")), first)
        self.assertEqual((first["open"], first["ask"]), (True, "false"), first)
        self.assertEqual(first["after"], {"asks": 0, "head": ["hidden", "1"], "stored": '["ask"]'}, first)
        self.assertEqual(first["comment"], {"field": True, "menu": False}, first)
        self.assertEqual(second["reloaded"], {"asks": 0, "head": ["hidden", "1"], "stored": '["ask"]'}, second)
        self.assertTrue(second["opened"], second)
        release = second["release"]
        self.assertTrue(release["front"], second)
        self.assertIn(release["decided"], release["listed"], second)
        self.assertEqual(release["head"], ["hidden", "4"], second)
        self.assertEqual({key: value for key, value in second["empty"].items() if key != "stored"}, {"glass": True, "running": True, "lines": 0, "said": False, "head": ["hidden", "5"]}, second)
        self.assertNotEqual(second["empty"]["stored"], "[]", second)
        self.assertTrue(second["menuShowAll"], second)
        self.assertEqual(second["restored"]["asks"], 1, second)
        self.assertEqual((second["restored"]["head"], second["restored"]["stored"]), (["none", ""], "[]"), second)
        self.assertGreaterEqual(second["restored"]["cards"], 5, second)
        self.assertFalse(second["wide"], second)


if __name__ == "__main__":
    unittest.main()
