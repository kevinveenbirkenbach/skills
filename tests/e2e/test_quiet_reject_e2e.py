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
from hub_support import iso
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-236-shots")))
COMMAND = f"make deploy ENV=stage {'--flag ' * 12}"
REASON = "Deploy the stage once more with each flag that the last run left out"
ROWS = ("operator/quiet-note", "operator/quiet-send")
ANSWERS = [
    {"text": "fix the gate first", "count": 4, "last": 0},
    {"text": "fix the lint", "count": 3, "last": 0},
    {"text": "fix the docs", "count": 2, "last": 0},
    {"text": "fix the tests", "count": 1, "last": 0},
    {"text": "rebase onto main", "count": 1, "last": 0},
]
FLOW = """(async () => {@HELPERS@
  const now = Date.now() / 1000;
  window.localStorage.setItem("kvb-orchestrator.answers", JSON.stringify(@ANSWERS@.map((row) => ({...row, last: now - row.last}))));
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    if (String(path) === "/api/inbox/approve") {
      posted.push(JSON.parse(init.body).items.map((item) => [item.id, item.verb, item.channel || null, item.reason || null]));
    }
    return send(path, init);
  };
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const sheet = () => document.getElementById("sheet");
  const field = () => sheet().querySelector("textarea.match-feedback");
  const key = (target, word) => target.dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true}));
  const type = (words) => {
    field().value = words;
    field().dispatchEvent(new Event("input", {bubbles: true}));
  };
  const look = () => ({
    title: text(sheet().querySelector(".sheet-head .panel-title")),
    subject: sheet().querySelector(".reject-subject") ? [text(sheet().querySelector(".reject-subject")), sheet().querySelector(".reject-subject").title] : null,
    tabs: all(".reject-tab", sheet()).map((tab) => [text(tab), tab.getAttribute("aria-selected"), tab.title]),
    note: text(sheet().querySelector(".reject-note")), button: text(sheet().querySelector(".match-feedback-reject")),
    cloud: Boolean(sheet().querySelector(".answer-cloud")), radios: all("input[type=radio][name^='reject-mode']", sheet()).length,
    focused: document.activeElement === field(), wide: document.documentElement.scrollWidth > innerWidth + 1,
  });
  const open = async () => {
    document.activeElement.blur();
    key(document.body, "a");
    return Boolean(await until(field, 3000));
  };
  const found = {front: card().dataset.card};
  if (!(await open())) {
    return {error: "no reject sheet"};
  }
  await rest();
  found.opened = look();
  sheet().querySelector('.reject-tab[data-mode="send"]').click();
  found.sent = look();
  sheet().querySelector('.reject-tab[data-mode="note"]').click();
  found.note = look();
  type("fix");
  found.hints = all(".answer-hints .answer-hint", sheet()).map((hint) => hint.dataset.answer);
  const clock = sheet().querySelector(".answer-recall");
  type("");
  if (clock) {
    clock.click();
  }
  found.clock = all(".slash-list .slash-option").length;
  key(field(), "Escape");
  if (!@RELEASE@) {
    sheet().querySelector(".sheet-head button").click();
    return found;
  }
  type("fix the gate first");
  sheet().querySelector(".match-feedback-reject").click();
  await until(() => card() && card().dataset.card !== found.front, 3000);
  if (!(await open())) {
    return {...found, error: "no second reject sheet"};
  }
  found.sendTab = look().tabs.map(([label, selected]) => [label, selected]);
  sheet().querySelector('.reject-tab[data-mode="send"]').click();
  type("the gate is red");
  sheet().querySelector(".match-feedback-reject").click();
  const release = await until(() => document.querySelector("#main .match-release"), 4000);
  if (release) {
    release.click();
  }
  await until(() => posted.length, 15000);
  found.posted = posted;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQuietReject(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "match"}})
        rows = {task: {"title": COMMAND, "workdir": work.name, "description": REASON, "check": "done", "roles": {"Skills": "A", "Operator": "R"}} for task in ROWS}
        self.write_council({"rasci.json": rows})

    def step(self, width: int, height: int, release: bool) -> dict:
        """Args:
            width: the viewport width.
            height: the viewport height.
            release: whether the step rejects both rows, the first as a note, and releases them.

        Returns:
            One drive step.
        """
        flow = FLOW.replace("@HELPERS@", base.HELPERS).replace("@ANSWERS@", json.dumps(ANSWERS)).replace("@RELEASE@", "true" if release else "false")
        return {"width": width, "height": height, "url": f"http://localhost:{self.port}/?quiet{width}#tasks/match", "probe": flow, "shot": str(OUT / f"chromium-quiet-{width}.png")}

    def check(self, found: dict) -> None:
        """Args:
            found: what FLOW returned for one viewport.
        """
        self.assertNotIn("error", found, found)
        opened, sent, noted = found["opened"], found["sent"], found["note"]
        self.assertEqual(opened["title"], "Reject", found)
        self.assertEqual(opened["subject"], [f"Command · {REASON[:60]}…", f"Command · {REASON}"], found)
        self.assertEqual([[label, selected] for label, selected, _ in opened["tabs"]], [["📝 Note", "true"], ["📨 Send", "false"]], found)
        self.assertEqual((opened["note"], opened["button"]), (opened["tabs"][0][2], "Reject"), found)
        self.assertEqual([[label, selected] for label, selected, _ in sent["tabs"]], [["📝 Note", "false"], ["📨 Send", "true"]], found)
        self.assertEqual((sent["note"], sent["button"]), (opened["tabs"][1][2], "Reject and send"), found)
        self.assertEqual((noted["note"], noted["button"]), (opened["tabs"][0][2], "Reject"), found)
        for state in (opened, sent, noted):
            self.assertEqual((state["cloud"], state["radios"], state["focused"], state["wide"]), (False, 0, True, False), found)
        self.assertEqual(found["hints"], ["fix the gate first", "fix the lint", "fix the docs"], found)
        self.assertGreaterEqual(found["clock"], len(ANSWERS), found)

    def test_chromium_the_quiet_dialog_switches_tabs_suggests_and_sends_the_note_or_the_reason_at_desktop_and_phone_width(self):
        OUT.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([self.step(390, 844, False), self.step(1366, 768, True)], self.authenticator())
        (OUT / "chromium-quiet.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for found in data["results"]:
            self.check(found)
        released = data["results"][-1]
        self.assertEqual(released["sendTab"], [["📝 Note", "true"], ["📨 Send", "false"]], released)
        items = [item for batch in released["posted"] for item in batch]
        self.assertIn([ROWS[0], "reject", "note", "fix the gate first"], items, released)
        self.assertIn([ROWS[1], "reject", "call", "the gate is red"], items, released)


if __name__ == "__main__":
    unittest.main()
