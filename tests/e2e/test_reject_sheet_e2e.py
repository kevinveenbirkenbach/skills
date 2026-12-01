"""Exercise requirement 140 in a browser: the reject sheet toggles Comment, Message and Both, shows channel and recipients and sends one signed message."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import ledger

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-140-shots"))
SIZES = ((1920, 1080), (1366, 768), (390, 844))
FLOW = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const sheet = () => document.getElementById("sheet");
  const key = (target, word) => target.dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true}));
  const title = card().querySelector(".match-title, h2, h3");
  document.activeElement.blur();
  key(document.body, "a");
  if (!(await until(() => sheet().querySelector("textarea.match-feedback"), 3000))) {
    return {error: "no reject sheet"};
  }
  const message = () => sheet().querySelector(".reject-message");
  const mode = (value) => sheet().querySelector(`.reject-modes input[value="${value}"]`);
  const overflow = () => ({page: document.documentElement.scrollWidth > innerWidth + 1, sheet: all(".sheet-box, .sheet-body", sheet()).some((node) => node.scrollWidth > node.clientWidth + 1)});
  const found = {modes: all(".reject-modes input", sheet()).map((node) => [node.value, node.checked]), folded: message().hidden, commentWide: overflow()};
  mode("message").click();
  await sleep(100);
  found.open = !message().hidden;
  found.channels = all(".reject-message .deny-channels:not(.reject-recipients) input", sheet()).map((node) => [node.value, node.checked]);
  found.ticked = all(".reject-recipients input:checked", sheet()).map((node) => node.value);
  found.messageWide = overflow();
  const field = sheet().querySelector("textarea.match-feedback");
  field.value = "";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  found.empty = {why: text(sheet().querySelector(".reject-why")), off: sheet().querySelector(".match-feedback-reject").disabled};
  field.value = "split the change in two";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  mode("both").click();
  await sleep(100);
  found.bothWide = overflow();
  found.title = title ? text(title) : "";
  sheet().querySelector(".match-feedback-reject").click();
  found.signed = Boolean(await until(() => all(".toast, .notice").some((node) => / to Skills: sent/.test(text(node))), 15000));
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRejectSheet(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "match"}})
        for number in range(len(SIZES)):
            page = self.page(f"reject{number}.html", "<!doctype html><title>p</title>")
            arguments = {**self.arguments(f"feat: reject {number}", "", page), "worktree": f"/repo/.worktrees/feature/reject-{number}", "branch": f"feature/reject-{number}", "agent": "Skills"}
            with mock.patch.object(ledger, "stamp", return_value=iso(now - 600 + number)):
                result = self.tool("review_request", arguments)
            self.assertFalse(result["isError"], result)

    def check(self, found: dict) -> None:
        """Args:
            found: what FLOW returned for one viewport.
        """
        self.assertNotIn("error", found, found)
        self.assertEqual(found["modes"], [["comment", True], ["message", False], ["both", False]], found)
        self.assertTrue(found["folded"], found)
        self.assertTrue(found["open"], found)
        self.assertEqual(found["channels"], [["post", False], ["call", True], ["broadcast", False]], found)
        self.assertEqual(found["ticked"], ["Skills"], found)
        self.assertEqual(found["empty"], {"why": "Write the text the message carries.", "off": True}, found)
        for look in ("commentWide", "messageWide", "bothWide"):
            self.assertEqual(found[look], {"page": False, "sheet": False}, (look, found))
        self.assertTrue(found["signed"], found)

    def test_chromium_toggles_the_reject_sheet_and_sends_one_signed_message_at_three_widths(self):
        flow = FLOW.replace("@HELPERS@", base.HELPERS)
        for turn, (width, height) in enumerate(SIZES):
            with self.subTest(width=width):
                before = len(self.httpd.hub.messages.listed())
                step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?reject{width}#tasks/match", "wait": 1500, "probe": flow, "shot": str(OUT / f"chromium-reject-{width}.png")}
                # Trip-wire: every drive starts a fresh virtual authenticator, and the hub refuses a signature counter that did not grow past the last width's.
                data = self.drive([step], {**self.authenticator(), "signCount": 100 * turn}, "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
                (OUT / f"chromium-reject-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                self.check(data["results"][0])
                stored = self.httpd.hub.messages.listed()[before:]
                self.assertEqual([(row["to"], row["class"], row["text"].endswith(": split the change in two")) for row in stored], [("Skills", "call", True)])


if __name__ == "__main__":
    unittest.main()
