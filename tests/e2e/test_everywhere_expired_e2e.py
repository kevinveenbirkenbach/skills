from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import ASK, signing

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-298-expired-shots")))
STORE = "kvb-orchestrator.hide-expired"
SHARED = """
  const funnel = () => document.querySelector("#dock-filter details#task-filter");
  const hideBox = () => funnel() && funnel().querySelector('[data-pick="expired:hide"]');
  const openExpired = async () => (Funnel.open("expired") ? Boolean(await until(hideBox, 4000)) : false);
  const wordNode = () => funnel().querySelector('.task-sub-box[data-sub="expired"] .task-filter-word');
  const badge = () => funnel().dataset.active;
  const stored = () => localStorage.getItem("@STORE@");
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
"""
MATCH = """(async () => {@HELPERS@@SHARED@
  await screenShown(8000);
  const deckIds = () => [...new Set(all("#main .match-stack [data-card]").map((node) => node.dataset.card))];
  const asks = () => deckIds().filter((id) => id.startsWith("ask:")).sort();
  if (!(await until(() => deckIds().includes("@EXPIRED@") && deckIds().includes("@OPEN@"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  if (!(await openExpired())) {
    return {error: "no Expired entry in the filter"};
  }
  const groups = all(".funnel-cat-group", funnel()).map((node) => node.dataset.group);
  const cats = all('.funnel-cat-group[data-group="everywhere"] .funnel-cat', funnel()).map((node) => node.dataset.cat);
  const read = () => ({deck: asks(), checked: hideBox().checked, word: text(wordNode()), lines: wordNode().getClientRects().length, badge: badge(), stored: stored()});
  const before = read();
  hideBox().click();
  await until(() => !deckIds().includes("@EXPIRED@"), 6000);
  await until(() => hideBox() && hideBox().checked, 3000);
  await sleep(400);
  const after = read();
  funnel().open = false;
  return {groups, cats, before, after, wide: wide()};
})()"""
OPERATOR = """(async () => {@HELPERS@@SHARED@
  const chip = (id) => document.querySelector(`#main .triage-bar .chip[data-request="${id}"]`);
  if (!(await until(() => chip("all"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  if (chip("all").getAttribute("aria-pressed") !== "true") {
    chip("all").click();
  }
  await until(() => chip("all").getAttribute("aria-pressed") === "true", 3000);
  await sleep(400);
  const counts = Object.fromEntries(all("#main .triage-bar .chip").map((node) => [node.dataset.request, text(node.querySelector(".count"))]));
  const rows = all("#main .inbox-list > li").map((li) => li.dataset.ref).sort();
  return {counts, rows, stored: stored(), badge: badge(), wide: wide()};
})()"""
STREAM = """(async () => {@HELPERS@@SHARED@
  await streamShowsAll();
  const foot = () => document.querySelector("#main details.stale-footer");
  const feedRow = (ref) => Boolean(document.querySelector(`#main .feed > li[data-ref="${ref}"]`));
  if (!(await until(() => feedRow("@OPEN@"), 8000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(600);
  const hidden = {footer: Boolean(foot()), expired: feedRow("@EXPIRED@"), stored: stored(), badge: badge()};
  Funnel.open("expired");
  const reset = await until(() => funnel().querySelector(".funnel-reset:not([disabled])"), 3000);
  if (!reset) {
    return {hidden, error: "Clear stays disabled"};
  }
  reset.click();
  if (await until(foot, 6000)) {
    foot().querySelector("summary").click();
    await until(() => foot() && foot().open && all(".stale-list > li", foot()).length, 3000);
  }
  const cleared = {summary: foot() ? text(foot().querySelector("summary")) : null, rows: foot() ? all(".stale-list > li", foot()).map((li) => [li.dataset.ref, li.dataset.request]) : [],
    expired: feedRow("@EXPIRED@"), stored: stored(), badge: badge()};
  return {hidden, cleared, wide: wide()};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestEverywhereExpired(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        self.claim("s1", "Skills session")
        self.expired = self.create_ask({**ASK, "call_key": signing.call_key("Bash", {"command": ASK["command"]})})
        self.httpd.hub.asks.change(self.expired, {"expires": time.time() - 600})
        self.open = self.create_ask({**ASK, "command": "make open", "timeout": 3600})

    def step(self, name: str, screen: str, source: str) -> dict:
        probe = source.replace("@HELPERS@", base.HELPERS).replace("@SHARED@", SHARED).replace("@STORE@", STORE)
        probe = probe.replace("@EXPIRED@", f"ask:{self.expired}").replace("@OPEN@", f"ask:{self.open}")
        return {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{name}#{screen}", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{name}.png")}

    def test_chromium_hides_expired_items_on_match_inbox_and_stream_from_one_everywhere_switch_and_clear_brings_them_back(self):
        OUT.mkdir(parents=True, exist_ok=True)
        steps = [self.step("match", "tasks/match", MATCH), self.step("operator", "tasks/operator", OPERATOR), self.step("stream", "stream", STREAM)]
        data = self.drive(steps, None)
        (OUT / "chromium-everywhere-expired.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.assertEqual(len(data["results"]), len(steps), data)
        match, operator, stream = data["results"]
        for found in data["results"]:
            self.assertNotIn("error", found, found)
            self.assertFalse(found["wide"], found)
        expired, opened = f"ask:{self.expired}", f"ask:{self.open}"

        self.assertEqual(match["groups"][0], "everywhere", match)
        start = match["cats"].index("agent")
        self.assertEqual(match["cats"][start:start + 3], ["agent", "expired", "kind"], match)
        self.assertEqual(match["before"], {"deck": sorted([expired, opened]), "checked": False, "word": "Expired: 0 hidden", "lines": 1, "badge": "0", "stored": None}, match)
        self.assertEqual(match["after"], {"deck": [opened], "checked": True, "word": "Expired: 1 hidden", "lines": 1, "badge": "1", "stored": "true"}, match)

        self.assertEqual(operator["rows"], [opened], operator)
        self.assertEqual((operator["counts"]["open"], operator["counts"]["expired"], operator["counts"]["all"]), ("1", "0", "1"), operator)
        self.assertEqual((operator["stored"], operator["badge"]), ("true", "1"), operator)

        self.assertEqual(stream["hidden"], {"footer": False, "expired": False, "stored": "true", "badge": "1"}, stream)
        self.assertEqual(stream["cleared"], {"summary": "1 stale request · 1 expired", "rows": [[expired, "expired"]], "expired": False, "stored": "false", "badge": "0"}, stream)


if __name__ == "__main__":
    unittest.main()
