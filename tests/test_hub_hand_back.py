from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
FEED = HUB / "templates" / "page-match-feed.js"
FUNCTIONS = ("handedBack", "handBack")
CONSTANTS = ("UNOPENED_WHY", "HELD_WHY", "HANDED_HOLD_MS", "HANDED_KEPT", "cardKey", "storeKey", "operatorsWhy", "awaitingAgent", "cardContext")
PROBE = r"""
const vm = require("vm");
const store = {};
const sandbox = {
  STORE: {handed: "handed"}, OPEN_WORDS: "Open every file before Grant", REVEAL_WORDS: "Reveal masked code before Grant",
  stored: (key, fallback) => (key in store ? JSON.parse(store[key]) : fallback), keep: (key, value) => { store[key] = JSON.stringify(value); },
  calls: [], signs: true, rejectSigned: async (messages) => { sandbox.calls.push(messages); return sandbox.signs; },
  matchView: {decisions: new Map([["review:a", {}], ["operator:r", {}], ["review:z", {}]]), cards: [], order: []}, drawMatch: () => null,
};
vm.runInNewContext(process.argv[1], sandbox);
const run = (source) => vm.runInNewContext(source, sandbox);
(async () => {
  const cards = [{id: "review:a", hash: "h1", agent: "Store"}, {id: "operator:r", hash: "h2", agent: "Store"}, {id: "review:z", hash: "h3", agent: "Cosmos"}];
  sandbox.matchView.cards = cards.slice();
  sandbox.matchView.order = cards.map((card) => card.id);
  const agents = new Map(cards.map((card) => [card.id, card.agent]));
  const byId = new Map(cards.map((card) => [card.id, card]));
  const out = {};
  out.yours = ["open its files first (2 files never opened): a", "Reveal masked code before Grant (2 masked blocks to reveal): a", "red gate: accept its risk first (Shift+D)", "Open every file before Grant (1 not opened yet)", "not possible now: Failed: exit 1", "holds a blocker comment"].map((reason) => run("operatorsWhy")(reason));
  sandbox.signs = false;
  out.refused = [...await run("handBack")([["review:a", ["fix a", "holds a blocker comment"]]], agents, byId)];
  out.refusedStore = Object.keys(run("handedBack()"));
  sandbox.signs = true;
  const gone = await run("handBack")([["review:a", ["fix a", "holds a blocker comment"]], ["operator:r", ["row", "not possible now: Failed: exit 1"]], ["review:z", ["fix z", "ships no diff to sign"]]], agents, byId);
  out.gone = [...gone];
  out.calls = sandbox.calls.slice(1).map((messages) => messages.map((message) => [message.to, message.class, message.text]));
  out.stamped = Object.keys(run("handedBack()")).sort();
  out.left = [sandbox.matchView.cards.length, sandbox.matchView.order.length, [...sandbox.matchView.decisions.keys()]];
  const now = Date.now();
  const back = (card) => run("handedBack()")[run("storeKey")(card)] || null;
  out.awaiting = [
    run("awaitingAgent")(back({id: "review:a", hash: "h1"}), now),
    run("awaitingAgent")(back({id: "review:a", hash: "new"}), now),
    run("awaitingAgent")(back({id: "review:a", hash: "h1"}), now + run("HANDED_HOLD_MS") + 1),
  ];
  console.log(JSON.stringify(out));
})();
"""


def probed(source: str) -> dict:
    """Args:
        source: the text of page-match.js, real or mutated.

    Returns:
        What PROBE found.
    """
    parts = [re.search(rf"^  const {name} = (?:[^\n]*{{\n.*?^  }};|[^\n]*\[\n.*?;|[^\n]*;)$", source, re.MULTILINE | re.DOTALL).group(0).replace("  const ", "var ", 1) for name in CONSTANTS]
    parts += [re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL).group(0) for name in FUNCTIONS]
    done = subprocess.run(["node", "-e", PROBE, "\n".join(parts)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestHandBack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MATCH.read_text(encoding="utf-8") + FEED.read_text(encoding="utf-8")
        cls.data = probed(cls.source)

    def test_opening_revealing_and_accepting_risk_stay_with_the_operator_the_rest_goes_back(self):
        self.assertEqual(self.data["yours"], [True, True, True, True, False, False])

    def test_a_refused_signature_stamps_nothing(self):
        self.assertEqual((self.data["refused"], self.data["refusedStore"]), ([], []))

    def test_one_call_per_agent_names_each_of_its_cards_and_reasons(self):
        self.assertEqual(self.data["calls"], [[
            ["Store", "call", "Handed back at the release (2): fix each and send a new version; the card returns to the operator then.\n- fix a: holds a blocker comment\n  - card: review:a\n  - agent: Store\n  - tree: h1\n- row: not possible now: Failed: exit 1\n  - card: operator:r\n  - agent: Store\n  - tree: h2"],
            ["Cosmos", "call", "Handed back at the release (1): fix each and send a new version; the card returns to the operator then.\n- fix z: ships no diff to sign\n  - card: review:z\n  - agent: Cosmos\n  - tree: h3"],
        ]])

    def test_handed_cards_are_stamped_in_their_version_and_leave_deck_and_release(self):
        self.assertEqual(self.data["gone"], ["review:a", "operator:r", "review:z"])
        self.assertEqual(self.data["stamped"], ["operator:r@h2@", "review:a@h1@", "review:z@h3@"])
        self.assertEqual(self.data["left"], [0, 0, []])

    def test_a_new_version_or_the_end_of_the_hold_brings_the_card_back(self):
        self.assertEqual(self.data["awaiting"], [True, False, False])

    def test_negative_control_without_the_hold_end_a_silent_agent_hides_the_card_for_good(self):
        mutated = self.source.replace("const awaitingAgent = (handed, now) => Boolean(handed) && now - handed.at < HANDED_HOLD_MS;", "const awaitingAgent = (handed) => Boolean(handed);", 1)
        self.assertNotEqual(mutated, self.source)
        self.assertEqual(probed(mutated)["awaiting"], [True, False, True])


if __name__ == "__main__":
    unittest.main()
