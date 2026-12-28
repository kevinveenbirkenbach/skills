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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-204-shots")))
DELAYED = deck.INIT.replace(
    'if (url === "/api/inbox/approve" && options && typeof options.body === "string") {\n      window.e2eSubmits.push(JSON.parse(options.body).items.map((item) => [item.kind, item.id, item.verb]));\n    }',
    'if (url === "/api/inbox/approve" && options && typeof options.body === "string") {\n      window.e2eSubmits.push(JSON.parse(options.body).items.map((item) => [item.kind, item.id, item.verb]));\n'
    '      return window.e2eWaits.until(() => window.e2eRead, 20000).then(() => real(input, options));\n    }')
PROBE = """(async () => {@HELPERS@@CARD@@STEPS@
  if (!(await until(() => card(), 10000)) || !(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "D", shiftKey: true, bubbles: true, cancelable: true}));
  await rest();
  const button = () => document.querySelector(".match-release");
  const rows = () => all(".match-release-card .match-decision").map((row) => row.dataset.card);
  const chips = () => all(".match-release-card .match-decision[data-release]").map((row) => row.dataset.release);
  const before = rows();
  button().click();
  button().click();
  await need("the key state of the release", () => button().dataset.state === "key" && chips().length);
  const during = {state: button().dataset.state, disabled: button().disabled, chips: chips(), rows: rows(), labelled: all(".match-release-state").every((chip) => chip.getAttribute("aria-label"))};
  window.e2eRead = true;
  await until(() => chips().length && !chips().includes("key"), 15000);
  const after = {state: button() ? button().dataset.state : null, chips: chips(), rows: rows()};
  return {before, during, after, submits: window.e2eSubmits.length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestReleaseCardStates(deck.ReleaseDeck):
    def test_chromium_walks_the_rows_from_the_key_to_done_and_keeps_the_button_disabled_meanwhile(self):
        self.assertNotEqual(DELAYED, deck.INIT)
        probe = deck.probe(PROBE)
        step = {"width": 1366, "height": 900, "url": f"{self.base}?states#tasks/match", "probe": probe, "shot": str(OUT / "chromium-release-states.png")}
        OUT.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=DELAYED)
        (OUT / "chromium-release-states.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["during"]["state"], found["during"]["disabled"], found["during"]["labelled"]), ("key", True, True), found)
        self.assertTrue(found["during"]["chips"] and set(found["during"]["chips"]) == {"key"}, found)
        self.assertEqual(len(found["after"]["chips"]), 3, found)
        self.assertLessEqual(set(found["after"]["chips"]), {"signed", "runs", "done"}, found)
        self.assertIn(found["after"]["state"], ("released", "settled"), found)
        for phase in ("during", "after"):
            self.assertEqual(sorted(found[phase]["rows"]), sorted(found["before"]), (phase, found))
        self.assertEqual(found["submits"], 3, found)


if __name__ == "__main__":
    unittest.main()
