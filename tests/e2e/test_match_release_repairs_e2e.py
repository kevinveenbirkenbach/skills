"""Requirement 092 in Chromium: an accepted Ask that expires before the release turns its row red with its expiry and
greys Release, Cancel drops it, the verdict menu changes a decision and greys Accept on the expired card, Back to the
stack puts the card last, and a 409 of the release names the card's title and status in its toast and reddens its row."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import match_deck_kit as deck_kit
from hub_case import HubCase
from hub_support import ASK, OPTIONS, signing
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-092-release-repairs-shots")))
AGO = 120
MARK = "e" * 64
PICK = "operator:operator/pick"
PICK_TITLE = "Merge the hub now?"
EXPIRED = re.compile(r"expired \d{2}:\d{2}")
FLOW = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-card.front");
  const front = () => (card() ? card().dataset.card : null);
  const key = (name) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  const row = (id) => document.querySelector(`#main .match-decision[data-card="${id}"]`);
  const release = () => document.querySelector("#main .match-release");
  const cancel = () => document.querySelector("#main .match-drop");
  const look = (id) => (row(id) ? {verdict: row(id).dataset.verdict, word: text(row(id).querySelector(".match-verdict")), bad: row(id).dataset.bad, note: text(row(id).querySelector(".match-decision-note"))} : null);
  const menu = async (id) => {
    const pill = row(id).querySelector("details.match-verdict-menu > summary");
    pill.click();
    await until(() => row(id).querySelector("details.match-verdict-menu[open]"), 2000);
    return all(".menu-item", row(id)).map((item) => {
      const why = item.querySelector(".match-verdict-why");
      return [text(item).replace(why ? text(why) : "", "").trim(), item.disabled, item.title];
    });
  };
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const decided = [];
  for (let step = 0; step < 6 && card() && front() !== "release"; step += 1) {
    const id = front();
    if (id.startsWith("ask:")) {
      key("d");
    } else {
      card().querySelector(".match-options button.option:not(.recommended)").click();
    }
    decided.push(id);
    await e2eWaits.until(() => front() && front() !== id, 3000);
  }
  if (front() !== "release") {
    return {error: `release card not reached: ${front()}`, decided};
  }
  const found = {decided, before: {rows: all("#main .match-decision").map((one) => [one.dataset.card, one.dataset.bad]), release: release().getAttribute("aria-disabled"), cancel: cancel().disabled}};
  const choice = decided.find((id) => id.startsWith("decision:") && id !== "@PICK@");
  const ask = decided.find((id) => id.startsWith("ask:"));
  if (!row("@PICK@")) {
    return {error: "no pick row on the release card", decided, rows: all("#main .match-decision").map((one) => one.dataset.card)};
  }
  found.pickMenu = await menu("@PICK@");
  [...row("@PICK@").querySelectorAll(".menu-item")].find((item) => text(item).startsWith("Pick: Merge now")).click();
  await until(() => look("@PICK@") && look("@PICK@").word.includes("Merge now"), 2000);
  found.picked = look("@PICK@");
  await askOpened("@MARK@");
  const glass = document.querySelector(".match-glass");
  if (glass) {
    glass.click();
  }
  const expired = await until(() => row(ask) && row(ask).dataset.bad === "true", 20000);
  found.expired = {red: Boolean(expired), row: look(ask), release: release().getAttribute("aria-disabled"), tip: release().dataset.tip, cancel: cancel().disabled, cancelTip: cancel().dataset.tip};
  found.askMenu = await menu(ask);
  cancel().click();
  await until(() => !row(ask), 3000);
  found.cancelled = {row: Boolean(row(ask)), dots: all(`#main .match-deck-dot[data-card="${ask}"]`).length, release: release().getAttribute("aria-disabled"), cancel: cancel().disabled, front: front()};
  row(choice).querySelector(".match-undecide").click();
  const order = () => all("#main .match-deck-dot[data-card]").sort((a, b) => Number(a.dataset.turn) - Number(b.dataset.turn)).map((dot) => dot.dataset.card);
  await until(() => !row(choice) && order().at(-1) === choice, 3000);
  found.back = {front: front(), order: order(), choice};
  const send = window.fetch.bind(window);
  let refused = 0;
  window.fetch = async (path, init) => {
    if (String(path) === "/api/inbox/approve" && !refused) {
      refused += 1;
      return new Response(JSON.stringify({id: "operator/pick", status: "expired"}), {status: 409, headers: {"Content-Type": "application/json"}});
    }
    return send(path, init);
  };
  const shown = new Set(all("#toasts .toast"));
  release().click();
  found.toast = await until(() => all("#toasts .toast").filter((node) => !shown.has(node)).map(text).find((entry) => entry.includes("not possible")), 15000);
  await until(() => look("@PICK@") && look("@PICK@").bad === "true", 3000);
  found.refused = {row: look("@PICK@"), approves: refused};
  found.wide = document.documentElement.scrollWidth > window.innerWidth + 1;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchReleaseRepairs(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.write_council({"rasci.json": {"operator/pick": {"title": PICK_TITLE, "workdir": "/repo", "description": "the gate is green", "check": "decision", "options": OPTIONS, "recommended": "Merge now", "roles": {"Skills": "A", "Operator": "R"}}}})
        self.ask = self.create_ask({**ASK, "call_key": signing.call_key("Bash", {"command": ASK["command"]}), "timeout": 600})
        decided = self.tool("decision_request", {"question": "Name the release?", "options": OPTIONS, "agent": "Skills", "recommended": ""})
        self.assertFalse(decided["isError"], decided)
        self.choice = decided["structuredContent"]["id"]

    def expire_ask(self) -> None:
        self.httpd.hub.asks.change(self.ask, {"expires": time.time() - AGO})

    def test_chromium_reddens_an_expired_accept_cancels_it_changes_a_verdict_and_names_a_refused_card(self):
        OUT.mkdir(parents=True, exist_ok=True)
        flow = FLOW.replace("@HELPERS@", base.HELPERS + deck_kit.ASK_OPENED).replace("@PICK@", PICK).replace("@MARK@", MARK)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?092#tasks/match", "probe": flow, "shot": str(OUT / "chromium-1366-refused.png")}
        with mock.patch.object(batches, "UNDO", 0.3), deck_kit.on_opened_ask(self.httpd.hub, MARK, self.expire_ask):
            data = self.drive([step], self.authenticator())
        (OUT / "chromium-release-repairs.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error and "409" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        ask, choice = f"ask:{self.ask}", f"decision:{self.choice}"
        self.assertCountEqual(found["decided"], [ask, PICK, choice])
        self.assertEqual(sorted(found["before"]["rows"]), sorted([[ask, "false"], [PICK, "false"], [choice, "false"]]), found)
        self.assertEqual((found["before"]["release"], found["before"]["cancel"]), ("false", True), found)
        self.assertIn("Pick: Merge now", [word for word, _, _ in found["pickMenu"]], found)
        self.assertEqual((found["picked"]["verdict"], found["picked"]["bad"]), ("accept", "false"), found)
        self.assertIn("Merge now", found["picked"]["word"], found)
        expired = found["expired"]
        self.assertTrue(expired["red"], found)
        self.assertRegex(expired["row"]["note"], EXPIRED)
        self.assertEqual((expired["release"], expired["cancel"]), ("true", False), found)
        self.assertIn(ASK["command"], expired["tip"], found)
        self.assertRegex(expired["tip"], EXPIRED)
        self.assertIn(ASK["command"], expired["cancelTip"], found)
        accept = [entry for entry in found["askMenu"] if entry[0] == "Accept"]
        self.assertEqual(len(accept), 1, found)
        self.assertTrue(accept[0][1], found)
        self.assertRegex(accept[0][2], EXPIRED)
        self.assertEqual(found["cancelled"], {"row": False, "dots": 0, "release": "false", "cancel": True, "front": "release"}, found)
        self.assertEqual(found["back"]["front"], "release", found)
        self.assertEqual(found["back"]["order"][-1], choice, found)
        self.assertIn(PICK_TITLE, found["toast"], found)
        self.assertIn("expired", found["toast"], found)
        self.assertNotIn("{", found["toast"], found)
        self.assertEqual((found["refused"]["row"]["bad"], found["refused"]["approves"]), ("true", 1), found)
        self.assertIn("the hub refused it: expired", found["refused"]["row"]["note"], found)
        self.assertFalse(found["wide"], found)
        self.assertEqual(self.runner_jobs(), [])


if __name__ == "__main__":
    unittest.main()
