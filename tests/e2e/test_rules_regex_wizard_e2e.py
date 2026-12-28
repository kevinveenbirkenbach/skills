from __future__ import annotations

import json
import os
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
from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-136-shots")))
GRAPHQL = "gh api graphql -f query='query { viewer { login } }' --jq '.data.viewer.login'"
VARIANT = "gh api graphql -f query='query { rateLimit { remaining } }' --jq '.data.rateLimit.remaining'"
LATER = "gh api graphql -f query='query { viewer { name } }' --jq '.data.viewer.name'"
REGEX = "^gh api graphql -f query='[^']*' --jq '[^']*'$"
HOME_FILE = "/home/op/.claude/settings.json"
PROJECT_FILE = "/home/op/Repositories/demo/.claude/settings.json"
WIZARD = """(async () => {@HELPERS@
  await screenShown(8000);
  const card = () => document.querySelector('#main .match-stack .match-card.front[data-kind="ask"]');
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const shownMenu = () => document.querySelector(".ctx-menu:not([hidden])");
  const box = card().querySelector(".match-title").getBoundingClientRect();
  const found = {command: text(card().querySelector(".match-command")), tooltip: card().querySelector("[data-allow-similar]") ? card().querySelector("[data-allow-similar]").title : null};
  found.prevented = !card().querySelector(".match-title").dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, button: 2, clientX: box.left + 8, clientY: box.top + 4}));
  await until(shownMenu, 3000);
  const item = all(".ctx-item", shownMenu() || document.createElement("div")).find((node) => text(node.querySelector(".ctx-label")) === "Allow like this…");
  found.item = Boolean(item);
  if (!item) {
    return found;
  }
  item.click();
  const form = await until(() => document.querySelector("#sheet .allow-form"), 6000);
  if (!form) {
    return {...found, error: "no wizard"};
  }
  const regex = () => text(document.querySelector("#sheet [data-regex]"));
  const live = () => document.querySelector("#sheet [data-live-count]");
  const chips = () => all("#sheet .allow-chip");
  const experts = () => document.querySelector("#sheet .allow-experts");
  found.prefill = {sheet: text(document.querySelector("#sheet .sheet-head h2")), tool: form.querySelector('input[aria-label="Tool"]').value, scope: form.querySelector('input[aria-label="Scope"]').value,
    words: chips().map((chip) => chip.getAttribute("aria-label").replace(/^Word /, "")).join(" "), regex: regex(), matched: live().dataset.matched};
  found.tabs = all("#sheet .allow-tab").map((node) => [text(node), node.getAttribute("role"), node.getAttribute("aria-selected")]);
  found.adjustClosed = !document.querySelector("#sheet .allow-adjust").open;
  document.querySelector("#sheet .allow-adjust").open = true;
  await rest();
  found.wordSelects = all("#sheet .allow-words select").length;
  found.experts = {open: experts().open, holds: ["[data-regex]", 'input[aria-label="Tool"]', 'input[aria-label="Scope"]'].every((selector) => experts().querySelector(selector))};
  found.expiry = all("#sheet .allow-expiry").filter((node) => node.getAttribute("aria-pressed") === "true").map(text);
  found.bars = all("#sheet .allow-word .allow-dir").filter((node) => !node.hidden).length;
  const pick = (index, value) => {
    chips()[index].click();
    const option = chips()[index].parentElement.querySelector(`.allow-chip-menu [data-class="${value}"]`);
    found.menus = found.menus || [];
    found.menus.push(all(".allow-class", chips()[index].parentElement).map((node) => node.dataset.class));
    option.click();
  };
  pick(4, "word");
  await until(() => regex().includes("query='[^']*' --jq") && !regex().endsWith("'[^']*'$"), 3000);
  const started = performance.now();
  pick(6, "word");
  found.updated = Boolean(await until(() => regex() === "@REGEX@" && live().dataset.matched === "2", 3000));
  found.ms = performance.now() - started;
  await rest();
  found.live = text(live());
  found.fresh = all("#sheet [data-new] code").map(text).sort();
  await rest();
  found.sentence = {line: text(document.querySelector("#sheet .allow-sentence-line")), allowed: all("#sheet .allow-allowed li").length, refused: all("#sheet .allow-refused li").length};
  const sheetBox = document.querySelector("#sheet .sheet-box");
  const outer = sheetBox.getBoundingClientRect();
  found.spills = all("#sheet .allow-form *").filter((node) => {
    const box = node.getBoundingClientRect();
    return box.width > 0 && (box.left < outer.left - 1 || box.right > outer.right + 1);
  }).map((node) => node.className || node.tagName).slice(0, 5);
  if (@SUBMIT@) {
    await need("the hub's verdict that lets the rule be signed", () => !form.querySelector("[data-sign]").disabled);
    form.requestSubmit();
    found.closed = Boolean(await until(() => document.getElementById("sheet").hidden, 15000));
  }
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""
GROUPS = """(async () => {@HELPERS@
  await screenShown(8000);
  await controlsTab("rules");
  await rest();
  const fold = (id) => document.querySelector(`#main details[data-fold="${id}"]`);
  if (!(await until(() => fold("claude") && fold("claude").querySelector(".claude-rule"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const claude = await pagedAll(() => all("#main .claude-rule").map((node) => [text(node.querySelector(".pill")), text(node.querySelector(".claude-rule-entry")), text(node.querySelector(".claude-rule-file"))]));
  const row = (await untilPaged(() => all("#main li.hub-rule").find((node) => text(node.querySelector(".hub-rule-pattern")) === "@REGEX@"), 4000)) || null;
  return {
    groups: ["claude", "operator"].map((id) => (fold(id) ? [text(fold(id).querySelector("summary strong")), fold(id).open] : null)),
    claude,
    rule: row ? {regex: Boolean(all(".pill", row).find((node) => text(node) === "regex")), clash: text(row.querySelector("[data-clash]")), hint: row.querySelector("[data-clash]") ? row.querySelector("[data-clash]").title : null} : null,
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRulesRegexWizard(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.snapshot()
        (self.state / "firewall" / "view.json").write_text(json.dumps({"written": time.time(), "files": [
            {"path": HOME_FILE, "exists": True, "sha256": "ab" * 32, "error": "", "settings": {"permissions": {"allow": ["Bash(make test:*)"], "ask": ["Bash(gh api:*)"], "deny": ["Read(~/.ssh/**)"]}}},
            {"path": PROJECT_FILE, "exists": True, "sha256": "cd" * 32, "error": "", "settings": {"permissions": {"deny": ["Bash(rm -rf:*)"]}}},
        ]}), encoding="utf-8")
        for command in (VARIANT, GRAPHQL):
            self.create_ask({**ASK, "command": command, "timeout": 3600})
        self.page_url = f"http://localhost:{self.port}/"

    def steps(self) -> list[dict]:
        probe = WIZARD.replace("@HELPERS@", base.HELPERS).replace("@REGEX@", REGEX)
        looks = [{"width": width, "height": height, "url": f"{self.page_url}?look{width}#tasks/match", "probe": probe.replace("@SUBMIT@", "false"), "shot": str(OUT / f"chromium-{width}-wizard-look.png")} for width, height in ((1366, 900), (390, 844))]
        wizard = {"width": 1920, "height": 1080, "url": f"{self.page_url}?wizard#tasks/match", "probe": probe.replace("@SUBMIT@", "true"), "shot": str(OUT / "chromium-1920-wizard.png")}
        groups = [{"width": width, "height": height, "url": f"{self.page_url}?{width}#rules", "probe": GROUPS.replace("@HELPERS@", base.HELPERS).replace("@REGEX@", REGEX), "shot": str(OUT / f"chromium-{width}-rules-groups.png")} for width, height in base.WIDTHS]
        return [*looks, wizard, *groups]

    def test_chromium_builds_a_regex_rule_from_an_ask_card_and_lists_the_claude_and_operator_rules_at_three_widths(self):
        data = self.drive(self.steps(), self.authenticator())
        (OUT / "chromium-rules-regex-wizard.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        *looks, wizard = data["results"][:3]
        groups = data["results"][3:]
        for found in looks:
            with self.subTest(look=found.get("prefill", {}).get("sheet")):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["spills"], found["wide"]), ([], False), found)
        self.assertNotIn("error", wizard, wizard)
        self.assertTrue(wizard["prevented"] and wizard["item"], wizard)
        self.assertEqual(wizard["tooltip"], "Allow like this")
        self.assertIn(wizard["command"], (GRAPHQL, VARIANT))
        self.assertEqual({key: wizard["prefill"][key] for key in ("sheet", "tool", "scope", "words")}, {"sheet": "Allow like this…", "tool": "Bash", "scope": "repo:/repo", "words": wizard["command"]}, wizard)
        self.assertTrue(wizard["prefill"]["regex"].startswith("^gh api graphql -f query='query"), wizard)
        tabs = wizard["tabs"]
        self.assertTrue(1 <= len(tabs) <= 3, tabs)
        self.assertEqual([label for label, role, selected in tabs if selected == "true"], ["Recommended"], tabs)
        self.assertTrue(all(role == "tab" for _, role, _ in tabs), tabs)
        self.assertTrue(wizard["adjustClosed"], wizard)
        self.assertEqual((wizard["wordSelects"], wizard["experts"], wizard["expiry"], wizard["bars"]), (0, {"open": False, "holds": True}, [], 0), wizard)
        self.assertTrue(all({"literal", "word"} <= set(menu) for menu in wizard["menus"]), wizard)
        self.assertTrue(wizard["sentence"]["line"].startswith("Allows "), wizard)
        self.assertIn("‹word›", wizard["sentence"]["line"])
        self.assertEqual((wizard["sentence"]["allowed"], wizard["sentence"]["refused"], wizard["spills"]), (1, 0, []), wizard)
        self.assertTrue(wizard["updated"], wizard)
        self.assertLess(wizard["ms"], 1000, wizard)
        self.assertEqual(wizard["live"], "Would allow 2 of the last 2 asks; 2 of them no rule allows yet.")
        self.assertEqual(wizard["fresh"], sorted([GRAPHQL, VARIANT]))
        self.assertTrue(wizard["closed"], wizard)
        self.assertFalse(wizard["wide"], wizard)
        stored = [rule for rule in self.httpd.hub.rules.listed() if rule["pattern"] == REGEX]
        self.assertEqual([(rule["syntax"], rule["tool"], rule["scope"], rule["enabled"]) for rule in stored], [("regex", "Bash", "repo:/repo", True)])
        with mock.patch.object(batches, "UNDO", 0.05):
            matched = self.create_ask({**ASK, "command": LATER})
            chained = self.create_ask({**ASK, "command": f"{LATER} && rm -rf x"})
            self.settle(lambda: self.ask_status(matched, "0") == "allowed")
        self.assertEqual(self.ask_status(chained, "0"), "pending")
        for (width, _), found in zip(base.WIDTHS, groups, strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["groups"], [["Claude", True], ["Operator", True]], found)
                self.assertEqual(found["claude"], [["allow", "Bash(make test:*)", HOME_FILE], ["ask", "Bash(gh api:*)", HOME_FILE], ["deny", "Read(~/.ssh/**)", HOME_FILE], ["deny", "Bash(rm -rf:*)", PROJECT_FILE]], found)
                self.assertEqual(found["rule"]["regex"], True, found)
                self.assertEqual(found["rule"]["clash"], f"clashes with Claude ask: Bash(gh api:*) ({HOME_FILE})", found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
