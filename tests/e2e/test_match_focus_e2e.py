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
from kvb_orchestrator import ledger

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-123-shots")))
FILES = [f"src/f{number}.py" for number in range(1, 8)]
WITHHELD = "src/f6.py"
FLOW = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const stack = () => document.querySelector("#main .match-stack");
  const key = (word) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true}));
  const words = () => text(card().querySelector(".match-page-words"));
  const dots = () => all(".match-dot", card()).map((dot) => dot.dataset.verdict);
  const settle = () => sleep(350);
  const found = {first: card().dataset.card};
  document.activeElement.blur();
  key("Enter");
  await settle();
  found.opened = {focus: stack().dataset.focus, words: words(), wide: Math.round(card().getBoundingClientRect().width) >= Math.round(stack().getBoundingClientRect().width) - 2,
    head: Math.round(card().querySelector(".match-focus-head").getBoundingClientRect().height), bar: all(".match-focus-bar button", stack()).map(name)};
  key("Escape");
  await settle();
  found.closed = {focus: stack().dataset.focus, front: card().dataset.card, files: all(".match-file", card()).length};
  key("Enter");
  await settle();
  key("d");
  await settle();
  found.fine = {words: words(), dots: dots()};
  key("a");
  await settle();
  const field = await until(() => card().querySelector('.match-comment textarea[aria-label="Comment on src/f2.py"]'), 3000);
  found.flagged = {field: Boolean(field), focused: document.activeElement === field, dots: dots()};
  field.value = "split this file";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  card().querySelector(".match-comment .match-save").click();
  await settle();
  document.activeElement.blur();
  key("ArrowRight");
  await settle();
  found.moved = {words: words(), dots: dots()};
  key("ArrowLeft");
  await settle();
  found.back = words();
  key("ArrowRight");
  await settle();
  key("d");
  await settle();
  key("d");
  await settle();
  key("d");
  await settle();
  const withheld = card().querySelector(`.match-file[data-path="${CSS.escape("@WITHHELD@")}"]`);
  found.withheld = {words: words(), note: text(withheld.querySelector(".note")), file: Boolean(withheld.querySelector(".file-modes"))};
  key("d");
  await settle();
  key("d");
  await settle();
  const summary = card().querySelector(".match-focus-summary");
  const deck = () => all(".match-actions .match-act", stack());
  const left = (node) => Math.round(node.getBoundingClientRect().left);
  const view = () => card().querySelector(".match-dot-line .match-card-view");
  found.summary = summary ? {words: words(), rows: all(".match-focus-row", summary).map((row) => [row.dataset.path, row.dataset.verdict]), comments: all(".match-focus-comments li", summary).map(text),
    bodyButtons: all("button", summary).length, deck: deck().map((button) => [name(button), button.classList.contains("match-reject") ? "reject" : button.classList.contains("match-later") ? "later" : "accept"]),
    ordered: deck().length === 3 && left(deck()[0]) < left(deck()[1]) && left(deck()[1]) < left(deck()[2]),
    view: view() ? {title: view().title, leftOfDots: left(view()) < left(card().querySelector(".match-dot-row"))} : null} : null;
  const toSummary = async () => {
    key("Enter");
    await settle();
    const dots = all(".match-dot", card());
    dots[dots.length - 1].click();
    await settle();
  };
  if (view()) {
    view().click();
    await settle();
  }
  found.viewClosed = stack().dataset.focus;
  await toSummary();
  key("Escape");
  await settle();
  found.escClosed = stack().dataset.focus;
  await toSummary();
  const cancel = deck()[0];
  if (cancel) {
    cancel.click();
  }
  const reason = await until(() => document.querySelector("#sheet textarea.match-feedback"), 3000);
  found.prefill = reason ? reason.value : null;
  if (reason) {
    document.querySelector("#sheet .match-feedback-reject").click();
  }
  const release = await until(() => document.querySelector('#main .match-decision[data-verdict="reject"]'), 6000);
  found.sent = release ? text(release.querySelector(".match-decision-feedback")) : null;
  found.after = stack().dataset.focus;
  return found;
})()"""


def patch(lines: int) -> str:
    """Args:
        lines: the context lines of the file.

    Returns:
        A one-hunk patch of the lines with one added line after line 3.
    """
    rows = [f"@@ -1,{lines} +1,{lines + 1} @@"] + [f" line {number}" for number in range(1, lines + 1)]
    rows.insert(4, "+added line")
    return "\n".join(rows)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchFocus(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "match"}})
        diff = [{"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "" if path == WITHHELD else patch(6), "note": "content withheld" if path == WITHHELD else ""} for path in FILES]
        page = self.page("focus.html", "<!doctype html><title>p</title>")
        arguments = {**self.arguments("feat: seven files", "", page), "worktree": "/repo/.worktrees/feature/focus", "branch": "feature/focus", "agent": "Skills", "diff": diff}
        with mock.patch.object(ledger, "stamp", return_value=iso(now - 120)):
            result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        self.first = result["structuredContent"]["id"]

    def check(self, found: dict) -> None:
        """Args:
            found: what FLOW returned for one viewport.
        """
        self.assertNotIn("error", found, found)
        self.assertEqual(found["first"], f"review:{self.first}", found)
        self.assertEqual((found["opened"]["focus"], found["opened"]["words"], found["opened"]["wide"]), ("true", f"1/7 {FILES[0]}", True), found)
        self.assertLess(found["opened"]["head"], 64, found)
        self.assertEqual(found["opened"]["bar"], ["Flag", "Back", "Next", "Fine"], found)
        self.assertEqual(found["closed"], {"focus": "false", "front": f"review:{self.first}", "files": 7}, found)
        self.assertEqual(found["fine"], {"words": f"2/7 {FILES[1]}", "dots": ["fine", *["open"] * 6, "summary"]}, found)
        self.assertEqual(found["flagged"], {"field": True, "focused": True, "dots": ["fine", "flag", *["open"] * 5, "summary"]}, found)
        self.assertEqual(found["moved"], {"words": f"3/7 {FILES[2]}", "dots": ["fine", "flag", *["open"] * 5, "summary"]}, found)
        self.assertEqual(found["back"], f"2/7 {FILES[1]}", found)
        self.assertEqual(found["withheld"]["words"], f"6/7 {WITHHELD}", found)
        self.assertIn("withheld", found["withheld"]["note"], found)
        self.assertFalse(found["withheld"]["file"], found)
        self.assertEqual(found["summary"]["words"], "Summary of 7 files", found)
        self.assertEqual(found["summary"]["rows"], [[path, "flag" if path == FILES[1] else "fine"] for path in FILES], found)
        self.assertEqual(found["summary"]["comments"], [f"{FILES[1]}: split this file"], found)
        self.assertEqual(found["summary"]["bodyButtons"], 2, found)
        self.assertEqual(found["summary"]["deck"], [["Cancel", "reject"], ["Skip", "later"], ["Accept (1 blocker)", "accept"]], found)
        self.assertTrue(found["summary"]["ordered"], found)
        self.assertTrue(found["summary"]["view"]["title"].startswith("Card view"), found)
        self.assertTrue(found["summary"]["view"]["leftOfDots"], found)
        self.assertEqual((found["viewClosed"], found["escClosed"]), ("false", "false"), found)
        self.assertEqual(found["prefill"], f"{FILES[1]}: split this file", found)
        self.assertEqual(found["sent"], f"{FILES[1]}: split this file", found)
        self.assertEqual(found["after"], "false", found)

    def test_chromium_pages_through_the_files_judges_them_and_sends_the_reject_at_desktop_and_phone_width(self):
        flow = FLOW.replace("@HELPERS@", base.HELPERS).replace("@WITHHELD@", WITHHELD)
        for width, height in ((1366, 768), (390, 844)):
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?focus{width}#tasks/match", "wait": 1500, "probe": flow, "shot": str(OUT / f"chromium-focus-{width}.png")}
                self.httpd.hub.seen_hunks.marks.cards.clear()
                data = self.drive([step], None)
                (OUT / f"chromium-focus-{width}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                self.check(data["results"][0])


if __name__ == "__main__":
    unittest.main()
