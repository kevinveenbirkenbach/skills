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

import test_match_release_card_e2e as deck
import test_match_review_e2e as matched
import test_sso_login_e2e as signon
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-321-seen-walk-shots")))
FRONT = """(async () => {@HELPERS@@CARD@@STEPS@
  if (location.hash !== "#tasks/match") {
    location.hash = "#tasks/match";
  }
  await screenShown(8000);
  if (!(await until(card, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  for (let tries = 0; tries < 10 && card().dataset.card !== "@COMMIT@"; tries += 1) {
    const id = card().dataset.card;
    key("q");
    await until(() => card() && card().dataset.card !== id, 3000);
    await rest();
  }
  if (card().dataset.card !== "@COMMIT@") {
    return {error: "Q never brought the commit card"};
  }
  await rest();
  const accept = () => document.querySelector("#main .match-stack > .match-actions .match-accept");
  const look = () => ({disabled: accept() ? accept().disabled : null, label: accept() ? accept().getAttribute("aria-label") : null, front: card().dataset.card, marks: all(".file-seen", card()).map((mark) => mark.dataset.seen)});
"""
STREAM = FRONT + """  const before = look();
  key("e");
  await until(() => card() && card().dataset.focus === "true", 3000);
  await rest();
  const files = all(".match-focus-stream > .match-file", card()).length;
  const open = all(".match-focus-stream > .match-file[open]", card()).length;
  const pages = [Number(card().dataset.page)];
  for (let step = 1; step < files; step += 1) {
    key("s");
    await rest();
    pages.push(Number(card().dataset.page));
  }
  key("w");
  await rest();
  const back = Number(card().dataset.page);
  const marks = all(".match-focus-stream .file-seen", card()).map((mark) => mark.dataset.seen);
  key("Escape");
  await until(() => card() && card().dataset.focus !== "true", 3000);
  await rest();
  return {before, files, open, pages, back, marks, after: look()};
})()"""
DASH = FRONT + """  key("e");
  await until(() => card() && card().dataset.focus === "true", 3000);
  await rest();
  const files = all(".match-focus-stream > .match-file", card()).length;
  for (let step = 0; step < files; step += 1) {
    key("d");
  }
  await rest();
  const marks = all(".match-focus-stream .file-seen", card()).map((mark) => mark.dataset.seen);
  return {files, marks, summary: Number(card().dataset.page), after: look()};
})()"""
HELD = FRONT + """  key("e");
  await until(() => card() && card().dataset.focus === "true", 8000);
  await rest();
  const files = all(".match-focus-stream > .match-file", card()).length;
  const press = (repeat) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "d", repeat, bubbles: true, cancelable: true}));
  const work = {redraws: 0, repaints: 0};
  const watch = new MutationObserver((changes) => changes.forEach((change) => {
    work.repaints += change.type === "attributes" ? 1 : 0;
    work.redraws += [...change.addedNodes].some((node) => node.nodeType === 1 && (node.matches(".match-card.front") || node.querySelector(".match-card.front"))) ? 1 : 0;
  }));
  watch.observe(document.getElementById("main"), {subtree: true, childList: true, attributeFilter: ["data-seen"]});
  const start = performance.now();
  press(false);
  for (let step = 1; step < files; step += 1) {
    setTimeout(() => press(true), step * @REPEAT_MS@);
  }
  setTimeout(() => document.body.dispatchEvent(new KeyboardEvent("keyup", {key: "d", bubbles: true, cancelable: true})), files * @REPEAT_MS@);
  const done = await until(() => Number(card().dataset.page) === files, 120000);
  const elapsed = Math.round(performance.now() - start);
  watch.disconnect();
  await rest();
  const marks = all(".match-focus-stream .file-seen", card()).map((mark) => mark.dataset.seen);
  const dots = all(".match-dot", card()).map((dot) => dot.dataset.seen || "");
  const fine = (card().textContent.match(/Fine/g) || []).length;
  return {files, done: Boolean(done), elapsed, ...work, marks, dots, fine, after: look()};
})()"""
REPEAT_MS = 33
HELD_FILES = 298
HELD_SIZES = (12, 40, 120, 400, 800)
AGAIN = FRONT + """  return {again: look()};
})()"""
PARTIAL = FRONT + """  const before = look();
  key("e");
  await until(() => card() && card().dataset.focus === "true", 3000);
  await rest();
  const fresh = all(".match-focus-stream > .match-file", card()).map((file) => all("tr.hunk", file).flatMap((row, index) => (row.hasAttribute("data-fresh") ? [index] : [])));
  return {before, fresh};
})()"""
LATER = "\n@@ -20,2 +21,3 @@\n line 20\n+added later\n line 21"


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchSeenWalk(deck.ReleaseDeck):
    def test_chromium_w_and_s_step_files_in_one_stream_accept_opens_once_every_file_was_seen_and_a_reload_only_hints_at_them(self):
        OUT.mkdir(parents=True, exist_ok=True)
        commit = f"review:{self.commit}"
        steps = [{"width": 1366, "height": 900, "url": f"{self.base}?1366-{name}#tasks/match", "shot": str(OUT / f"chromium-1366-{name}.png"),
                  "probe": deck.probe(script, commit=commit)} for name, script in (("stream", STREAM), ("again", AGAIN))]
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive(steps, self.authenticator(), init=deck.INIT)
        (OUT / "chromium-walk.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error and "403" not in error], [])
        found, again = data["results"]
        self.assertNotIn("error", found, found)
        files = found["files"]
        self.assertGreater(files, 1, found)
        self.assertEqual(found["before"]["disabled"], True, found)
        self.assertRegex(found["before"]["label"], rf"^Accept.*: {files} unseen$", found)
        self.assertEqual(found["before"]["marks"], ["unseen"] * files, found)
        self.assertEqual(found["open"], files, found)
        self.assertEqual(found["pages"], list(range(files)), found)
        self.assertEqual(found["back"], files - 2, found)
        self.assertEqual(found["marks"], ["seen"] * files, found)
        self.assertEqual((found["after"]["disabled"], found["after"]["front"], found["after"]["marks"]), (False, commit, ["seen"] * files), found)
        self.assertNotIn("error", again, again)
        self.assertEqual((again["again"]["disabled"], again["again"]["marks"]), (True, ["before"] * files), again)
        self.assertFalse(self.httpd.hub.opened_hunks.file.exists())

    def test_chromium_d_pressed_back_to_back_through_every_file_counts_each_file_seen_and_opens_accept(self):
        commit = f"review:{self.commit}"
        step = {"width": 1366, "height": 900, "url": f"{self.base}?1366-dash#tasks/match", "shot": None, "probe": deck.probe(DASH, commit=commit)}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=deck.INIT)
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertGreater(found["files"], 1, found)
        self.assertEqual((found["marks"], found["summary"]), (["seen"] * found["files"], found["files"]), found)
        self.assertEqual(found["after"]["disabled"], False, found)

    def test_chromium_d_held_through_a_card_of_many_large_files_keeps_up_with_the_key_repeat(self):
        diff = [{"path": f"locale/l{index:03}/LC_MESSAGES/docs.po", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": matched.patch(HELD_SIZES[index % len(HELD_SIZES)]), "note": ""} for index in range(HELD_FILES)]
        commit = f"review:{self.review('feat: many locale files', '/repo/.worktrees/feature/locales', 'feature/locales', 'Store', diff)}"
        step = {"width": 1366, "height": 900, "url": f"{self.base}?1366-held#tasks/match", "shot": None, "probe": deck.probe(HELD, commit=commit, repeat_ms=str(REPEAT_MS))}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=deck.INIT)
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        files = found["files"]
        self.assertEqual(files, HELD_FILES, {key: found[key] for key in ("files", "done", "elapsed")})
        self.assertTrue(found["done"], found["elapsed"])
        self.assertEqual(found["marks"], ["seen"] * files, {"elapsed": found["elapsed"], "seen": found["dots"].count("seen"), "fine": found["fine"], "errors": data["errors"][:5]})
        self.assertEqual(found["after"]["disabled"], False, found["after"]["label"])
        work = {key: found[key] for key in ("redraws", "repaints", "elapsed")}
        self.assertLess(found["elapsed"], files * REPEAT_MS * 3 // 2, work)
        self.assertLess(found["redraws"], files // 10, work)
        self.assertLess(found["repaints"], files * files // 10, work)

    def test_chromium_under_sign_on_a_re_requested_review_shows_unchanged_files_opened_before_and_only_its_new_hunk_fresh(self):
        OUT.mkdir(parents=True, exist_ok=True)
        signon.enforce_sso(self)
        signer = self.authenticator()
        walk = {"width": 1366, "height": 900, "url": f"{self.base}?1366-walk#tasks/match", "shot": None, "probe": deck.probe(STREAM, commit=f"review:{self.commit}")}
        with mock.patch.object(batches, "UNDO", 0.3):
            walked = self.drive([walk], signer, init=deck.INIT)
        self.assertNotIn("error", walked["results"][0], walked)
        diff = [{"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": matched.patch(lines), "note": ""} for path, lines in matched.FILES]
        diff[-1] = {**diff[-1], "additions": 2, "patch": diff[-1]["patch"] + LATER}
        again = f"review:{self.review('feat: match review again', '/repo/.worktrees/feature/again', 'feature/again', 'Skills', diff)}"
        step = {"width": 1366, "height": 900, "url": f"{self.base}?1366-partial#tasks/match", "shot": str(OUT / "chromium-1366-partial.png"), "probe": deck.probe(PARTIAL, commit=again)}
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], signer, init=deck.INIT)
        (OUT / "chromium-partial.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["before"]["front"], found["before"]["marks"], found["before"]["disabled"]), (again, ["before", "before", "partial"], True), found)
        self.assertRegex(found["before"]["label"], r"^Accept.*: 3 unseen$", found)
        self.assertEqual(found["fresh"], [[], [], [1]], found)


if __name__ == "__main__":
    unittest.main()
