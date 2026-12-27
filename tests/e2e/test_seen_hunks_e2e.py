from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from kvb_orchestrator.seen import REJECTED, SEEN

SHARED = "-old\n+new"
PATCH = f"@@ -1 +1 @@\n{SHARED}\n@@ -20 +20 @@\n-x\n+only-b"
DIFF = [{"path": "app.py", "status": "M", "mode": "100644", "additions": 2, "deletions": 2, "patch": PATCH, "note": ""}]
APPROVED = [{**DIFF[0], "patch": f"@@ -5 +5 @@\n{SHARED}"}]
WIDTHS = ((1366, 768), (768, 1024), (390, 844))
ONLY_B = [{**DIFF[0], "patch": "@@ -30 +30 @@\n-x\n+only-b"}]


def signed_in_browser(*hunks: list[str]) -> str:
    """Args:
        hunks: the worktree, path, @@ line and lines of each hunk a grant this browser signed bound, or the
            worktree, path, "whole", mode and patch of a whole file it bound.

    Returns:
        The init script that keeps their digests in the page's signed-hunks store before its scripts run.
    """
    digests = [hashlib.sha256(json.dumps(hunk, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest() for hunk in hunks]
    return f"() => localStorage.setItem(\"kvb-orchestrator.signed-hunks\", {json.dumps(json.dumps(digests))})"


WORKTREE = "/repo/.worktrees/feature/seen"
SHARED_HUNK = [WORKTREE, "app.py", "@@ -1 +1 @@", "-old", "+new"]
ONLY_B_HUNK = [WORKTREE, "app.py", "@@ -20 +20 @@", "-x", "+only-b"]
WHOLE_PATCH = [WORKTREE, "app.py", "whole", "100644", PATCH]
PROBE = """(async () => {@HELPERS@@UNLABELLED@
  const scope = () => document.querySelector(@SCOPE@);
  if (@PEEK@) {
    const tab = await until(() => scope() || document.querySelector('#main .match-deck-dot[data-card="@REF@"]'), 10000);
    if (tab && !scope()) {
      tab.click();
    }
  }
  if (@OPEN@) {
    const row = await until(() => document.querySelector('#main .inbox-list > li[data-ref="@REF@"] .headline'), 10000);
    if (row) {
      row.click();
    }
  }
  const fold = await until(() => scope() && scope().querySelector("tr.seen-hunk:not([hidden])"), 10000);
  if (!fold) {
    return {error: text(scope() || document.getElementById("main")).slice(0, 400)};
  }
  const body = fold.closest("tbody");
  const button = fold.querySelector("button");
  const before = {hidden: all("tr[hidden]", body).length, shows: text(button), tip: button.title, unlabelled: unlabelled(fold)};
  fold.querySelector("button").click();
  await sleep(300);
  return {before, hidden: all("tr[hidden]:not(.seen-hunk)", body).length, shown: all("tr.add td.code", body).map(text), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def review_page() -> str:
    rows = (
        '<tr class="hunk"><td colspan="3"></td><td class="code">@@ -1 +1 @@</td></tr>'
        '<tr class="del"><td class="num">1</td><td class="num"></td><td class="sign">-</td><td class="code">old</td></tr>'
        '<tr class="add"><td class="num"></td><td class="num">1</td><td class="sign">+</td><td class="code">new</td></tr>'
        '<tr class="hunk"><td colspan="3"></td><td class="code">@@ -20 +20 @@</td></tr>'
        '<tr class="del"><td class="num">20</td><td class="num"></td><td class="sign">-</td><td class="code">x</td></tr>'
        '<tr class="add"><td class="num"></td><td class="num">20</td><td class="sign">+</td><td class="code">only-b</td></tr>'
    )
    return ('<!DOCTYPE html><html><body><section class="group" id="staged" data-files="1"><details class="file" data-path="app.py"><summary>'
            '<span class="badge modified" title="modified">M</span><span class="path">app.py</span><span class="stat"><span class="add">+2</span>'
            f'<span class="del">&minus;2</span></span></summary><table class="diff"><tbody>{rows}</tbody></table></details></section></body></html>')


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestSeenHunks(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        arguments = {**self.arguments("feat: seen hunks", "", self.page("seen.html", review_page())), "worktree": WORKTREE, "branch": "feature/seen", "agent": "Skills session", "diff": DIFF}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        self.review = result["structuredContent"]["id"]
        self.httpd.hub.seen_hunks.decide("review:aaaaaaaaaaaaaaaa", "fix(store) shared", APPROVED, SEEN)
        self.httpd.hub.seen_hunks.decide("review:bbbbbbbbbbbbbbbb", "fix(store) only b", ONLY_B, SEEN)

    def probe(self, scope: str, opens: bool, peeks: bool) -> str:
        values = {"@HELPERS@": base.HELPERS, "@UNLABELLED@": base.UNLABELLED, "@SCOPE@": json.dumps(scope), "@OPEN@": "true" if opens else "false", "@PEEK@": "true" if peeks else "false", "@REF@": f"review:{self.review}"}
        template = PROBE
        for key, value in values.items():
            template = template.replace(key, value)
        return template

    def steps(self) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        ref = f"review:{self.review}"
        views = (("tasks", "#stream/inbox", f'#main .inbox-list > li[data-ref="{ref}"]', False, False),
                 ("match", "#tasks/match", f'#main .match-card.front[data-card="{ref}"]', False, True),
                 ("review", "#stream/inbox", "#sheet", True, False))
        return [{"width": width, "height": height, "url": f"{local}?{view}{width}{hash_}", "wait": 1500, "probe": self.probe(scope, opens, peeks), "shot": self.shot(f"chromium-{width}-seen-hunks-{view}")}
                for view, hash_, scope, opens, peeks in views for width, height in WIDTHS]

    def test_chromium_folds_only_the_hunk_this_browser_signed_in_tasks_match_and_the_review_page(self):
        data = self.drive(self.steps(), None, init=signed_in_browser(SHARED_HUNK))
        (base.OUT / "chromium-seen-hunks.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        for result in data["results"]:
            with self.subTest(result=result):
                self.assertNotIn("error", result, result)
                before = result["before"]
                self.assertEqual((before["hidden"], before["shows"], before["unlabelled"]), (3, "👁", []))
                self.assertIn("fix(store) shared", before["tip"])
                self.assertEqual((result["hidden"], result["shown"], result["wide"]), (0, ["new", "only-b"], False))


FRONT = """
  const dot = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"]') || document.querySelector('#main .match-deck-dot[data-card="@REF@"]'), 10000);
  if (dot && dot.classList.contains("match-deck-dot")) {
    dot.click();
  }
"""
ALL_SEEN_PROBE = """(async () => {@HELPERS@@FRONT@
  const file = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"] .match-file[data-path="app.py"]'), 10000);
  if (!file) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const mark = file.querySelector("summary .fold-mark[data-mark]");
  return {open: file.open, fold: file.dataset.fold || "", chip: mark ? text(mark) : "", folds: all("tr.seen-hunk", file).length};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAllSeen(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        arguments = {**self.arguments("feat: all seen", "", self.page("seen.html", review_page())), "worktree": WORKTREE, "branch": "feature/seen", "agent": "Skills session", "diff": DIFF}
        self.review = self.tool("review_request", arguments)["structuredContent"]["id"]
        self.httpd.hub.seen_hunks.decide("review:aaaaaaaaaaaaaaaa", "fix(store) shared", APPROVED, SEEN)
        self.httpd.hub.seen_hunks.decide("review:bbbbbbbbbbbbbbbb", "fix(store) only b", ONLY_B, SEEN)

    def match_step(self, name: str) -> dict:
        local = f"http://localhost:{self.port}/"
        probe = ALL_SEEN_PROBE.replace("@HELPERS@", base.HELPERS).replace("@FRONT@", FRONT).replace("@REF@", f"review:{self.review}")
        return {"width": 1366, "height": 768, "url": f"{local}?{name}#tasks/match", "wait": 1500, "probe": probe, "shot": self.shot(f"chromium-1366-{name}-match")}

    def test_chromium_collapses_a_file_whose_whole_patch_this_browser_signed_under_the_receipt_alone(self):
        data = self.drive([self.match_step("all-seen")], None, init=signed_in_browser(SHARED_HUNK, ONLY_B_HUNK, WHOLE_PATCH))
        self.assertEqual(data["results"], [{"open": False, "fold": "signed", "chip": "🧾", "folds": 0}])

    def test_chromium_folds_a_file_whose_hunks_were_signed_one_by_one_and_folds_each_hunk_inside(self):
        data = self.drive([self.match_step("pieced")], None, init=signed_in_browser(SHARED_HUNK, ONLY_B_HUNK))
        self.assertEqual(data["results"], [{"open": False, "fold": "seen", "chip": "🧾", "folds": 2}])

    def test_chromium_ignores_hunks_the_hub_alone_marks_seen(self):
        data = self.drive([self.match_step("hub-seen")], None)
        self.assertEqual(data["results"], [{"open": True, "fold": "", "chip": "", "folds": 0}])


FOLD_MARKS_PROBE = """(async () => {@HELPERS@@FRONT@
  const file = await until(() => document.querySelector('#main .match-card.front[data-card="@REF@"] .match-file[data-path="app.py"]'), 10000);
  if (!file) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  const fold = file.querySelector("tr.seen-hunk button");
  const back = file.querySelector('tr.rejected-hunk [data-mark="rejected"]');
  return {open: file.open, fold: fold ? [text(fold), fold.title] : null, back: back ? [text(back), back.title] : null,
    shown: all("tr.add:not([hidden]) td.code", file).map(text), hidden: all("tr.add[hidden] td.code", file).map(text)};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFoldMarks(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        arguments = {**self.arguments("feat: fold marks", "", self.page("seen.html", review_page())), "worktree": WORKTREE, "branch": "feature/seen", "agent": "Skills session", "diff": DIFF}
        self.review = self.tool("review_request", arguments)["structuredContent"]["id"]
        self.httpd.hub.seen_hunks.decide("review:aaaaaaaaaaaaaaaa", "fix(store) card a", APPROVED, SEEN)
        self.httpd.hub.seen_hunks.decide("review:cccccccccccccccc", "feat: card c", ONLY_B, REJECTED)

    def test_chromium_card_b_folds_the_hunk_card_a_approved_under_the_eye_and_keeps_the_new_one_open(self):
        local = f"http://localhost:{self.port}/"
        probe = FOLD_MARKS_PROBE.replace("@HELPERS@", base.HELPERS).replace("@FRONT@", FRONT).replace("@REF@", f"review:{self.review}")
        step = {"width": 1366, "height": 768, "url": f"{local}?fold-marks#tasks/match", "wait": 1500, "probe": probe, "shot": self.shot("chromium-1366-fold-marks-match")}
        found = self.drive([step], None, init=signed_in_browser(SHARED_HUNK))["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["open"], found["fold"][0], found["back"][0], found["shown"], found["hidden"]), (True, "👁", "↩️", ["only-b"], ["new"]))
        self.assertIn("fix(store) card a", found["fold"][1])
        self.assertIn("feat: card c", found["back"][1])


if __name__ == "__main__":
    unittest.main()
