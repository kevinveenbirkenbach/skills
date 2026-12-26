from __future__ import annotations

import importlib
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
from hub_support import ASK, signing
from kvb_orchestrator import batches

rule_scopes = importlib.import_module("rule_scopes")

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-261-shots")))
NODE = r"""gh api graphql -f query='query{node(id:"X"){... on T{path}}}' --jq '.a | "\(.b)"'"""
OTHER_NODE = NODE.replace('"X"', '"Y"')
REDIRECT = "echo x > f"
REGEX = "^gh api graphql -f query='[^']*' --jq '[^']*'$"
DEAD = "zz-dead *"
WIZARD = """(async () => {@HELPERS@
  await screenShown(8000);
  const needle = @NEEDLE@;
  const card = () => document.querySelector('#main .match-stack .match-card.front[data-kind="ask"]');
  if (!(await until(() => card() && card().querySelector("[data-allow-similar]"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const commandOf = () => (card() ? text(card().querySelector(".match-command")) : "");
  for (let tries = 0; tries < 8 && !commandOf().includes(needle); tries += 1) {
    const id = card().dataset.card;
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "q", bubbles: true, cancelable: true}));
    await until(() => card() && card().dataset.card !== id && card().querySelector("[data-allow-similar]"), 3000);
  }
  if (!commandOf().includes(needle)) {
    return {error: `front card: ${commandOf()}`};
  }
  card().querySelector("[data-allow-similar]").click();
  const form = await until(() => document.querySelector("#sheet .allow-sentence-line") && document.querySelector("#sheet .allow-form"), 8000);
  if (!form) {
    return {error: "no dialog"};
  }
  const sign = () => document.querySelector("#sheet [data-sign]");
  const reason = () => text(document.querySelector("#sheet [data-sign-reason]"));
  const field = () => document.querySelector('#sheet input[aria-label="Scope"]');
  const sentence = () => text(document.querySelector("#sheet .allow-sentence-line"));
  const chip = (kind) => document.querySelector(`#sheet .allow-scope[data-scope="${kind}"]`);
  const pressed = () => all("#sheet .allow-scope").filter((node) => node.getAttribute("aria-pressed") === "true").map((node) => node.dataset.scope);
  const regex = () => text(document.querySelector("#sheet [data-regex]"));
  const look = () => ({pressed: pressed(), field: field().value, sentence: sentence()});
  const pick = async (kind) => {
    const before = sentence();
    chip(kind).click();
    await until(() => sentence() !== before, 3000);
    return look();
  };
  await sleep(600);
  const found = {
    chips: all("#sheet .allow-scope").map((node) => [node.dataset.scope, node.dataset.tip]),
    start: look(),
    time: {on: document.querySelector('#sheet input[aria-label="Time-bound"]').checked, dated: !document.querySelector("#sheet .allow-expiry-row").hidden},
  };
  if (@REFUSED@) {
    found.refused = {reason: await until(() => reason(), 6000), sign: sign().disabled};
  } else {
    found.worktree = await pick("worktree");
    found.global = await pick("global");
    found.repo = await pick("repo");
    document.querySelector("#sheet .allow-adjust").open = true;
    const words = () => all("#sheet .allow-chip");
    for (const index of [4, 6]) {
      words()[index].click();
      words()[index].parentElement.querySelector('.allow-chip-menu [data-class="word"]').click();
      await sleep(300);
    }
    found.regex = await until(() => regex() === @REGEX@ && !sign().disabled && regex(), 6000);
    found.allowed = {sign: sign().disabled, reason: reason()};
    if (@SUBMIT@) {
      form.requestSubmit();
      found.closed = Boolean(await until(() => document.getElementById("sheet").hidden, 15000));
    }
  }
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""
RULES = """(async () => {@HELPERS@
  await screenShown(8000);
  await controlsTab("rules");
  const rows = () => all("#main li.hub-rule").filter((node) => text(node.querySelector(".hub-rule-pattern")) === @DEAD@);
  if (!(await until(() => rows().length, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  const view = (row) => ({scope: text(row.querySelector(".hub-rule-scope")), expiry: text(row.querySelector("[data-expiry]")), dead: text(row.querySelector("[data-dead]")), resign: Boolean(row.querySelector("[data-resign]"))});
  const found = {before: rows().map(view)};
  if (@RESIGN@) {
    const old = rows()[0].dataset.rule;
    rows()[0].querySelector("[data-resign]").click();
    await until(() => rows().length === 1 && rows()[0].dataset.rule !== old, 15000);
    found.after = rows().map(view);
  }
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""


def wizard(needle: str, refused: bool, submit: bool) -> str:
    flags = {"@NEEDLE@": json.dumps(needle), "@REGEX@": json.dumps(REGEX), "@REFUSED@": json.dumps(refused), "@SUBMIT@": json.dumps(submit), "@HELPERS@": base.HELPERS}
    probe = WIZARD
    for flag, value in flags.items():
        probe = probe.replace(flag, value)
    return probe


def rules(resign: bool) -> str:
    return RULES.replace("@DEAD@", json.dumps(DEAD)).replace("@RESIGN@", json.dumps(resign)).replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestSignedRulesScope(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.skills, self.other = root / "skills", root / "other"
        self.one, self.two = self.skills / ".state" / "one", self.skills / ".worktrees" / "two"
        for path in (self.skills, self.one, self.two):
            (path / ".git").mkdir(parents=True)
        self.other.mkdir()
        self.repo = rule_scopes.repo_root(str(self.one))
        self.claim("s1", "Skills")
        self.snapshot()
        for command in (REDIRECT, NODE):
            self.create_ask({**ASK, "command": command, "cwd": str(self.one), "repo": self.repo, "timeout": 3600})
        self.page_url = f"http://localhost:{self.port}/"

    def steps(self) -> list[dict]:
        def step(width: int, height: int, name: str, view: str, probe: str) -> dict:
            return {"width": width, "height": height, "url": f"{self.page_url}?{name}{width}#{view}", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-{name}.png")}

        return [
            step(390, 844, "refused", "tasks/match", wizard(REDIRECT, True, False)),
            step(1366, 900, "refused", "tasks/match", wizard(REDIRECT, True, False)),
            step(390, 844, "chips", "tasks/match", wizard('node(id:"X")', False, False)),
            step(1366, 900, "signed", "tasks/match", wizard('node(id:"X")', False, True)),
            step(390, 844, "dead", "rules", rules(False)),
            step(1366, 900, "resigned", "rules", rules(True)),
        ]

    def stored(self, pattern: str) -> list[tuple[str, int]]:
        return [(rule["scope"], rule["proof"]["payload"]["expires"]) for rule in self.httpd.hub.rules.listed() if rule["pattern"] == pattern]

    def test_chromium_signs_a_never_expiring_repo_rule_that_spans_the_worktrees_and_re_signs_a_dead_rule(self):
        authenticator = self.authenticator()
        self.signed_rule(self.pin(), {"kind": "ask", "tool": "Bash", "pattern": DEAD, "scope": str(self.skills), "expires": time.time() + 3600})
        data = self.drive(self.steps(), authenticator)
        (OUT / "chromium-signed-rules-scope.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        narrow_refused, refused, narrow, signed, dead, resigned = data["results"]
        offered = {entry["kind"]: entry["scope"] for entry in rule_scopes.roots(str(self.one), self.repo)}
        for name, found in (("narrow refused", narrow_refused), ("refused", refused), ("narrow", narrow), ("signed", signed)):
            with self.subTest(step=name):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["chips"], [list(entry) for entry in offered.items()], found)
                self.assertEqual((found["start"]["pressed"], found["start"]["field"]), ([rule_scopes.DEFAULT], f"repo:{self.skills}"), found)
                self.assertIn(rule_scopes.described(f"repo:{self.skills}"), found["start"]["sentence"])
                self.assertIn(str(self.skills), found["start"]["sentence"])
                self.assertEqual(found["time"], {"on": False, "dated": False}, found)
                self.assertFalse(found["wide"], found)
        for found in (narrow_refused, refused):
            self.assertIn("Sign stays off: the rule does not allow its own ask: `>` at position 8 is a redirection", found["refused"]["reason"], found)
            self.assertTrue(found["refused"]["sign"], found)
        for found in (narrow, signed):
            for kind in ("worktree", "global", "repo"):
                with self.subTest(kind=kind):
                    self.assertEqual((found[kind]["field"], found[kind]["pressed"]), (offered[kind], [kind]), found)
                    self.assertIn(rule_scopes.described(offered[kind]), found[kind]["sentence"])
            self.assertIn(str(self.one), found["worktree"]["sentence"])
            self.assertEqual((found["regex"], found["allowed"]), (REGEX, {"sign": False, "reason": ""}), found)
        self.assertTrue(signed["closed"], signed)
        self.assertEqual(self.stored(REGEX), [(f"repo:{self.skills}", signing.NEVER)])
        self.assertNotIn("error", dead, dead)
        self.assertEqual([(row["scope"], row["dead"], row["resign"]) for row in dead["before"]], [(str(self.skills), "0 hits", True)], dead)
        self.assertNotIn("error", resigned, resigned)
        self.assertEqual(resigned["after"], [{"scope": f"directory:{self.skills}", "expiry": "never expires", "dead": "0 hits", "resign": False}], resigned)
        self.assertEqual(self.stored(DEAD), [(f"directory:{self.skills}", signing.NEVER)])
        self.assertFalse(dead["wide"] or resigned["wide"])
        with mock.patch.object(batches, "UNDO", 0.05):
            spanned = self.create_ask({**ASK, "command": OTHER_NODE, "cwd": str(self.two)})
            outside = self.create_ask({**ASK, "command": OTHER_NODE, "cwd": str(self.other)})
            chained = self.create_ask({**ASK, "command": f"{OTHER_NODE} && rm -rf x", "cwd": str(self.one)})
            self.settle(lambda: self.ask_status(spanned, "0") == "allowed")
        self.assertEqual((self.ask_status(outside, "0"), self.ask_status(chained, "0")), ("pending", "pending"))


if __name__ == "__main__":
    unittest.main()
