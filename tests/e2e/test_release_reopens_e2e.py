from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import test_match_release_card_e2e as deck
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-release-reopens-shots")))
NEW = "review:e2e-new"
INIT = """() => {
  const real = window.fetch.bind(window);
  window.e2eSubmits = [];
  window.e2eExtra = [];
  window.e2eHold = false;
  const held = () => (window.e2eHold ? new Promise((resolve) => setTimeout(resolve, 100)).then(held) : Promise.resolve());
  window.fetch = async (input, options) => {
    const url = String(input && input.url ? input.url : input);
    if (url === "/api/match" && window.e2eExtra.length) {
      const served = await (await real(input, {...options, headers: {}})).json();
      return new Response(JSON.stringify({...served, cards: [...served.cards, ...window.e2eExtra]}), {headers: {"Content-Type": "application/json"}});
    }
    const extra = window.e2eExtra.find((one) => url === `/api/match/diff?id=${encodeURIComponent(one.id)}`);
    if (extra) {
      return new Response(JSON.stringify({...window.e2eDiff, id: extra.id, hash: extra.hash}), {headers: {"Content-Type": "application/json"}});
    }
    if (url === "/api/inbox/approve" && options && typeof options.body === "string") {
      window.e2eSubmits.push(JSON.parse(options.body).items.map((item) => [item.kind, item.id, item.verb]));
      await held();
    }
    return real(input, options);
  };
}"""
PROBE = """(async () => {@HELPERS@@CARD@@STEPS@
  if (!(await until(() => card(), 10000)) || !(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "D", shiftKey: true, bubbles: true, cancelable: true}));
  await sleep(300);
  const template = (await served()).find((one) => one.id === "@COMMIT@");
  if (!template) {
    return {error: "no commit card to copy"};
  }
  window.e2eDiff = await (await fetch(`/api/match/diff?id=${encodeURIComponent(template.id)}`, {cache: "no-store"})).json();
  const button = () => document.querySelector("#main .match-release");
  const look = () => (button() ? {state: button().dataset.state, disabled: button().disabled, aria: button().getAttribute("aria-disabled"), label: name(button())} : null);
  const chips = () => all(".match-release-card .match-decision[data-release]").map((row) => row.dataset.release);
  const rows = () => all(".match-release-card .match-decision").map((row) => [row.dataset.card, row.dataset.release || null]);
  const toRelease = async () => {
    if (!releasing()) {
      document.querySelector("#page-tools .match-open-overview").click();
    }
    return Boolean(await until(releasing, 6000));
  };
  const decideNew = async () => {
    window.e2eExtra = [{...template, id: "@NEW@", ref: "e2e-new", hash: "e2e", title: "e2e: arrived meanwhile"}];
    await until(() => document.querySelector('#main .match-deck-dot[data-card="@NEW@"]'), 15000);
    if (!(await pick("@NEW@"))) {
      return false;
    }
    await walkCard("d");
    await until(() => !card() || card().dataset.card !== "@NEW@", 4000);
    await sleep(200);
    return toRelease();
  };
  if (@DURING_KEY@) {
    window.e2eHold = true;
    button().click();
    if (!(await until(() => chips().includes("key"), 8000))) {
      return {error: "no key state", look: look()};
    }
    const decided = await decideNew();
    await sleep(400);
    const keyed = {look: look(), chips: chips(), rows: rows()};
    window.e2eHold = false;
    return {decided, keyed};
  }
  button().click();
  if (!(await until(() => chips().length && !chips().includes("key"), 20000))) {
    return {error: "the key never settled", look: look()};
  }
  const settled = {look: look(), chips: chips()};
  const decided = await decideNew();
  await sleep(400);
  return {settled, decided, reopened: {look: look(), chips: chips(), rows: rows()}, submits: window.e2eSubmits.length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestReleaseReopens(deck.ReleaseDeck):
    def run_probe(self, name: str, during_key: bool) -> dict:
        """Args:
            name: the screenshot and JSON name.
            during_key: whether the new card is decided while the approve request is held, so every row waits for the key.

        Returns:
            PROBE's result at 1366 px.
        """
        OUT.mkdir(parents=True, exist_ok=True)
        probe = deck.probe(PROBE, commit=f"review:{self.commit}", new=NEW, during_key="true" if during_key else "false")
        step = {"width": 1366, "height": 900, "url": f"{self.base}?{name}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{name}.png")}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=INIT)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_a_card_decided_while_released_rows_still_run_reopens_release(self):
        found = self.run_probe("reopens", during_key=False)
        self.assertTrue(found["decided"], found)
        self.assertNotIn("key", found["settled"]["chips"], found)
        self.assertTrue(set(found["reopened"]["chips"]) & {"signed", "runs", "needs"}, found)
        self.assertEqual((found["reopened"]["look"]["state"], found["reopened"]["look"]["disabled"], found["reopened"]["look"]["label"]), ("release", False, "Release"), found)
        self.assertIn([NEW, None], found["reopened"]["rows"], found)

    def test_chromium_a_card_decided_while_the_passkey_turns_keeps_the_key_state(self):
        found = self.run_probe("never-past-key", during_key=True)
        self.assertTrue(found["decided"], found)
        self.assertIn("key", found["keyed"]["chips"], found)
        self.assertIn([NEW, None], found["keyed"]["rows"], found)
        self.assertEqual((found["keyed"]["look"]["state"], found["keyed"]["look"]["disabled"]), ("key", True), found)
        self.assertNotEqual(found["keyed"]["look"]["label"], "Release", found)


if __name__ == "__main__":
    unittest.main()
