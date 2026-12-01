"""Exercise requirement 121 in a browser: a comment draft outlives a new card, saved comments take edit and delete, the sent text is what is left."""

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

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-121-shots"))
FIRST = "src/app.py"
INIT = """() => {
  const real = window.fetch.bind(window);
  window.e2eMatch = null;
  window.fetch = (input, options) => {
    const url = String(input && input.url ? input.url : input);
    if (url.startsWith("/api/match") && window.e2eMatch) {
      return Promise.resolve(new Response(JSON.stringify({cards: window.e2eMatch}), {headers: {"Content-Type": "application/json"}}));
    }
    return real(input, options);
  };
}"""
FLOW = """(async () => {@HELPERS@
  const card = () => document.querySelector("#main .match-card.front");
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const first = card().dataset.card;
  const key = (word) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: word, bubbles: true, cancelable: true}));
  const rightClick = (line) => {
    const row = card().querySelector(`.match-file[data-path="@FIRST@"] tr[data-line="${line}"]`);
    row.scrollIntoView({block: "center"});
    const spot = row.getBoundingClientRect();
    row.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: spot.left + 40, clientY: spot.top + 4, button: 2}));
  };
  const fieldOf = (line) => card() && card().querySelector(`.match-comment textarea[aria-label="Comment on @FIRST@:${line}"]`);
  const type = (field, words) => {
    field.focus();
    field.value = words;
    field.dispatchEvent(new Event("input", {bubbles: true}));
  };
  const saveOf = (field) => field.closest(".match-comment").querySelector(".match-save");
  const count = () => text(card().querySelector('.match-file[data-path="@FIRST@"] .match-marks'));
  const marks = () => all(".match-mark .match-mark-text", card()).map(text);
  const markOf = (words) => all(".match-mark", card()).find((row) => text(row.querySelector(".match-mark-text")) === words);
  const found = {first};
  rightClick(3);
  const three = await until(() => fieldOf(3), 3000);
  type(three, "rename this helper");
  three.setSelectionRange(6, 6);
  three.dispatchEvent(new KeyboardEvent("keyup", {bubbles: true}));
  const served = (await (await fetch("/api/match", {cache: "no-store"})).json()).cards;
  const twin = served.find((one) => one.id !== first) || served[0];
  window.e2eMatch = [...served, {...twin, id: "review:e2e-new", ref: "e2e-new", hash: "e2e", title: "e2e: arrived meanwhile"}];
  found.arrived = Boolean(await until(() => document.querySelector('#main [data-card="review:e2e-new"]'), 20000));
  await sleep(300);
  const kept = fieldOf(3);
  found.kept = kept ? {rebuilt: kept !== three, value: kept.value, caret: [kept.selectionStart, kept.selectionEnd], focused: document.activeElement === kept, front: card().dataset.card} : null;
  rightClick(5);
  const five = await until(() => fieldOf(5), 3000);
  type(five, "drop this line");
  saveOf(five).click();
  await sleep(300);
  found.other = {three: fieldOf(3) ? fieldOf(3).value : null, five: Boolean(fieldOf(5)), marks: marks(), count: count()};
  saveOf(fieldOf(3)).click();
  await sleep(300);
  found.both = {marks: marks(), count: count(), tools: all(".match-mark", card()).map((row) => [name(row.querySelector(".match-mark-edit")), name(row.querySelector(".match-mark-delete"))])};
  markOf("drop this line").querySelector(".match-mark-edit").click();
  const edit = await until(() => card().querySelector(".match-comment textarea"), 3000);
  found.reopened = edit ? edit.value : null;
  type(edit, "drop this line, it is dead");
  saveOf(edit).click();
  await sleep(300);
  found.edited = {marks: marks(), count: count()};
  markOf("rename this helper").querySelector(".match-mark-delete").click();
  await sleep(300);
  found.deleted = {marks: marks(), count: count()};
  key("a");
  const feedback = await until(() => document.querySelector(".sheet-box .match-feedback"), 3000);
  found.sent = feedback ? feedback.value : null;
  window.e2eMatch = null;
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
class TestMatchCommentDrafts(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "match"}})
        self.first = self.review("feat: commented stage", "feature/one", [(FIRST, 20)], now - 120)
        self.review("feat: second stage", "feature/two", [("src/two.py", 8)], now - 60)

    def review(self, title: str, branch: str, files: list[tuple[str, int]], created: float) -> str:
        """Args:
            title: the stage's title.
            branch: its branch.
            files: (path, context lines) of each file of its diff.
            created: when the review was requested, so the first review is
                the front card.

        Returns:
            The review's id.
        """
        diff = [{"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": patch(lines), "note": ""} for path, lines in files]
        page = self.page(f"{branch.replace('/', '-')}.html", "<!doctype html><title>p</title>")
        arguments = {**self.arguments(title, "", page), "worktree": f"/repo/.worktrees/{branch}", "branch": branch, "agent": "Skills", "diff": diff}
        with mock.patch.object(ledger, "stamp", return_value=iso(created)):
            result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def test_chromium_keeps_the_draft_through_a_new_card_and_sends_only_the_comments_left(self):
        flow = FLOW.replace("@HELPERS@", base.HELPERS).replace("@FIRST@", FIRST)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?drafts#tasks/match", "wait": 1500, "probe": flow, "shot": str(OUT / "chromium-drafts.png")}
        data = self.drive([step], None, init=INIT)
        (OUT / "chromium-drafts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["first"], f"review:{self.first}", found)
        self.assertTrue(found["arrived"], found)
        self.assertEqual(found["kept"], {"rebuilt": True, "value": "rename this helper", "caret": [6, 6], "focused": True, "front": f"review:{self.first}"}, found)
        self.assertEqual(found["other"], {"three": "rename this helper", "five": False, "marks": ["drop this line"], "count": "1"}, found)
        self.assertEqual(found["both"]["count"], "2", found)
        self.assertEqual(sorted(found["both"]["marks"]), ["drop this line", "rename this helper"], found)
        self.assertEqual(found["both"]["tools"], [["Edit comment", "Delete comment"]] * 2, found)
        self.assertEqual(found["reopened"], "drop this line", found)
        self.assertEqual(sorted(found["edited"]["marks"]), ["drop this line, it is dead", "rename this helper"], found)
        self.assertEqual(found["edited"]["count"], "2", found)
        self.assertEqual(found["deleted"], {"marks": ["drop this line, it is dead"], "count": "1"}, found)
        self.assertEqual(found["sent"], f"{FIRST}:5: drop this line, it is dead", found)


if __name__ == "__main__":
    unittest.main()
