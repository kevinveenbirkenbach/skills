from __future__ import annotations

import json
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_bind_cards_e2e as cards
import test_match_never_missing_e2e as missing
from hub_case import HubCase, mcp_proxy
from hub_support import OPTIONS
from kvb_orchestrator import callers

CHROMIUM = "chromium"
OUT = base.OUT / "rebind-409-shots"
MAIN, STAGE = "Main 2.0", "Stage 2.0"
SIGN = """(async () => {@HELPERS@@BIND@
  const seen = [];
  for (const count of [2, 1]) {
    if (!(await until(() => binds().length === count && (front() || "").startsWith("bind:") && card().querySelector(".match-bind-key"), 15000))) {
      return {error: text(document.getElementById("main")).slice(0, 400), order: order(), seen};
    }
    await sleep(600);
    const shownKey = card().querySelector(".match-bind-key");
    const marked = card().querySelector(".match-bind-replaces");
    seen.push({key: text(shownKey), replaces: marked ? text(marked) : "", beside: Boolean(marked) && shownKey.nextElementSibling === marked,
      waiting: card().querySelector(".match-bind-signs").dataset.waiting});
    document.querySelector("#main .match-actions .match-accept").click();
    await until(() => binds().length === count - 1, 20000);
  }
  await sleep(400);
  return {seen, gone: !binds().length, asserts: window.e2eAsserts, signed: sent("/api/callers/bind").map((body) => body.bindings)};
})()"""


@unittest.skipUnless(shutil.which(CHROMIUM), "no Chromium")
class TestMatchRebind(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    proxy = missing.TestMatchNeverMissing.proxy
    relayed = missing.TestMatchNeverMissing.relayed
    asking = missing.TestMatchNeverMissing.asking
    bound = missing.TestMatchNeverMissing.bound

    def test_chromium_signs_a_plain_card_and_a_rebind_card_marked_with_the_replaced_key_each_with_its_own_passkey(self):
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills session")
        old = self.asking(MAIN)
        self.bound(self.pin())
        made = self.relayed(old, "decision_request", {"question": "Still open after the rebind?", "options": OPTIONS, "recommended": "Merge now"})["result"]["structuredContent"]["id"]
        staged = callers.shown(self.asking(STAGE).public())
        retired, new = old.key, self.asking(MAIN)
        shown, replaced = callers.shown(new.public()), callers.shown(old.public())
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?409-rebind#tasks/match", "wait": 1500, "probe": cards.probe(SIGN, 2), "shot": str(OUT / "chromium-1366-rebind.png")}
        data = self.drive([step], self.authenticator(), init=cards.WATCH)
        (OUT / "chromium-rebind.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        [found] = data["results"]
        self.assertNotIn("error", found, found)
        self.assertCountEqual([(row["key"], row["replaces"], row["beside"], row["waiting"]) for row in found["seen"]],
                              [(staged, "", False, "1"), (shown, f"replaces {replaced}", True, "1")])
        self.assertEqual((found["gone"], found["asserts"]), (True, 2), found)
        self.assertCountEqual(found["signed"], [[{"agent": STAGE, "fingerprint": staged}], [{"agent": MAIN, "fingerprint": shown, "replaces": replaced}]])
        self.assertEqual({row["agent"]: row["fingerprint"] for row in self.httpd.hub.callers_view()["bound"]}, {MAIN: shown, STAGE: staged})
        sent = json.dumps({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "review_list", "arguments": {}}}).encode()
        status, _, answer = self.call("POST", "/mcp", sent, {"Host": self.host, "Content-Type": "application/json", **mcp_proxy.signed_headers(retired, "POST", "/mcp", sent, time.time())})
        self.assertEqual((status, json.loads(answer)["error"]["code"], json.loads(answer)["error"]["message"]), (200, callers.NAME_HELD, callers.REPLACED.format(MAIN)))
        self.assertEqual(self.httpd.hub.decisions.get(made)["agent"], MAIN)
        self.assertIn("result", self.relayed(new, "review_list", {}))


if __name__ == "__main__":
    unittest.main()
