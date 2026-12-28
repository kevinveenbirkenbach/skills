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
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-122-no-action-shots")))
CALM = [{"name": "prefers-reduced-motion", "value": "reduce"}]
ARRIVING = "operator:operator/acts"
QUEUED = ["operator:operator/runs", "operator:operator/waits"]
INIT = """() => {
  const real = window.fetch.bind(window);
  window.arrive = false;
  window.fetch = async (url, options) => {
    const response = await real(url, options);
    if (url !== "/api/match" || window.arrive || !response.ok) {
      return response;
    }
    const data = await response.clone().json();
    data.cards = (data.cards || []).filter((card) => card.id !== "@ARRIVING@");
    return new Response(JSON.stringify(data), {status: response.status, headers: {"content-type": "application/json"}});
  };
}""".replace("@ARRIVING@", ARRIVING)
LOOK = """
  const card = () => document.querySelector("#main .match-card.front");
  const top = () => (card() ? card().dataset.card : null);
  const peeks = () => [...document.querySelectorAll("#main .match-deck-dot")].filter((dot) => dot.dataset.turn !== "0").sort((a, b) => a.dataset.turn - b.dataset.turn).map((dot) => dot.dataset.card);
  const press = (key) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));
  const tally = () => text(document.querySelector("#page-tools .match-tally"));
"""
ORDER = """(async () => {@HELPERS@@LOOK@
  if (!(await until(() => top() && top().startsWith("operator:operator/do"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const first = {top: top(), peeks: peeks()};
  press("d");
  await until(() => tally() === "1" && top() && top() !== first.top, 4000);
  const accepted = {top: top(), peeks: peeks()};
  press("q");
  await until(() => top() === "release", 4000);
  const later = {top: top(), peeks: peeks()};
  await dwell(8000, "a deck that shuffles would have turned twice by now");
  return {first, accepted, later, still: top()};
})()"""
SHUFFLE = """(async () => {@HELPERS@@LOOK@
  const glides = [];
  new MutationObserver(() => {
    if (document.querySelector('#main .match-deck[data-shuffle="glide"]')) {
      glides.push(top());
    }
  }).observe(document.getElementById("main"), {subtree: true, attributeFilter: ["data-shuffle"]});
  if (!(await until(() => top() === "@QUEUED@", 20000))) {
    return {error: text(document.getElementById("main"))};
  }
  const first = top();
  press("d");
  const refused = await need("the notice of the refused accept", () => {
    const toast = all("#toasts .toast").map(text).find((words) => words.includes("not possible now"));
    return toast && {top: top(), tally: tally(), toast};
  });
  await until(() => top() && top() !== first, 10000);
  const moved = {top: top(), peeks: peeks(), glides: [...glides]};
  window.arrive = true;
  await until(() => top() === "@ARRIVING@", 6000);
  const arrived = {top: top(), peeks: peeks()};
  await dwell(8000, "a deck that still shuffles would have turned twice by now");
  return {first, refused, moved, arrived, still: top()};
})()"""
STILL = """(async () => {@HELPERS@@LOOK@
  if (!(await until(top, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const first = {top: top(), peeks: peeks()};
  await dwell(12000, "without reduced motion the deck would have turned four times by now");
  return {first, later: {top: top(), peeks: peeks()}};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@LOOK@", LOOK).replace("@ARRIVING@", ARRIVING).replace("@QUEUED@", QUEUED[1])


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchNoAction(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = work.name
        now = time.time()
        job = {"command": "true", "directory": work.name, "sha256": "0" * 64, "proof": None, "output": "", "finished": None, "dismissed": False, "code": None}
        self.httpd.hub.jobs.add({**job, "task": "operator/runs", "status": "running", "created_ts": now - 900, "started": now - 900})
        self.httpd.hub.jobs.add({**job, "task": "operator/waits", "status": "queued", "created_ts": now - 60, "started": None})

    def rows(self, tasks: tuple[str, ...]) -> None:
        """Args:
            tasks: the operator rows besides the RUNNING and the QUEUED one, each a runnable action card.
        """
        row = {"title": "true", "workdir": self.work, "description": "ship it", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}
        self.write_council({"rasci.json": {task: row for task in ("operator/runs", "operator/waits", *tasks)}})

    def run_steps(self, name: str, template: str, media: list[dict]) -> dict:
        OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{name}#tasks/match", "probe": probe(template), "shot": str(OUT / f"chromium-{name}.png"), "media": media}
        data = self.drive([step], None, "cdp.mjs", os.environ.get("CHROMIUM", "chromium"), INIT)
        (OUT / f"chromium-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        self.assertEqual(len(data["results"]), 1, data)
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_puts_action_cards_then_the_release_card_then_the_queued_cards(self):
        self.rows(("operator/do-one", "operator/do-two"))
        found = self.run_steps("order", ORDER, [])
        self.assertEqual(sorted(found["first"]["peeks"][-2:]), sorted(QUEUED), found)
        self.assertTrue(found["accepted"]["top"].startswith("operator:operator/do"), found)
        self.assertEqual(found["later"]["top"], "release", found)
        self.assertEqual(found["later"]["peeks"][0], found["accepted"]["top"], found)
        self.assertEqual(sorted(found["later"]["peeks"][1:]), sorted(QUEUED), found)
        self.assertEqual(found["still"], "release", found)

    def test_chromium_shuffles_an_idle_deck_and_stops_for_an_arriving_action_card(self):
        self.rows(("operator/acts",))
        found = self.run_steps("shuffle", SHUFFLE, [])
        self.assertIn(found["first"], QUEUED, found)
        self.assertEqual((found["refused"]["top"], found["refused"]["tally"]), (found["first"], "0"), found)
        self.assertIn("not possible now", found["refused"]["toast"] or "", found)
        self.assertNotEqual(found["moved"]["top"], found["first"], found)
        self.assertIn(found["first"], found["moved"]["glides"], found)
        self.assertEqual(found["moved"]["peeks"][-1], found["first"], found)
        self.assertEqual(found["arrived"]["top"], ARRIVING, found)
        self.assertEqual(sorted(found["arrived"]["peeks"]), sorted(QUEUED), found)
        self.assertEqual(found["still"], ARRIVING, found)

    def test_chromium_keeps_an_idle_deck_still_under_reduced_motion(self):
        self.rows(())
        found = self.run_steps("calm", STILL, CALM)
        self.assertIn(found["first"]["top"], QUEUED, found)
        self.assertEqual(found["later"], found["first"], found)


if __name__ == "__main__":
    unittest.main()
