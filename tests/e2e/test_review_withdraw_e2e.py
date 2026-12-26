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
from hub_case import HubCase
from kvb_orchestrator import reviewing
from kvb_orchestrator.fields import REASON_LIMIT

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-245-withdraw-shots")))
REASON = "the bundle misses the migration"
LONG = ("migration " * REASON_LIMIT)[: REASON_LIMIT - 100] + "y" * 100
WIDTHS = ((1366, 900), (390, 844))
STREAM = """(async () => {@HELPERS@
  const row = await wholeEntry(await untilPaged(() => document.querySelector('#main li.entry.k-review[data-item$="/review:@ID@"]'), 8000));
  const reason = row ? row.querySelector(".text.reason") : null;
  if (!reason) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const box = reason.getBoundingClientRect();
  const found = {
    reason: text(reason),
    inside: box.right <= row.getBoundingClientRect().right + 1 && reason.scrollWidth <= reason.clientWidth + 1,
    wrapped: box.height > 2 * parseFloat(getComputedStyle(reason).fontSize),
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
  reason.style.whiteSpace = "nowrap";
  reason.style.overflowWrap = "normal";
  found.unwrappedOverflows = reason.scrollWidth > reason.clientWidth + 1;
  reason.style.whiteSpace = "";
  reason.style.overflowWrap = "";
  return found;
})()"""
WITHDRAW = """(async () => {@HELPERS@
  const shown = () => document.querySelector('#main [data-card="review:@ID@"]');
  if (!(await until(shown, 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const response = await fetch("/api/reviews/@ID@/withdraw", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({token: "@TOKEN@", reason: "@REASON@"})});
  const toast = await until(() => document.querySelector('#toasts .notice[data-withdrawn="@ID@"]'), 10000);
  const gone = await until(() => !shown(), 10000);
  await sleep(300);
  return {
    status: response.status,
    after: all("#main .match-deck-token[data-card]").map((token) => token.dataset.card),
    gone: Boolean(gone),
    kept: Boolean(document.querySelector('#main [data-card="review:@KEPT@"]')),
    title: toast ? text(toast.querySelector(".notice-title")) : null,
    lines: toast ? text(toast.querySelector(".notice-lines")) : null,
    toasts: all("#toasts .notice[data-withdrawn]").length,
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


def probe(script: str, **values: object) -> str:
    """Args:
        script: WITHDRAW or STREAM.
        values: per @NAME@ mark of the script its value.

    Returns:
        The probe ready to run in the page.
    """
    found = script.replace("@HELPERS@", base.HELPERS)
    for name, value in values.items():
        found = found.replace(f"@{name}@", str(value))
    return found


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestReviewWithdraw(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def requested(self, title: str, branch: str) -> tuple[str, str]:
        arguments = {**self.arguments(title, "", self.page(f"{branch}.html", "<!doctype html><title>p</title>")), "worktree": f"/repo/.worktrees/{branch}", "branch": branch, "agent": "Skills", "diff": base.SHIPPED}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"], result["structuredContent"]["withdraw_token"]

    def test_chromium_a_withdrawn_card_leaves_the_match_deck_and_a_toast_and_the_stream_say_how_and_why(self):
        OUT.mkdir(parents=True, exist_ok=True)
        kept, _ = self.requested("feat: stays", "stays")
        long_id, long_token = self.requested("feat: long reason", "long")
        self.assertEqual(self.post_json(f"/api/reviews/{long_id}/withdraw", {"token": long_token, "reason": LONG}, self.client())[0], 200)
        withdrawn = [self.requested(f"feat: withdrawn at {width}", f"withdrawn-{width}") for width, _ in WIDTHS]
        steps = [{"width": width, "height": height, "url": f"http://{self.host}/?{width}-withdraw#tasks/match", "wait": 1500, "probe": probe(WITHDRAW, ID=review_id, KEPT=kept, TOKEN=token, REASON=REASON),
                  "shot": str(OUT / f"chromium-{width}-withdrawn.png")} for (width, height), (review_id, token) in zip(WIDTHS, withdrawn, strict=True)]
        width, height = WIDTHS[-1]
        steps.append({"width": width, "height": height, "url": f"http://{self.host}/?{width}-stream#stream/all", "wait": 1500, "probe": probe(STREAM, ID=long_id), "shot": str(OUT / f"chromium-{width}-stream.png")})
        data = self.drive(steps, None)
        (OUT / "chromium-withdraw.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        stream = data["results"][-1]
        self.assertNotIn("error", stream, stream)
        self.assertEqual(stream["reason"], f"withdrawn by {reviewing.BY_TOKEN}: {LONG}", stream)
        self.assertEqual((stream["inside"], stream["wrapped"], stream["wide"], stream["unwrappedOverflows"]), (True, True, False, True), stream)
        for (width, _), (review_id, _), found in zip(WIDTHS, withdrawn, data["results"][:-1], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["status"], 200, found)
                self.assertTrue(found["gone"], found)
                self.assertNotIn(f"review:{review_id}", found["after"], found)
                self.assertTrue(found["kept"], found)
                self.assertEqual(found["title"], f"withdrawn by {reviewing.BY_TOKEN}: {REASON}", found)
                self.assertEqual(found["lines"], f"feat: withdrawn at {width}", found)
                self.assertEqual(found["toasts"], 1, found)
                self.assertFalse(found["wide"], found)
                self.assertEqual(self.status(review_id), "withdrawn")
        self.assertEqual(self.status(kept), "pending")


if __name__ == "__main__":
    unittest.main()
