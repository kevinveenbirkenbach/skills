from __future__ import annotations

import json
import os
import shutil
import unittest

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import ASK, CARD_READY, AssistantRunner, shots_dir

OUT = shots_dir("hub-237-shots")
COMMAND = "gh api -X GET search/code -f q=foo+repo:x/y"
OTHERS = ("gh api -X GET repos/x/y/pulls", "gh api -X POST repos/x/y/issues -f title=t", "gh api --method PATCH repos/x/y -f name=z")
RESULT = '{"picks": "readonly:gh-api-get", "reason": "Allows every read-only GitHub API call."}'
PROBE = """(async () => {@HELPERS@
  const commandOf = () => (card() ? text(card().querySelector(".match-command")) : null);
  for (let tries = 0; tries < 8 && !(commandOf() || "").includes("@COMMAND@"); tries += 1) {
    const id = card().dataset.card;
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "q", bubbles: true, cancelable: true}));
    await until(() => card() && card().dataset.card !== id && card().querySelector("[data-allow-similar]"), 3000);
  }
  if (!(commandOf() || "").includes("@COMMAND@")) {
    return {error: `front card: ${commandOf()}`};
  }
  const command = text(card().querySelector(".match-command"));
  card().querySelector("[data-allow-similar]").click();
  if (!(await until(() => document.querySelector("#sheet .allow-tab") && document.querySelector("#sheet .allow-sentence-line"), 8000))) {
    return {error: "no dialog"};
  }
  await sleep(400);
  const sheet = document.querySelector("#sheet .sheet-box");
  const outer = sheet.getBoundingClientRect();
  const visible = (node) => {
    const box = node.getBoundingClientRect();
    return box.top >= Math.max(outer.top, 0) - 1 && box.bottom <= Math.min(outer.bottom, innerHeight) + 1 && box.left >= outer.left - 1 && box.right <= outer.right + 1;
  };
  const folded = (node) => node.closest(".allow-adjust, .allow-experts");
  const found = {
    tabs: all("#sheet .allow-tab").map((node) => text(node)),
    examples: all("#sheet .allow-sentence-line, #sheet .allow-allowed li, #sheet .allow-refused li").map(visible),
    scrolled: sheet.scrollTop,
    once: all("#sheet .allow-form [data-full], #sheet .allow-form .allow-tokens").filter((node) => !folded(node) && (node.dataset.full === command || node.matches(".allow-tokens"))).length,
    columns: getComputedStyle(document.querySelector("#sheet .allow-form")).gridTemplateColumns.split(" ").length,
  };
  document.querySelector("#sheet .allow-spark").click();
  const use = () => document.querySelector("#sheet .allow-suggestion .allow-use");
  if (!(await until(use, 20000))) {
    return {...found, error: text(document.querySelector("#sheet .allow-suggestion")).slice(0, 300)};
  }
  found.suggestion = {text: text(document.querySelector("#sheet .allow-suggestion")), title: document.querySelector("#sheet .allow-suggestion").title};
  use().click();
  await until(() => document.querySelector('#sheet .allow-tab[aria-selected="true"]') && text(document.querySelector('#sheet .allow-tab[aria-selected="true"]')) === "👁 Read-only", 3000);
  await sleep(800);
  found.used = {selected: text(document.querySelector('#sheet .allow-tab[aria-selected="true"]')), regex: text(document.querySelector("#sheet [data-regex]")), matched: document.querySelector("#sheet [data-live-count]").dataset.matched,
    field: document.querySelector("#sheet .allow-describe-text").value, sign: Boolean(document.querySelector("#sheet [data-sign]")), open: !document.getElementById("sheet").hidden};
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAllowDescribeFirst(AssistantRunner, HubCase):
    result = RESULT
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_chromium_puts_read_only_first_shows_the_examples_and_use_this_fills_the_rule_without_signing(self):
        self.claim("s1", "Skills")
        for command in (*OTHERS, COMMAND):
            self.create_ask({**ASK, "command": command, "timeout": 3600})
        self.start_assistant()
        probe = PROBE.replace("@HELPERS@", base.HELPERS + CARD_READY).replace("@COMMAND@", COMMAND)
        widths = ((1366, 900), (390, 844))
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?describe{width}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-allow-describe.png")} for width, height in widths]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-allow-describe.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(widths, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["tabs"][0], "👁 Read-only", found)
                self.assertTrue(found["examples"] and all(found["examples"]), found)
                self.assertEqual((found["scrolled"], found["once"], found["columns"]), (0, 1, 1), found)
                self.assertIn("Allows every read-only GitHub API call.", found["suggestion"]["text"])
                self.assertEqual(found["suggestion"]["title"], "310 tokens")
                self.assertNotIn("literal", found["suggestion"]["text"])
                self.assertEqual((found["used"]["selected"], found["used"]["field"], found["used"]["sign"], found["used"]["open"]), ("👁 Read-only", "Allows every read-only GitHub API call.", True, True), found)
                self.assertTrue(found["used"]["regex"].startswith("^gh api (?:-X GET"), found)
                self.assertEqual(found["used"]["matched"], "2", found)
                self.assertFalse(found["wide"], found)
        self.assertEqual(self.httpd.hub.rules.listed(), [])


if __name__ == "__main__":
    unittest.main()
