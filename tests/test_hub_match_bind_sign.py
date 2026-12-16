from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

MATCH_BIND = HUB / "templates" / "matchbind.js"
SHOWN = [{"agent": "Main 2.0", "fingerprint": "AA AA"}, {"agent": "Stage 2.0", "fingerprint": "BB BB"}]
ROGUE = {"agent": "Stage 3.0", "fingerprint": "CC CC"}
PROBE = r"""
const fs = require("fs");
const [path, shown, served, mode] = [process.argv[1], JSON.parse(process.argv[2]), JSON.parse(process.argv[3]), process.argv[4]];
const seen = {signed: [], toasts: [], fetched: 0, threw: false};
const matchFeed = {served: {bindings: shown}};
const principalSigned = async (...args) => {
  seen.signed.push({bindings: args[2].bindings, label: args[4]});
  if (mode === "throw") {
    throw new Error("passkey failed");
  }
  return true;
};
const toast = (title) => seen.toasts.push(title);
const fetchMatch = () => { seen.fetched += 1; };
const drawMatch = () => null;
const matchView = {epoch: 0, cards: []};
const api = new Function("matchFeed", "principalSigned", "toast", "fetchMatch", "drawMatch", "matchView", "h", "sendJson", "fail",
  `${fs.readFileSync(path, "utf8")}\nreturn {bindCards, signBinds, bindView};`)(matchFeed, principalSigned, toast, fetchMatch, drawMatch, matchView, null, null, null);
(async () => {
  const cards = api.bindCards(shown);
  matchFeed.served.bindings = served;
  try {
    await api.signBinds(cards[0]);
  } catch {
    seen.threw = true;
  }
  console.log(JSON.stringify({...seen, busy: api.bindView.busy, signs: cards.map((card) => card.signs)}));
})();
"""


def accepted(served: list[dict], mode: str = "") -> dict:
    """Args:
        served: the bindings /api/match lists when Accept is clicked; the cards were drawn from SHOWN.
        mode: "throw" makes the passkey call throw.

    Returns:
        What the stubs saw: signed calls, toasts, fetches, whether signBinds threw, bindView.busy after, each card's signs.
    """
    done = subprocess.run(["node", "-e", PROBE, str(MATCH_BIND), json.dumps(SHOWN), json.dumps(served), mode], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchBindSign(unittest.TestCase):
    def test_every_bind_card_carries_the_whole_list_it_was_drawn_with(self):
        self.assertEqual(accepted(SHOWN)["signs"], [SHOWN, SHOWN])

    def test_accept_signs_exactly_the_sessions_the_card_listed_and_names_their_keys_in_the_prompt(self):
        found = accepted(SHOWN)
        self.assertEqual([call["bindings"] for call in found["signed"]], [SHOWN])
        self.assertTrue(all(row["fingerprint"] in found["signed"][0]["label"] for row in SHOWN), found)

    def test_a_session_that_joined_after_the_draw_makes_accept_sign_nothing(self):
        found = accepted([*SHOWN, ROGUE])
        self.assertEqual((found["signed"], found["toasts"], found["fetched"] > 0), ([], ["Waiting sessions changed"], True), found)

    def test_a_failing_passkey_call_frees_the_next_accept(self):
        found = accepted(SHOWN, "throw")
        self.assertEqual((found["threw"], found["busy"]), (True, False), found)


if __name__ == "__main__":
    unittest.main()
