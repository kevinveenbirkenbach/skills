from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator import batches
from kvb_orchestrator.register import REGISTER, operator_rows, read_register
from kvb_orchestrator.skill_scripts import RADIO, Scripts


def environ_or(name: str, fallback: str) -> str:
    """Args:
        name: an environment variable.
        fallback: what stands in while it is unset.
    """
    if name in os.environ:
        return os.environ[name]
    return fallback


OUT = Path(environ_or("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-414-multi-shots")))
CHROMIUM = environ_or("CHROMIUM", "chromium")
SENT_AT = 1366
LABELS = ["Start lane A", "Start lane B", "Start lane C"]
COMMANDS = ["git status", "git log -1", "git branch"]
PICKED = f"{LABELS[0]}\n{LABELS[2]}"
PROBE = """(async () => {@HELPERS@
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    if (String(path) === "/api/inbox/approve") {
      posted.push(JSON.parse(init.body).items.map((item) => [item.kind, item.id, item.verb, item.label]));
    }
    return send(path, init);
  };
  const card = await until(() => document.querySelector('#main .match-card.front[data-card="@CARD@"]'), 8000);
  if (!card) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const options = () => all(".match-options button.option", card);
  const pick = document.querySelector("#main .match-actions .match-accept");
  const field = card.querySelector(".option.other textarea");
  const look = () => ({pressed: options().map((option) => option.getAttribute("aria-pressed")), disabled: pick.disabled});
  const bound = options().map((option) => all(".option-bound", option).map(text));
  const before = look();
  field.value = "start none";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  await sleep(200);
  const other = pick.disabled;
  field.value = "";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  [0, 2].forEach((index) => options()[index].click());
  await sleep(200);
  const found = {before, other, bound, toggled: look(), wide: document.documentElement.scrollWidth > innerWidth + 1};
  pick.click();
  const overview = await until(() => document.querySelector("#main .match-overview"), 3000);
  found.rows = overview ? all("#main .match-decision").map((item) => all(".match-verdict .pick-chip", item).map(text)) : [];
  if (@SEND@) {
    document.querySelector("#main .match-release").click();
    found.toast = await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Release")), 15000);
    found.posted = posted;
  }
  return found;
})()"""
TICKED = """(async () => {@HELPERS@
  const card = await until(() => document.querySelector('#main .match-card.front[data-card="@CARD@"]'), 8000);
  if (!card) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  [0, 2].forEach((index) => all(".match-options button.option", card)[index].click());
  await sleep(300);
  return {pressed: all(".match-options button.option", card).map((option) => option.getAttribute("aria-pressed"))};
})()"""


@unittest.skipUnless(shutil.which(CHROMIUM), "no Chromium")
class TestMultiDecisionCard(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        home = self.state / "home"
        home.mkdir()
        self.real = Scripts(REPO_ROOT / "skills", self.council, home).run
        self.scripts.run = self.routed

    def routed(self, script: str, args: list[str]) -> dict:
        if script == RADIO:
            return {"command": "radio", "code": 0, "stdout": "", "stderr": ""}
        return self.real(script, args)

    def asked(self) -> str:
        options = [{"label": label, "description": "", "row": {"slug": f"multi-{label[-1].lower()}", "command": command, "dir": str(self.pages), "reason": "picked"}}
                   for label, command in zip(LABELS, COMMANDS, strict=True)]
        result = self.tool("decision_request", {"question": "Which lanes start?", "options": options, "agent": "Skills", "recommended": "", "multi": True})
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def handed(self, decision_id: str) -> list[str]:
        return [job["task"] for job in sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"]) if job.get("source") == f"decision:{decision_id}"]

    def step(self, width: int, height: int, probe: str, name: str) -> dict:
        """Args:
            probe: the probe script, its placeholders filled.
            name: the suffix of the view and the screenshot.
        """
        return {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}-{name}#tasks/match", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-{name}.png")}

    def steps(self, decision_id: str) -> list[dict]:
        """Returns:
            A step per width that only ticks A and C, for the screenshots, then
            a step per width that drives the card, the one at SENT_AT last and
            releasing.
        """
        card = f"decision:{decision_id}"
        ticked = [self.step(width, height, TICKED.replace("@HELPERS@", base.HELPERS).replace("@CARD@", card), "multi-ticked") for width, height in base.WIDTHS]
        driven = [self.step(width, height, PROBE.replace("@HELPERS@", base.HELPERS).replace("@CARD@", card).replace("@SEND@", "true" if width == SENT_AT else "false"), "multi")
                  for width, height in sorted(base.WIDTHS, key=lambda size: size[0] == SENT_AT)]
        return ticked + driven

    def check_driven(self, found: dict) -> None:
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], {"pressed": ["false"] * 3, "disabled": True}, found)
        self.assertFalse(found["other"], found)
        self.assertEqual([len(shown) for shown in found["bound"]], [1, 1, 1], found)
        for shown, letter, command in zip(found["bound"], "abc", COMMANDS, strict=True):
            self.assertTrue(all(part in shown[0] for part in (f"operator/multi-{letter}", command, str(self.pages))), shown)
        self.assertEqual(found["toggled"], {"pressed": ["true", "false", "true"], "disabled": False}, found)
        self.assertEqual(found["rows"], [[LABELS[0], LABELS[2]]], found)
        self.assertFalse(found["wide"], found)

    def test_chromium_ticking_two_boxes_signs_once_and_both_rows_reach_the_queue(self):
        decision_id = self.asked()
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive(self.steps(decision_id), self.authenticator())
            self.settle(lambda: len(self.handed(decision_id)) == 2)
        (OUT / "chromium-multi.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        ticked, results = data["results"][:len(base.WIDTHS)], data["results"][len(base.WIDTHS):]
        self.assertEqual(ticked, [{"pressed": ["true", "false", "true"]}] * len(base.WIDTHS))
        for found in results:
            with self.subTest(sent="posted" in found):
                self.check_driven(found)
        self.assertTrue(data["results"][-1]["toast"].startswith("Release: 1 decision"), data["results"][-1])
        self.assertEqual(data["results"][-1]["posted"], [[["decision", decision_id, "approve", PICKED]]])
        self.assertEqual(self.handed(decision_id), ["operator/multi-a", "operator/multi-c"])
        self.assertNotIn("operator/multi-b", [row["task"] for row in operator_rows(read_register(self.council / REGISTER))])


if __name__ == "__main__":
    unittest.main()
