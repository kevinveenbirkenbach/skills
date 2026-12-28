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
import test_match_review_e2e as matched
from hub_case import HubCase
from hub_support import REPO_ROOT
from kvb_orchestrator import batches
from kvb_orchestrator.skill_scripts import Scripts

CHROMIUM = "chromium"
OUT = base.OUT / "gone-worktree-shots"
COMMAND = "python3 approval.py commit --port 8737 --review {review} --gate pass"
SCORE = "🎯 92 % 💥 5 % 💸 100 % ⏱️ 100 % 🛡️ 0 % 🏆 0"
PARENTS = f"{'2' * 40} {'d' * 40}"
UNSHOWN = {"status": "M", "mode": "100644", "additions": 0, "deletions": 0, "patch": "", "note": "patch not shown: file over the blob limit"}
SHIPPED = [{"path": "x.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1,2 @@\n x = 1\n+y = 2\n", "note": ""},
           {**UNSHOWN, "path": "locale/aa/LC_MESSAGES/docs.po"}, {**UNSHOWN, "path": "locale/ab/LC_MESSAGES/docs.po"}]
INIT = """() => {
  const real = window.fetch.bind(window);
  window.e2eCalls = [];
  window.fetch = async (input, options) => {
    const url = String(input && input.url ? input.url : input);
    const answer = await real(input, options);
    if (["/api/sign", "/api/inbox/approve", "/api/messages"].includes(url) && options && options.method === "POST") {
      const sent = JSON.parse(options.body);
      window.e2eCalls.push([url, answer.status, url === "/api/messages" ? (sent.text || "").split("\\n").slice(0, 2).join(" ") : (sent.items || []).map((item) => [item.kind, item.verb || ""])]);
    }
    return answer;
  };
}"""
STEPS = """
  const key = (name) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  const served = async () => (await (await fetch("/api/match", {cache: "no-store"})).json()).cards.map((one) => one.id);
  const words = () => all("#toasts .toast, #toasts .notice").map((node) => text(node).slice(0, 300));
  const releasing = () => Boolean(card() && card().classList.contains("match-release-card"));
  const release = async () => {
    if (!(await until(releasing, 8000))) {
      return false;
    }
    await rest();
    key("d");
    await until(() => window.e2eCalls.some(([url]) => url !== "/api/sign") || words().length, 20000);
    await rest();
    await e2eWaits.until(() => !words().length, 8000);
    await until(() => card() && card().dataset.card === "@ID@", 30000);
    return true;
  };
"""
ACCEPT = """(async () => {@HELPERS@@CARD@@STEPS@
  await screenShown(8000);
  if (!(await pick("@ID@"))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  await walkCard("d");
  await rest();
  const refused = words();
  const released = refused.length ? false : await release();
  return {refused, released, calls: window.e2eCalls, toasts: words(), front: card() ? card().dataset.card : null, stale: card() ? card().dataset.stale : null};
})()"""
REJECT = """(async () => {@HELPERS@@CARD@@STEPS@
  await screenShown(8000);
  localStorage.removeItem("kvb-orchestrator.match-handed");
  window.e2eCalls.length = 0;
  window.dispatchEvent(new Event("focus"));
  if (!(await pick("@ID@"))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await need("the Reject button locked while the row of the card is queued", () => document.querySelector("#main .match-reject").disabled);
  const button = document.querySelector("#main .match-reject");
  const tip = button ? button.dataset.tip || "" : "";
  const disabled = button ? button.disabled : null;
  key("a");
  await rest();
  return {disabled, tip, field: Boolean(document.querySelector(".match-feedback")), calls: window.e2eCalls, served: await served()};
})()"""


def probe(template: str, **values: str) -> str:
    found = template.replace("@HELPERS@", base.HELPERS).replace("@CARD@", matched.CARD).replace("@STEPS@", STEPS)
    for name, value in values.items():
        found = found.replace(f"@{name}@", value)
    return found


@unittest.skipUnless(shutil.which(CHROMIUM), "no Chromium")
class TestGoneWorktree(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        home = self.state / "home"
        home.mkdir()
        self.scripts.run = Scripts(REPO_ROOT / "skills", self.council, home).run
        self.base = f"http://localhost:{self.port}/"

    def requested(self, worktree: Path) -> str:
        worktree.mkdir(parents=True)
        row = {"slug": "store-commit-merge", "command": COMMAND, "dir": str(worktree), "check": "manual", "reason": "CLI ONLY: commit the approved merge"}
        page = self.page("gone.html", "<!doctype html><title>p</title>")
        arguments = {**self.arguments("Merge feature/iam into feature/store", "", page), "repo": f"{worktree}/.git", "worktree": str(worktree), "branch": "feature/store",
                     "agent": "Store", "row": row, "diff": SHIPPED, "parent": PARENTS, "score": SCORE}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        shutil.rmtree(worktree)
        return result["structuredContent"]["id"]

    def test_chromium_a_review_with_unshown_patches_accepts_and_then_refuses_a_reject_while_its_row_is_queued(self):
        review = self.requested(self.state / "funnel" / "store-release")
        card = f"review:{review}"
        at = {"width": 1366, "height": 900}
        steps = [{**at, "url": f"{self.base}?accept#tasks/match", "probe": probe(ACCEPT, ID=card), "shot": str(OUT / "chromium-gone-accept.png")},
                 {**at, "url": None, "probe": probe(REJECT, ID=card), "shot": str(OUT / "chromium-gone-reject.png")}]
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive(steps, self.authenticator(), init=INIT)
        (OUT / "chromium-gone-worktree.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        accepted, rejected = data["results"]
        self.assertNotIn("error", accepted, accepted)
        self.assertNotIn("error", rejected, rejected)
        self.assertEqual((accepted["refused"], accepted["released"]), ([], True), accepted)
        self.assertEqual(accepted["calls"], [["/api/sign", 200, [["review", "approve"]]], ["/api/inbox/approve", 202, [["review", "approve"]]]], accepted)
        self.assertEqual((accepted["toasts"], accepted["front"], accepted["stale"]), ([], card, "false"), accepted)
        self.assertEqual((rejected["disabled"], rejected["field"], rejected["calls"]), (True, False, []), rejected)
        self.assertTrue(rejected["tip"].startswith("Reject: not possible now"), rejected)
        self.assertEqual(self.status(review), "approved")


if __name__ == "__main__":
    unittest.main()
