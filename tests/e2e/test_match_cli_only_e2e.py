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

import hub_e2e_kit as base
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-cli-only-shots")))
WIDTHS = [(width, height) for width, height in base.WIDTHS if width in (1920, 390)]
FLOW = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-card.front");
  const badge = () => {
    const next = document.getElementById("tab-tasks").nextElementSibling;
    return next && next.matches(".badge-pill") ? next.querySelector(":scope > a.badge:not(.badge-running)") : null;
  };
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await until(() => badge() && !badge().hidden, 8000);
  const stamp = card().querySelector(".match-stamp");
  const accept = card().closest("#main").querySelector(".match-accept");
  const looked = {card: card().dataset.card, kind: stamp ? stamp.dataset.stamp : null, stamp: stamp ? text(stamp) : null, title: stamp ? stamp.getAttribute("data-tip") : null,
    copy: stamp ? Boolean(stamp.querySelector("button")) : false, greyed: card().hasAttribute("data-blocked"), accept: accept ? accept.disabled : null,
    badge: [text(badge()), badge().getAttribute("data-tip"), badge().className]};
  await Funnel.flip("tasks/match", "show", "greyed", true);
  await sleep(600);
  const greyedOff = card() ? card().dataset.card : null;
  await Funnel.flip("tasks/match", "show", "greyed", false);
  await ViewStore.set("filter.query", "agent:zz-nobody");
  await sleep(600);
  const otherAgent = card() ? card().dataset.card : null;
  await ViewStore.set("filter.query", "");
  await Funnel.flip("tasks/match", "show", "cli", true);
  await until(() => !card(), 4000);
  const cliOff = card() ? card().dataset.card : null;
  await Funnel.flip("tasks/match", "show", "cli", false);
  await until(card, 4000);
  return {looked, greyedOff, otherAgent, cliOff, back: card() ? card().dataset.card : null, wide: document.documentElement.scrollWidth > window.innerWidth + 1};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchCliOnly(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        row = {"title": "sudo swapoff -a", "workdir": work.name, "description": "free swap", "check": "manual", "roles": {"Skills": "A", "Operator": "R"}, "terminal": True, "cli_why": "its reason says CLI ONLY"}
        self.write_council({"rasci.json": {"operator/swap": row}})

    def test_chromium_shows_a_cli_only_card_counted_in_the_tasks_badge_and_hidden_only_by_its_own_state(self):
        OUT.mkdir(parents=True, exist_ok=True)
        flow = FLOW.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}#tasks/match", "wait": 1500, "probe": flow, "shot": str(OUT / f"chromium-{width}-cli-only.png")} for width, height in WIDTHS]
        data = self.drive(steps, None, "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-cli-only.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        self.assertEqual(len(data["results"]), len(WIDTHS), data)
        for (width, _), found in zip(WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                looked = found["looked"]
                self.assertEqual((looked["card"], looked["kind"], looked["stamp"], looked["greyed"], looked["copy"], looked["accept"]), ("operator:operator/swap", "terminal", "NEEDS YOU IN CLI", True, True, True), found)
                self.assertIn("its reason says CLI ONLY", looked["title"], found)
                self.assertIn("operator.py run in your terminal", looked["title"], found)
                self.assertEqual(looked["badge"], ["1", "0 to decide · 1 CLI only: open Match", "badge"], found)
                self.assertEqual((found["greyedOff"], found["otherAgent"], found["cliOff"], found["back"]), ("operator:operator/swap", "operator:operator/swap", None, "operator:operator/swap"), found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
