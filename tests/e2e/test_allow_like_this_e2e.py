from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import ASK
from kvb_orchestrator import batches

OUT = base.OUT / "hub-378-shots"
LANG = "C.UTF-8"
WIDER = "C*"
GH = f"env LANG={LANG} gh run rerun 1 --failed --repo a/b"
SECOND = GH.replace(" 1 ", " 2 ")
RERUN = "^gh run rerun [0-9]+ --failed --repo a/b$"
CARD = """(async () => {@HELPERS@
  await screenShown(8000);
  const card = () => document.querySelector('#main .match-stack .match-card.front[data-kind="ask"]');
  if (!(await until(() => card() && card().querySelector(".match-command-box .match-env"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  const box = card().querySelector(".match-command-box");
  const [env, command] = [box.querySelector(".match-env"), box.querySelector(".match-command")];
  const wand = box.querySelector("[data-allow-similar]");
  return {
    rows: all(".match-env-row", env).map((row) => [text(row.querySelector("dt")), text(row.querySelector("dd"))]),
    above: env.getBoundingClientRect().bottom <= command.getBoundingClientRect().top + 1,
    command: text(command), wand: wand ? wand.title : null,
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""
WIZARD = """(async () => {@HELPERS@
  await screenShown(8000);
  const card = () => document.querySelector('#main .match-stack .match-card.front[data-kind="ask"]');
  if (!(await until(() => card() && card().querySelector("[data-allow-similar]"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  card().querySelector("[data-allow-similar]").click();
  const form = await until(() => document.querySelector("#sheet .allow-form"), 6000);
  const field = () => document.querySelector('#sheet .allow-env [data-env="LANG"]');
  const live = () => document.querySelector("#sheet [data-live-count]");
  const regex = () => text(document.querySelector("#sheet [data-regex]"));
  if (!form || !(await until(() => field() && live().dataset.matched === "2", 6000))) {
    return {error: "no wizard or no count", sheet: form ? text(form).slice(0, 300) : ""};
  }
  const found = {sheet: text(document.querySelector("#sheet .sheet-head h2")), drafted: field().value, regex: regex(), matched: live().dataset.matched, live: text(live()),
    tool: form.querySelector('input[aria-label="Tool"]').value, scope: form.querySelector('input[aria-label="Scope"]').value, legend: text(document.querySelector("#sheet .allow-env legend"))};
  field().value = "@WIDER@";
  field().dispatchEvent(new Event("input", {bubbles: true}));
  found.recounted = Boolean(await until(() => text(document.querySelector("#sheet .allow-sentence-line")).includes('LANG="@WIDER@"') && live().dataset.matched === "2", 4000));
  found.sentence = text(document.querySelector("#sheet .allow-sentence-line"));
  found.signable = Boolean(await until(() => !form.querySelector("[data-sign]").disabled, 4000));
  const outer = document.querySelector("#sheet .sheet-box").getBoundingClientRect();
  found.spills = all("#sheet .allow-env *").filter((node) => {
    const box = node.getBoundingClientRect();
    return box.width > 0 && (box.left < outer.left - 1 || box.right > outer.right + 1);
  }).map((node) => node.className || node.tagName);
  if (@SUBMIT@) {
    form.requestSubmit();
    found.closed = Boolean(await until(() => document.getElementById("sheet").hidden, 15000));
  }
  return found;
})()"""


@unittest.skipUnless(shutil.which("chromium"), "no Chromium")
class TestAllowLikeThis(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.snapshot()
        for command in (GH, SECOND):
            self.create_ask({**ASK, "command": command, "timeout": 3600})
        self.page_url = f"http://localhost:{self.port}/"

    def steps(self, browser: str, submit: bool) -> list[dict]:
        card = CARD.replace("@HELPERS@", base.HELPERS)
        wizard = WIZARD.replace("@HELPERS@", base.HELPERS).replace("@WIDER@", WIDER)
        cards = [{"width": width, "height": height, "url": f"{self.page_url}?card{width}#tasks/match", "wait": 1500, "probe": card, "shot": str(OUT / f"{browser}-{width}-ask-card-env.png")} for width, height in ((1366, 900), (390, 844))]
        look = {"width": 1366, "height": 900, "url": f"{self.page_url}?look#tasks/match", "wait": 1500, "probe": wizard.replace("@SUBMIT@", "false"), "shot": str(OUT / f"{browser}-1366-allow-like-this.png")}
        signed = [{"width": 1920, "height": 1080, "url": f"{self.page_url}?sign#tasks/match", "wait": 1500, "probe": wizard.replace("@SUBMIT@", "true"), "shot": str(OUT / f"{browser}-1920-allow-like-this-signed.png")}] if submit else []
        return [*cards, look, *signed]

    def check(self, data: dict, browser: str, signed: bool) -> None:
        (OUT / f"{browser}-allow-like-this.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        cards, wizards = data["results"][:2], data["results"][2:]
        for found in cards:
            self.assertNotIn("error", found, found)
            self.assertEqual((found["rows"], found["above"], found["wand"], found["wide"]), ([["LANG", LANG]], True, "Allow like this", False), found)
            self.assertIn(found["command"], (GH, SECOND))
        for found in wizards:
            self.assertNotIn("error", found, found)
            self.assertEqual((found["sheet"], found["legend"], found["drafted"], found["regex"], found["tool"], found["scope"]), ("Allow like this…", "Variables", LANG, RERUN, "Bash", "repo:/repo"), found)
            self.assertEqual(found["live"], "Would allow 2 of the last 2 asks; 2 of them no rule allows yet.")
            self.assertTrue(found["recounted"] and found["signable"], found)
            self.assertEqual(found["spills"], [], found)
        self.assertEqual(wizards[-1].get("closed", False), signed, wizards[-1])

    def test_chromium_shows_the_variables_above_the_command_drafts_them_apart_and_the_signed_rule_grants_the_next_ask(self):
        self.check(self.drive(self.steps("chromium", True), self.authenticator()), "chromium", True)
        stored = [rule for rule in self.httpd.hub.rules.listed() if rule["pattern"] == RERUN]
        self.assertEqual([(rule["env"], rule["tool"], rule["scope"], rule["enabled"]) for rule in stored], [({"LANG": WIDER}, "Bash", "repo:/repo", True)])
        with mock.patch.object(batches, "UNDO", 0.05):
            matched = self.create_ask({**ASK, "command": GH.replace(" 1 ", " 7 ").replace(LANG, "C")})
            other = self.create_ask({**ASK, "command": GH.replace(LANG, "de_DE.UTF-8")})
            extra = self.create_ask({**ASK, "command": GH.replace("gh run", "TZ=UTC gh run")})
            uncovered = self.create_ask({**ASK, "command": GH.replace("gh run", "HOME=/tmp/h gh run")})
            self.settle(lambda: self.ask_status(matched, "0") == "allowed")
        self.assertEqual([self.ask_status(ask_id, "0") for ask_id in (other, extra, uncovered)], ["pending"] * 3)

    def test_firefox_shows_the_variables_above_the_command_and_drafts_them_apart(self):
        self.check(self.drive(self.steps("firefox", False), None, "bidi.mjs", "firefox"), "firefox", False)


if __name__ == "__main__":
    unittest.main()
