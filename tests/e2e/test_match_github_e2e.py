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
from github_support import FIXTURES
from hub_case import HubCase
from kvb_orchestrator import github

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-match-github-shots")))
CARDS = ["gh:infinito-nexus/core#301", "gh:infinito-nexus/core#303", "gh:kevinveenbirkenbach/skills#63", "gh:infinito-nexus/core#400"]
SKIPPED = {"infinito-nexus/core#302": "Bot PRs", "kevinveenbirkenbach/skills#61": "Drafts", "kevinveenbirkenbach/skills#62": "My PRs without news"}
DECK = """(async () => {@HELPERS@
  const deck = () => [...all("#main .match-deck .match-card.front"), ...all('#main .match-deck-dot:not([data-turn="0"])').sort((a, b) => a.dataset.turn - b.dataset.turn)].map((node) => node.dataset.card);
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
  if (!(await until(() => deck().some((id) => id.startsWith("gh:")), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const cards = deck();
  const front = document.querySelector("#main .match-card.front");
  const pills = all(".pill", front).map(text);
  const actions = all("#main .match-actions .match-act").map((button) => button.getAttribute("aria-label"));
  document.activeElement.blur();
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
  await until(() => document.querySelector('#main .match-card.front[data-focus="true"]'), 4000);
  const dots = all("#main .match-dot").length;
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true, cancelable: true}));
  await until(() => !document.querySelector('#main .match-card.front[data-focus="true"]'), 4000);
  Funnel.open(Funnel.VIEW_CAT);
  const panel = all('#dock-filter details#task-filter [data-funnel-widget="tasks/match"] .funnel-group').map((group) => [group.getAttribute("aria-label"), all("[data-funnel-item]", group).map((item) => item.dataset.funnelItem)]);
  document.querySelector('#dock-filter details#task-filter [data-funnel-widget="tasks/match"][data-funnel-item="prs"]').click();
  await until(() => !deck().some((id) => /^gh:.*#(301|303|63)$/.test(id)), 4000);
  const noPrs = deck();
  return {front: front.dataset.card, cards, pills, actions, dots, panel, noPrs, wide: wide()};
})()"""
RELOADED = """(async () => {@HELPERS@
  const item = () => (Funnel.open(Funnel.VIEW_CAT) ? document.querySelector('#dock-filter details#task-filter [data-funnel-widget="tasks/match"][data-funnel-item="prs"]') : null);
  if (!(await until(item, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const pressed = item().getAttribute("aria-pressed");
  const deck = [...all("#main .match-deck .match-card.front"), ...all('#main .match-deck-dot:not([data-turn="0"])').sort((a, b) => a.dataset.turn - b.dataset.turn)].map((node) => node.dataset.card);
  item().click();
  return {pressed, deck};
})()"""
TASKS = """(async () => {@HELPERS@
  if (!(await until(() => all("#main .gh-row").length === 8, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  return {skipped: Object.fromEntries(all("#main .gh-skipped").map((pill) => [pill.closest(".gh-row").dataset.github, pill.dataset.skipped])), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
RULE = """(async () => {@HELPERS@
  if (!(await until(() => document.querySelector("#main .gh-skip-new"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const rules = all("#main .gh-skip").map((row) => row.dataset.skip);
  document.querySelector('#main .gh-skip-new').click();
  await until(() => document.querySelector(".gh-skip-form"), 4000);
  const form = document.querySelector(".gh-skip-form");
  const set = (label, value) => {
    const field = form.querySelector(`[aria-label="${label}"]`);
    field.value = value;
    field.dispatchEvent(new Event("input", {bubbles: true}));
  };
  set("Name", "Deps bumps");
  set("Title regex", "(a+)+");
  const refused = text(form.querySelector(".gh-skip-problem"));
  set("Title regex", "^chore\\\\(deps\\\\)");
  form.requestSubmit();
  await until(() => all("#main .gh-skip").some((row) => row.dataset.skip === "Deps bumps"), 8000);
  return {rules, refused, saved: all("#main .gh-skip").map((row) => row.dataset.skip)};
})()"""
AFTER_RULE = """(async () => {@HELPERS@
  await until(() => all("#main .match-deck-dot, #main .match-card.front").length > 0, 8000);
  const deck = [...all("#main .match-deck .match-card.front"), ...all('#main .match-deck-dot:not([data-turn="0"])').sort((a, b) => a.dataset.turn - b.dataset.turn)].map((node) => node.dataset.card);
  return {deck};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchGithub(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def write(self, checks: str) -> None:
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        data = json.loads((FIXTURES / "match.json").read_text(encoding="utf-8"))
        next(item for item in data["prs"] if item["number"] == 302)["checks"] = checks
        (folder / github.GITHUB_FILE).write_text(json.dumps(data), encoding="utf-8")

    def setUp(self):
        super().setUp()
        self.write("FAILURE")

    def steps(self) -> list[dict]:
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        steps = []
        for width, height in base.WIDTHS:
            steps.append({"width": width, "height": height, "url": f"{local}?{width}#tasks/match", "wait": 1500, "probe": probe(DECK), "shot": str(OUT / f"chromium-{width}-deck.png")})
            steps.append({"width": width, "height": height, "url": f"{local}?{width}-again#tasks/match", "wait": 1500, "probe": probe(RELOADED), "shot": str(OUT / f"chromium-{width}-reloaded.png")})
            steps.append({"width": width, "height": height, "url": f"{local}?{width}#tasks/list", "wait": 1200, "probe": probe(TASKS), "shot": str(OUT / f"chromium-{width}-tasks.png")})
        steps.append({"width": 1366, "height": 900, "url": f"{local}?rule#rules/rules/skips","wait": 1500, "probe": probe(RULE), "shot": str(OUT / "chromium-rule.png")})
        steps.append({"width": 1366, "height": 900, "url": f"{local}?after#tasks/match", "wait": 1500, "probe": probe(AFTER_RULE), "shot": str(OUT / "chromium-after-rule.png")})
        return steps

    def test_chromium_shows_github_cards_skips_their_noise_and_filters_their_source_at_three_widths(self):
        data = self.drive(self.steps(), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-match-github.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            deck, reloaded, tasks = next(results), next(results), next(results)
            with self.subTest(width=width):
                self.assertNotIn("error", deck, deck)
                self.assertEqual(sorted(deck["cards"]), sorted(CARDS), deck)
                self.assertEqual(deck["front"], "gh:infinito-nexus/core#301", deck)
                self.assertIn("checks green", deck["pills"])
                self.assertIn("review requested", deck["pills"])
                self.assertEqual(deck["actions"], ["Request changes", "Later", "Approve"], deck)
                self.assertEqual(deck["dots"], 3, deck)
                self.assertEqual([title for title, _ in deck["panel"]][:4], ["Source", "Kind", "State", "Cards"], deck)
                self.assertEqual(deck["noPrs"], ["gh:infinito-nexus/core#400"], deck)
                self.assertFalse(deck["wide"], deck)
                self.assertEqual((reloaded["pressed"], reloaded["deck"]), ("false", ["gh:infinito-nexus/core#400"]), reloaded)
                self.assertEqual(tasks["skipped"], SKIPPED, tasks)
                self.assertFalse(tasks["wide"], tasks)
        rule, after = next(results), next(results)
        self.assertEqual(rule["rules"], ["Bot PRs", "Drafts", "My PRs without news"], rule)
        self.assertIn("(a+)+", rule["refused"])
        self.assertIn("Deps bumps", rule["saved"])
        self.assertNotIn("gh:infinito-nexus/core#303", after["deck"])

    def test_chromium_brings_a_bot_pr_back_once_its_checks_turn_green(self):
        local = f"http://localhost:{self.port}/"
        step = {"width": 1366, "height": 900, "url": f"{local}?green#tasks/match", "wait": 1500, "probe": probe(AFTER_RULE), "shot": str(OUT / "chromium-green.png")}
        OUT.mkdir(parents=True, exist_ok=True)
        red = self.drive([step], self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        self.write("SUCCESS")
        green = self.drive([{**step, "url": f"{local}?green-2#tasks/match"}], self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        self.assertNotIn("gh:infinito-nexus/core#302", red["results"][0]["deck"])
        self.assertIn("gh:infinito-nexus/core#302", green["results"][0]["deck"])


if __name__ == "__main__":
    unittest.main()
