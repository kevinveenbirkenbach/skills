from __future__ import annotations

import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base

DOCUMENT = "# 206 - Tend Trigger\n\nWake only on change.\n\n```mermaid\nflowchart TD\n    A --> B\n```\n"
PROBE = """(async () => {@HELPERS@
  const peek = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"], #main .match-deck-dot[data-card="@REF@"]'), 10000);
  if (peek && peek.classList.contains("match-deck-dot")) {
    peek.click();
  }
  const doc = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"] .decision-doc'), 10000);
  if (!doc) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const view = await until(() => doc.querySelector(".md-view h1"), 8000);
  const diagram = await until(() => doc.querySelector('.md-mermaid:not([data-state="source"])'), 10000);
  return {open: doc.open, path: text(doc.querySelector("summary code")), heading: view ? text(view) : null, diagram: diagram ? diagram.dataset.state : null};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestDecisionDocuments(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        arguments = {"question": "Write 206?", "options": [{"label": "Write it", "description": "write"}, {"label": "Discard", "description": "drop"}],
                     "agent": "Skills session", "recommended": "Write it", "documents": [{"path": "docs/requirements/206-tend-trigger.md", "text": DOCUMENT}]}
        result = self.tool("decision_request", arguments)
        self.assertFalse(result["isError"], result)
        self.decision = result["structuredContent"]["id"]

    def test_chromium_renders_the_documents_of_a_decision_on_its_match_card(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@REF@", f"decision:{self.decision}")
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?docs{width}#tasks/match", "wait": 1500, "probe": probe,
                  "shot": self.shot(f"chromium-{width}-decision-documents")} for width, height in ((1366, 768), (390, 844))]
        data = self.drive(steps, None)
        (base.OUT / "chromium-decision-documents.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        for result in data["results"]:
            with self.subTest(result=result):
                self.assertNotIn("error", result, result)
                self.assertEqual((result["open"], result["path"], result["heading"]), (True, "docs/requirements/206-tend-trigger.md", "206 - Tend Trigger"))
                self.assertEqual(result["diagram"], "drawn")


if __name__ == "__main__":
    unittest.main()
