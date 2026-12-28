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

REQUIREMENT = HERE.parent.parent / "docs" / "requirements" / "140-reject-comment-or-message.md"
STYLES = "@keyframes score-spin { 0%, 100% { opacity: 1; } } & { position: fixed; inset: 0; } .node rect { fill: rgb(1, 2, 3); }"
FOREIGN = "\n## Styled\n\n```mermaid\n%%{init: " + json.dumps({"themeCSS": STYLES, "fontFamily": "x; } & { position: fixed"}) + "}%%\nflowchart TD\n    A --> B\n```\n"
INVALID = "\n## Broken\n\n```mermaid\nflowchart TD\n    A -->\n```\n"
PROBE = """(async () => {@HELPERS@
  const peek = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"], #main .match-deck-dot[data-card="@REF@"]'), 10000);
  if (peek && peek.classList.contains("match-deck-dot")) {
    peek.click();
  }
  const doc = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"] .decision-doc'), 10000);
  if (!doc) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const settled = () => all(".md-mermaid", doc).length === 3 && all('.md-mermaid[data-state="source"]', doc).length === 0;
  await until(settled, 20000);
  const [good, foreign, bad] = all(".md-mermaid", doc);
  const drawn = foreign.querySelector("svg");
  const rules = drawn ? [...drawn.querySelectorAll("style")].flatMap((style) => [...style.sheet.cssRules]) : [];
  const styled = {state: foreign.dataset.state, position: drawn && getComputedStyle(drawn).position, size: drawn && getComputedStyle(drawn).fontSize, rules: rules.length > 0,
    outside: rules.filter((rule) => !(rule.selectorText || "").startsWith(`#${drawn.id}`)).length, fill: drawn && getComputedStyle(drawn.querySelector(".node rect")).fill};
  const svg = good.querySelector("svg");
  const fill = () => { const node = good.querySelector("svg .node rect, svg .node polygon, svg .node path"); return node ? getComputedStyle(node).fill : null; };
  const root = document.documentElement;
  const before = {mode: root.dataset.mode || "light", fill: fill()};
  root.dataset.mode = before.mode === "dark" ? "light" : "dark";
  await needWithin(10000, "the diagram in the colours of the other mode", () => good.dataset.mode === root.dataset.mode && fill() && fill() !== before.fill);
  const after = {mode: good.dataset.mode, fill: fill()};
  root.dataset.mode = before.mode;
  return {
    good: {state: good.dataset.state, svg: Boolean(svg), source: all("pre", good).length, html: all("foreignObject", good).length, styled: all("svg style", good).length > 0},
    bad: {state: bad.dataset.state, svg: Boolean(bad.querySelector("svg")), source: text(bad.querySelector("pre code")), title: bad.dataset.tip || ""},
    styled, before, after,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMermaidDiagrams(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        document = REQUIREMENT.read_text(encoding="utf-8") + FOREIGN + INVALID
        arguments = {"question": "Write 140?", "options": [{"label": "Write it", "description": "write"}, {"label": "Discard", "description": "drop"}],
                     "agent": "Skills session", "recommended": "Write it", "documents": [{"path": "docs/requirements/140-reject-comment-or-message.md", "text": document}]}
        result = self.tool("decision_request", arguments)
        self.assertFalse(result["isError"], result)
        self.decision = result["structuredContent"]["id"]

    def test_chromium_draws_the_approach_keeps_an_invalid_source_and_follows_the_theme(self):
        probe = PROBE.replace("@HELPERS@", base.HELPERS).replace("@REF@", f"decision:{self.decision}")
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?mermaid{width}#tasks/match", "probe": probe,
                  "shot": self.shot(f"chromium-{width}-mermaid-diagrams")} for width, height in ((1366, 768), (390, 844))]
        data = self.drive(steps, None)
        (base.OUT / "chromium-mermaid-diagrams.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for result in data["results"]:
            with self.subTest(result=result):
                self.assertNotIn("error", result, result)
                self.assertEqual(result["good"], {"state": "drawn", "svg": True, "source": 0, "html": 0, "styled": True}, result)
                self.assertEqual({**result["styled"], "fill": ""}, {"state": "drawn", "position": "static", "size": "16px", "rules": True, "outside": 0, "fill": ""}, result)
                self.assertNotEqual(result["styled"]["fill"], "rgb(1, 2, 3)", result)
                self.assertEqual((result["bad"]["state"], result["bad"]["svg"]), ("failed", False), result)
                self.assertIn("A -->", result["bad"]["source"], result)
                self.assertIn("error", result["bad"]["title"].lower(), result)
                self.assertNotEqual(result["before"]["mode"], result["after"]["mode"], result)
                self.assertNotEqual(result["before"]["fill"], result["after"]["fill"], result)


if __name__ == "__main__":
    unittest.main()
