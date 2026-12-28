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

DOCUMENT = (
    "# L2 waiver evidence\n"
    "\n"
    "Per chunk verdicts:\n"
    "| Chunk | Files | Verdict | Notes |\n"
    "|:---|---:|:---:|---|\n"
    "| 00 | 47 po | clean | `a\\|b` clones |\n"
    "| 01 | 47 po | clean | 73 po |\n"
    "| 02 | 12 py | clean | none |\n"
    "\n"
    "```mermaid\n"
    "flowchart TD\n"
    "    A[\"🔎 Chunk\"] --> B{\"✅ clean?\"}\n"
    "    B -- \"yes\" --> C[\"🏁 Waive\"]\n"
    "```\n"
)
PROBE = """(async () => {@HELPERS@
  const peek = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"], #main .match-deck-dot[data-card="@REF@"]'), 10000);
  if (peek && peek.classList.contains("match-deck-dot")) {
    peek.click();
  }
  const doc = () => document.querySelector('#main .match-card.front[data-card="@REF@"] .decision-doc');
  if (!(await e2eWaits.until(doc, 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const diagram = await e2eWaits.until(() => doc().querySelector('.md-mermaid[data-state="drawn"] svg'), 15000);
  const table = await e2eWaits.until(() => doc().querySelector(".md-view .md-table table"), 8000);
  const rows = table ? all("tr", table) : [];
  return {
    rows: rows.length,
    cells: rows.map((row) => all("th, td", row).length),
    head: table ? all("thead th", table).map(text) : [],
    pipe: table ? text(all("tbody tr", table)[0].lastElementChild) : null,
    code: table ? all("tbody code", table).map(text) : [],
    aligned: table ? all("thead th", table).map((cell) => getComputedStyle(cell).textAlign) : [],
    paragraphs: all(".md-view p", doc()).map(text),
    svg: Boolean(diagram),
    labels: diagram ? all("text", diagram).map((node) => node.textContent.trim()).filter(Boolean) : [],
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestDecisionMarkdownTables(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        arguments = {"question": "Waive the review?", "options": [{"label": "Waive", "description": "waive"}, {"label": "Review", "description": "review"}],
                     "agent": "Skills session", "recommended": "Waive", "documents": [{"path": "l2-waiver-evidence.md", "text": DOCUMENT}]}
        result = self.tool("decision_request", arguments)
        self.assertFalse(result["isError"], result)
        self.decision = result["structuredContent"]["id"]

    def test_chromium_draws_a_real_table_and_a_mermaid_svg_on_the_decision_card(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@REF@", f"decision:{self.decision}")
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?tables{width}#tasks/match", "probe": probe,
                  "shot": self.shot(f"chromium-{width}-decision-tables")} for width, height in ((1366, 768), (390, 844))]
        data = self.drive(steps, None)
        (base.OUT / "chromium-decision-tables.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        for result in data["results"]:
            with self.subTest(result=result):
                self.assertNotIn("error", result, result)
                self.assertEqual((result["rows"], result["cells"]), (4, [4, 4, 4, 4]), result)
                self.assertEqual(result["head"], ["Chunk", "Files", "Verdict", "Notes"], result)
                self.assertEqual((result["pipe"], result["code"]), ("a|b clones", ["a|b"]), result)
                self.assertEqual(result["aligned"][:3], ["left", "right", "center"], result)
                self.assertEqual(result["paragraphs"], ["Per chunk verdicts:"], result)
                self.assertTrue(result["svg"], result)
                self.assertTrue(all(any(word in label for label in result["labels"]) for word in ("Chunk", "clean?", "Waive")), result)


if __name__ == "__main__":
    unittest.main()
