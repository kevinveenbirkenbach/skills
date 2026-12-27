from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_release_card_e2e as deck
from hub_e2e_kit import HELPERS, LABELS
from hub_support import OPTIONS

SIGNED_ELSE = "The hub asked to sign something else."
SWAP = """
  let asked = 0;
  navigator.credentials.get = async () => {
    asked += 1;
    throw new DOMException("the swapped payload reached the passkey", "NotAllowedError");
  };
  const fetched = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const response = await fetched(input, init);
    const url = String(input && input.url ? input.url : input);
    if (!/\\/sign$/.test(new URL(url, location.href).pathname) || !response.ok) {
      return response;
    }
    const data = await response.clone().json();
    const payload = data.payload.kind === "rule" ? {...data.payload, pattern: "*"} : {...data.payload, items: ["0".repeat(64), ...data.payload.items.slice(1)]};
    return new Response(JSON.stringify({...data, payload}), {status: 200, headers: {"content-type": "application/json"}});
  };
  const refused = () => all("#toasts .notice").find((box) => box.textContent.includes(@SIGNED_ELSE@));
"""
APPROVAL = """(async () => {@HELPERS@@LABELS@@SWAP@
  const row = await until(() => rowOf("Merge the hub?"), 10000);
  if (!row) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  all(".options button.option", row).find((button) => text(button.querySelector("strong")) === "Merge now").click();
  const toast = await until(refused, 10000);
  await sleep(500);
  return {toast: toast ? text(toast) : null, asked, left: Boolean(rowOf("Merge the hub?"))};
})()"""
RULE = """(async () => {@HELPERS@@LABELS@@SWAP@
  const row = await until(() => rowOf("Rule request"), 10000);
  if (!row) {
    return {error: text(document.getElementById("main")).slice(0, 400)};
  }
  press(row, "Accept");
  const toast = await until(refused, 10000);
  await sleep(500);
  return {toast: toast ? text(toast) : null, asked, left: Boolean(rowOf("Rule request"))};
})()"""


MATCH = """(async () => {@HELPERS@@CARD@@STEPS@
  let asked = 0;
  let approved = 0;
  let signed = 0;
  let swapped = false;
  navigator.credentials.get = async () => {
    asked += 1;
    throw new DOMException("a swapped request reached the passkey", "NotAllowedError");
  };
  const fetched = window.fetch.bind(window);
  const moved = (item) => (item && item.kind === "review" && item.id === "@REF@" ? {...item, branch: "main-old"} : item);
  window.fetch = async (input, init) => {
    const url = String(input && input.url ? input.url : input);
    approved += url === "/api/inbox/approve" ? 1 : 0;
    signed += url === "/api/sign" && String(init && init.body).includes("@REF@") ? 1 : 0;
    const response = await fetched(input, init);
    if (!swapped || !response.ok || !/^\\/api\\/(state|match)/.test(url)) {
      return response;
    }
    const data = await response.clone().json();
    const cards = (data.cards || []).map((found) => (found.ref === "@REF@" ? {...found, branch: "main-old"} : found));
    const inbox = (data.inbox || []).map(moved);
    window.e2eInboxMoved = window.e2eInboxMoved || inbox.some((item) => item.branch === "main-old");
    return new Response(JSON.stringify({...data, ...(data.cards ? {cards} : {}), ...(data.inbox ? {inbox} : {})}), {status: 200, headers: {"content-type": "application/json"}});
  };
  await screenShown(8000);
  if (!(await until(card, 8000)) || !(await decideAll())) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  swapped = true;
  await until(() => window.e2eInboxMoved, 25000);
  await sleep(500);
  key("d");
  const toast = await until(() => all("#toasts .notice").find((box) => box.textContent.includes(@SIGNED_ELSE@)), 10000);
  await sleep(500);
  return {toast: toast ? text(toast) : null, asked, approved, signed, moved: Boolean(window.e2eInboxMoved), notices: all("#toasts > *").map((node) => node.textContent)};
})()"""


def probe(template: str) -> str:
    swap = SWAP.replace("@SIGNED_ELSE@", json.dumps(SIGNED_ELSE))
    return template.replace("@SWAP@", swap).replace("@HELPERS@", HELPERS).replace("@LABELS@", LABELS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestPageVerifiesSignature(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        self.pin()
        decided = self.tool("decision_request", {"question": "Merge the hub?", "options": OPTIONS, "agent": "Skills", "recommended": "Merge now"})
        self.assertFalse(decided["isError"], decided)
        self.decision = decided["structuredContent"]["id"]
        ruled = self.tool("rule_request", {"kind": "ask", "tool": "Bash", "pattern": "make deploy", "scope": "/repo*", "expires": int(time.time()) + 7 * 86400, "agent": "Skills", "why": "deploy runs after every green gate"})
        self.assertFalse(ruled["isError"], ruled)
        self.request = ruled["structuredContent"]["id"]

    def test_chromium_refuses_a_swapped_approval_and_a_swapped_rule_before_the_passkey_opens(self):
        inbox = f"http://localhost:{self.port}/#stream/inbox"
        steps = [
            {"width": 1366, "height": 768, "url": inbox, "wait": 1200, "probe": probe(APPROVAL), "shot": self.shot("1366-swapped-approval-refused")},
            {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?rule#stream/inbox","wait": 1200, "probe": probe(RULE), "shot": self.shot("1366-swapped-rule-refused")},
        ]
        data = self.drive(steps, None)
        (base.OUT / "chromium-page-verifies-signature.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        for name, result in zip(("approval", "rule"), data["results"], strict=True):
            with self.subTest(flow=name):
                self.assertNotIn("error", result, result)
                self.assertIn(SIGNED_ELSE, result["toast"] or "", result)
                self.assertEqual((result["asked"], result["left"]), (0, True), result)
        self.assertIsNone(self.tool("decision_wait", {"id": self.decision, "timeout_seconds": 0})["structuredContent"]["choice"])
        self.assertEqual(self.tool("rule_request_wait", {"id": self.request, "timeout_seconds": 0})["structuredContent"]["status"], "pending")


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchReleaseVerifiesSignature(base.OrchestratorE2ECase):
    def test_chromium_refuses_a_release_whose_branch_moved_after_the_card_was_judged(self):
        self.pin()
        review = self.request("feat: judged", "")
        template = deck.probe(MATCH, ref=review).replace("@SIGNED_ELSE@", json.dumps(SIGNED_ELSE))
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?judged#tasks/match", "wait": 1500, "probe": template, "shot": self.shot("1366-swapped-branch-release-refused")}
        found = self.drive([step], None)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertIn(SIGNED_ELSE, found["toast"] or "", found)
        self.assertEqual((found["moved"], found["signed"], found["approved"]), (True, 0, 0), found)
        self.assertEqual(self.status(review), "pending")


if __name__ == "__main__":
    unittest.main()
