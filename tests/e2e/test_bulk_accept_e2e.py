from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import OPTIONS, iso
from kvb_orchestrator import batches, ledger
from test_multi_decision_card_e2e import environ_or

OUT = Path(environ_or("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-416-shots")))
CHROMIUM = environ_or("CHROMIUM", "chromium")
SIGNED_AT = 1366
RISKY = ".github/workflows/ci.yml"
SECRET = {"path": "src/secret.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1,2 @@\n x = 1\n+token = call(\"\u2022\u2022\u2022\u2022\")", "note": "masked"}
FLOW = """(async () => {@HELPERS@
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    if (["/api/sign", "/api/inbox/approve"].includes(String(path))) {
      posted.push([String(path), JSON.parse(init.body).items.map((item) => [item.kind, item.id, item.verb])]);
    }
    return send(path, init);
  };
  const card = () => document.querySelector("#main .match-card.front");
  const front = () => (card() ? card().dataset.card : null);
  if (!(await until(card, 20000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const select = await until(() => document.querySelector("#grant-select"), 2000);
  if (select) {
    select.click();
  }
  await until(() => document.querySelector(".match-bulk-accept"), 4000);
  const key = (name) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  const seen = {};
  for (let turn = 0; turn < 8 && Object.keys(seen).length < 4; turn += 1) {
    const id = front();
    const box = card().querySelector(".match-bulk-check");
    const accept = document.querySelector("#main .match-actions .match-accept");
    seen[id] = {box: Boolean(box), acceptOpen: Boolean(accept) && !accept.disabled};
    if (box && id === "@RISKY_CARD@" && !box.checked) {
      box.click();
      await rest();
    }
    key("q");
    await e2eWaits.until(() => front() && front() !== id, 3000);
    await rest();
  }
  const bar = document.querySelector(".match-bulk-accept");
  const counted = text(bar);
  bar.click();
  const over = await until(() => all(".sheet-box button").find((node) => text(node).startsWith("Select all cards over")), 3000);
  const overWords = over ? text(over) : null;
  over.click();
  await until(() => all(".sheet-box .bulk-card").length === 2, 4000);
  const rows = Object.fromEntries(all(".sheet-box .bulk-card").map((row) => [row.dataset.card, {
    facts: Object.fromEntries(all(".bulk-fact", row).map((fact) => [fact.dataset.fact, Number(text(fact.querySelector("dd")))])),
    risky: all(".bulk-risky li", row).map(text),
    masked: all(".bulk-masked li", row).map(text),
  }]));
  const found = {seen, counted, overWords, rows, wide: document.documentElement.scrollWidth > innerWidth + 1};
  if (@SIGN@) {
    document.querySelector(".sheet-box .bulk-confirm").click();
    found.toast = await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Accept selected")), 15000);
    await rest();
    found.posted = posted;
    found.left = all("#main .match-card[data-card]").map((node) => node.dataset.card);
  }
  return found;
})()"""


@dataclass(frozen=True)
class Stage:
    """Args:
        title: the commit message the card shows.
        branch: its branch, checked out under /repo/.worktrees/.
        gate: its gate, "pass" or "fail".
        diff: its diff entries.
        created: when it was requested, so the deck order is fixed.
    """

    title: str
    branch: str
    gate: str
    diff: list[dict]
    created: float


@unittest.skipUnless(shutil.which(CHROMIUM), "no Chromium")
class TestBulkAcceptE2E(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        now = time.time()
        big = [self.entry(f"merged/{at:04d}.txt", "parent" if at < 600 else "moved" if at < 900 else "") for at in range(1001)]
        self.big = self.review(Stage("merge: bring main", "feature/big", "pass", big, now - 180))
        self.risky = self.review(Stage("ci: touch the workflow", "feature/risky", "fail", [self.entry(RISKY, ""), self.entry("src/a.py", ""), SECRET], now - 120))
        self.small = self.review(Stage("feat: small", "feature/small", "pass", [self.entry("src/two.py", "")], now - 60))
        result = self.tool("decision_request", {"question": "Which lane?", "options": OPTIONS, "agent": "Skills", "recommended": OPTIONS[0]["label"]})
        self.assertFalse(result["isError"], result)
        self.decision = result["structuredContent"]["id"]

    def entry(self, path: str, mark: str) -> dict:
        found = {"path": path, "status": "M", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -1 +1,2 @@\n x = 1\n+y = 2", "note": ""}
        return {**found, "provenance": mark} if mark else found

    def review(self, stage: Stage) -> str:
        page = self.page(f"{stage.branch.replace('/', '-')}.html", "<!doctype html><title>p</title>")
        arguments = {**self.arguments(stage.title, "", page), "worktree": f"/repo/.worktrees/{stage.branch}", "branch": stage.branch, "agent": "Skills", "gate": stage.gate, "diff": stage.diff}
        with mock.patch.object(ledger, "stamp", return_value=iso(stage.created)):
            result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        return result["structuredContent"]["id"]

    def step(self, size: tuple[int, int], signs: bool) -> dict:
        """Args:
            size: the window's width and height.
            signs: whether the probe accepts the sheet, its shot then
                showing the deck after the accept instead of the open sheet.
        """
        width, height = size
        flow = FLOW.replace("@HELPERS@", base.HELPERS).replace("@RISKY_CARD@", f"review:{self.risky}").replace("@SIGN@", "true" if signs else "false")
        return {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}-{signs}#tasks/match", "probe": flow,
                "shot": str(OUT / f"chromium-{width}-bulk-{'signed' if signs else 'sheet'}.png")}

    def steps(self) -> list[dict]:
        """Returns:
            One step per width that leaves the sheet open for its shot, then
            the one at SIGNED_AT that accepts it.
        """
        OUT.mkdir(parents=True, exist_ok=True)
        signing = next(size for size in base.WIDTHS if size[0] == SIGNED_AT)
        return [*(self.step(size, False) for size in base.WIDTHS), self.step(signing, True)]

    def check_sheet(self, found: dict) -> None:
        self.assertNotIn("error", found, found)
        cards = {f"review:{self.big}": True, f"review:{self.risky}": True, f"review:{self.small}": True, f"decision:{self.decision}": False}
        self.assertEqual({card: shown["box"] for card, shown in found["seen"].items()}, cards, found)
        self.assertFalse(found["seen"][f"review:{self.small}"]["acceptOpen"], found)
        self.assertEqual(found["overWords"], "Select all cards over 1000 files", found)
        self.assertEqual(found["rows"][f"review:{self.big}"], {"facts": {"total": 1001, "parent": 600, "moved": 300, "rest": 101, "risky": 0, "masked": 0}, "risky": [], "masked": []}, found)
        self.assertEqual(found["rows"][f"review:{self.risky}"], {"facts": {"total": 3, "parent": 0, "moved": 0, "rest": 3, "risky": 2, "masked": 1}, "risky": [RISKY, SECRET["path"]], "masked": [SECRET["path"]]}, found)
        self.assertFalse(found["wide"], found)

    def test_chromium_selects_commit_cards_shows_the_sheet_and_accepts_both_under_one_passkey(self):
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive(self.steps(), self.authenticator())
            (OUT / "chromium-bulk.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
            self.settle(lambda: self.status(self.big) == "approved" and self.status(self.risky) == "approved")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        for found in data["results"]:
            with self.subTest(signed="toast" in found):
                self.check_sheet(found)
        signed = data["results"][-1]
        self.assertTrue(signed["toast"].startswith("Accept selected: 2 decisions"), signed)
        self.assertEqual([path for path, _ in signed["posted"]], ["/api/sign", "/api/inbox/approve"], signed)
        self.assertEqual(sorted(signed["posted"][1][1]), sorted([["review", self.big, "approve"], ["review", self.risky, "approve"]]), signed)
        self.assertEqual(self.status(self.small), "pending")
        self.assertIsNotNone(self.httpd.hub.reviews.get(self.big)["proof"])
        self.assertEqual(self.httpd.hub.reviews.get(self.big)["proof"], self.httpd.hub.reviews.get(self.risky)["proof"])


if __name__ == "__main__":
    unittest.main()
