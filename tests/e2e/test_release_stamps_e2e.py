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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-230-shots")))
TAIL = "    return real(input, options);\n  };\n}"
JOBS = deck.INIT.replace(TAIL, """    if (url.startsWith("/api/state") && window.e2eJobs) {
      return real(input, options).then(async (response) => {
        if (!response.ok) {
          return response;
        }
        const data = await response.json();
        (data.inbox || []).forEach((item) => {
          const job = window.e2eJobs[`${item.kind}:${item.id}`];
          if (job) {
            item.job = job;
          }
        });
        return new Response(JSON.stringify(data), {headers: {"Content-Type": "application/json"}});
      });
    }
""" + TAIL)
PROBE = """(async () => {@HELPERS@@CARD@@STEPS@
  if (!(await until(() => card(), 10000)) || !(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "D", shiftKey: true, bubbles: true, cancelable: true}));
  await rest();
  const ids = all(".match-release-card .match-decision").map((row) => row.dataset.card);
  window.e2eJobs = {"@COMMAND@": {status: "running"}};
  const chips = () => all(".match-release-card .match-decision[data-release]").map((row) => row.dataset.release);
  const stamp = (id) => {
    const accept = document.querySelector("#main .match-stack > .match-actions .match-accept");
    if (card() && card().dataset.card === id && accept && accept.dataset.running === "true") {
      return ["runs", accept.getAttribute("aria-label"), accept.dataset.tip];
    }
    const row = document.querySelector(`#main .match-release-card .match-decision[data-card="${id}"][data-release]`);
    const chip = row && row.querySelector(".match-release-state");
    return chip ? [row.dataset.release, chip.getAttribute("aria-label"), chip.title] : null;
  };
  const walk = [];
  const last = {};
  const sampler = window.setInterval(() => {
    const found = stamp("@COMMAND@");
    if (found && walk[walk.length - 1] !== found[0]) {
      walk.push(found[0]);
    }
    ids.forEach((id) => {
      last[id] = stamp(id) || last[id] || null;
    });
  }, 100);
  let [frames, keyed, left] = [0, null, null];
  const frame = () => {
    frames += 1;
    window.requestAnimationFrame(frame);
  };
  window.requestAnimationFrame(frame);
  new MutationObserver(() => {
    const now = {ms: Math.round(performance.now()), frames};
    keyed = keyed || (chips().length && !chips().includes("key") ? now : null);
    left = left || (keyed && card() && !releasing() ? {ms: now.ms - keyed.ms, frames: now.frames - keyed.frames} : null);
  }).observe(document.getElementById("main"), {childList: true, subtree: true});
  document.querySelector("#main .match-release").click();
  if (!(await e2eWaits.until(() => keyed, 20000))) {
    return {error: `the key never answered: ${chips().join(",")}`};
  }
  await e2eWaits.until(() => left, 5000);
  const front = card() ? card().dataset.card : null;
  const walked = ids.map((id) => [id, last[id] || null]);
  await until(() => walk.includes("runs"), 15000);
  window.e2eJobs = {"@COMMAND@": {status: "failed", code: 2}};
  const token = await until(() => releasing() || document.querySelector("#main .match-deck-key"), 20000);
  if (token && !releasing()) {
    token.click();
  }
  const failed = await until(() => {
    const found = stamp("@COMMAND@");
    return found && found[0] === "failed" ? found : null;
  }, 20000);
  await dwell(5000, "a failed row has to outlive the 4 seconds after which a done row fades");
  await need("the done rows to leave the release card", () => ids.every((id) => id === "@COMMAND@" || !stamp(id)));
  window.clearInterval(sampler);
  const kept = ids.map((id) => [id, stamp(id)]);
  const held = card() ? card().dataset.card : null;
  const dismiss = document.querySelector('#main .match-release-card .match-decision[data-card="@COMMAND@"] .match-release-dismiss');
  if (dismiss) {
    dismiss.click();
    await rest();
  }
  return {ids, left, front, walked, walk, failed, kept, held, dismissed: dismiss ? !stamp("@COMMAND@") : null, released: !document.querySelector("#main .match-release-card"), submits: window.e2eSubmits.length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestReleaseStamps(deck.ReleaseDeck):
    def test_chromium_the_release_card_leaves_after_the_key_and_the_stamps_walk_to_done_or_keep_the_exit(self):
        self.assertNotEqual(JOBS, deck.INIT)
        command = "operator:operator/issue"
        step = {"width": 1366, "height": 900, "url": f"{self.base}?stamps#tasks/match", "probe": deck.probe(PROBE, command=command), "shot": str(OUT / "chromium-release-stamps.png")}
        OUT.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=JOBS)
        (OUT / "chromium-release-stamps.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(len(found["ids"]), 3, found)
        self.assertIn(command, found["ids"], found)
        self.assertIsNotNone(found["left"], found)
        self.assertGreaterEqual(found["left"]["ms"], 900, found)
        self.assertLessEqual(found["left"]["frames"], 150, found)
        self.assertNotEqual(found["front"], "release", found)
        walked = dict(found["walked"])
        self.assertIsNotNone(walked[command], found)
        self.assertIn(walked[command][0], ("signed", "runs"), found)
        for done in (one for one in found["ids"] if one != command):
            self.assertEqual(walked[done][:2], ["done", "Done"], found)
        self.assertEqual(found["walk"][-1], "failed", found)
        self.assertIn("runs", found["walk"], found)
        self.assertEqual([one for one in found["walk"][1:] if one not in ("signed", "runs", "failed")], [], found)
        self.assertIn(found["walk"][0], ("key", "signed", "runs"), found)
        self.assertEqual(found["failed"][:2], ["failed", "Exit 2"], found)
        kept = dict(found["kept"])
        self.assertEqual(kept[command][:2], ["failed", "Exit 2"], found)
        self.assertEqual([one for one in found["ids"] if one != command and kept[one]], [], found)
        self.assertEqual(found["held"], "release", found)
        self.assertEqual((found["dismissed"], found["released"]), (True, True), found)
        self.assertEqual(found["submits"], 3, found)


if __name__ == "__main__":
    unittest.main()
