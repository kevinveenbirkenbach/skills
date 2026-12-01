"""Exercise requirement 150: the eye on a Match card hides it per browser by identity and hash."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MODULES = ("kanban-marks.js", "kanban.js", "github.js", "taskquery.js", "githubmatch.js", "view-store.js", "funnel.js")
NAMES = (
    "MATCH_KINDS", "MATCH_STAMPS", "MATCH_PAGE", "MATCH_TILE", "HIDDEN_CARDS", "HIDDEN_KEPT", "lapsedCard", "greyStamp", "MATCH_SHOWS", "SHOW_GROUPS", "SHOW_STATES",
    "showState", "SHARED_CARD_KEYS", "sharedShown", "shownCard", "matchWidget", "matchHidden", "veilsShown", "veiledKeys", "toggleVeil", "veilButton", "cardKey", "decisionOf", "showSplit", "showCounts",
    "matchFunnelItems", "hiddenWords",
)
PROBE = r"""
const vm = require("vm");
const sandbox = {
  STORE: {hiddenCards: "kvb-orchestrator.match-hidden-cards"},
  storage: {},
  draws: 0,
  out: {},
  matchView: {decisions: new Map(), dom: null, counts: null},
  taskView: {q: ""},
  taskQueryContext: () => ({me: "Operator", stale: () => false, running: () => false}),
  document: {getElementById: () => ({textContent: JSON.stringify({funnel: {widgets: {}}})})},
  setTimeout: () => 0,
  clearTimeout: () => null,
  named: (label, hint) => ({title: hint, "aria-label": label}),
  icon: (name) => ({icon: name}),
};
sandbox.h = (tag, attrs, ...children) => ({tag, attrs, children});
sandbox.stored = (key, fallback) => (Object.hasOwn(sandbox.storage, key) ? JSON.parse(sandbox.storage[key]) : fallback);
sandbox.keep = (key, value) => {
  sandbox.storage[key] = JSON.stringify(value);
  return true;
};
sandbox.drawMatch = () => {
  sandbox.draws += 1;
};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const card = (id, hash) => ({id, kind: "ask", title: id, hash, blocked: "", stale: false});
  const deck = [card("ask:1", "h1"), card("ask:2", "h2"), card("ask:3", "h3")];
  const deal = () => {
    const revealing = veilsShown();
    const split = showSplit(deck, matchHidden(), revealing ? null : veiledKeys());
    return {shown: split.shown.map((one) => one.id), hidden: split.hidden, words: hiddenWords(split.hidden)};
  };
  const list = () => JSON.parse(storage[STORE.hiddenCards] || "[]");
  out.start = deal();
  toggleVeil(deck[0]);
  out.hidden = {deal: deal(), stored: list(), draws};
  Funnel.flip(MATCH_PAGE, "show", HIDDEN_CARDS, true);
  out.revealed = {deal: deal(), switchOn: veilsShown(), count: Funnel.count([MATCH_PAGE])};
  const eye = veilButton(deck[0], veiledKeys().has(cardKey(deck[0])));
  const open = veilButton(deck[1], false);
  out.eyes = [[eye.attrs.class, eye.attrs["aria-pressed"], eye.attrs["aria-label"], eye.children[0].icon], [open.attrs["aria-pressed"], open.attrs["aria-label"], open.children[0].icon]];
  eye.attrs.on.click({stopPropagation: () => null});
  out.unhidden = {stored: list(), deal: deal(), draws};
  Funnel.flip(MATCH_PAGE, "show", HIDDEN_CARDS, false);
  toggleVeil(deck[1]);
  deck[1] = card("ask:2", "h2-new");
  out.changed = {deal: deal(), stored: list()};
  matchView.dom = {home: true};
  toggleVeil(deck[2]);
  out.tile = {deal: deal(), switchOn: veilsShown()};
  matchView.dom = null;
  matchView.counts = {[HIDDEN_CARDS]: 1};
  out.item = matchFunnelItems().filter((item) => item.id === HIDDEN_CARDS);
  storage[STORE.hiddenCards] = JSON.stringify(Array.from({length: HIDDEN_KEPT}, (_, index) => "old:" + index + "@h"));
  toggleVeil(deck[0]);
  out.capped = {length: list().length, first: list()[0], last: list()[list().length - 1]};
  storage[STORE.hiddenCards] = JSON.stringify({bad: true});
  out.malformed = [...veiledKeys()];
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def extracted(source: str) -> str:
    parts = []
    for name in NAMES:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: a snippet of page-match.js to replace once, for a negative control; empty for the template as it is.
        new: its replacement.

    Returns:
        What PROBE found over the eye of page-match.js.
    """
    source = (TEMPLATES / "page-match.js").read_text(encoding="utf-8")
    if old:
        if old not in source:
            raise AssertionError(f"page-match.js lost {old!r}")
        source = source.replace(old, new, 1)
    modules = "\n".join((TEMPLATES / name).read_text(encoding="utf-8") for name in MODULES)
    done = subprocess.run(["node", "-e", PROBE, f"{modules}\n{extracted(source)}"], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestHideSingleCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_an_eye_click_hides_the_card_and_the_head_count_grows_by_one(self):
        self.assertEqual(self.data["start"], {"shown": ["ask:1", "ask:2", "ask:3"], "hidden": 0, "words": "0 hidden"})
        self.assertEqual(self.data["hidden"], {"deal": {"shown": ["ask:2", "ask:3"], "hidden": 1, "words": "1 hidden"}, "stored": ["ask:1@h1"], "draws": 1})

    def test_the_show_hidden_cards_switch_brings_them_back_without_counting_as_a_filter(self):
        self.assertEqual(self.data["revealed"], {"deal": {"shown": ["ask:1", "ask:2", "ask:3"], "hidden": 0, "words": "0 hidden"}, "switchOn": True, "count": 0})

    def test_a_hidden_card_shows_a_crossed_eye_and_a_shown_one_an_open_eye(self):
        self.assertEqual(self.data["eyes"], [["match-veil", "true", "Unhide card", "bi-eye-slash"], ["false", "Hide card", "bi-eye"]])

    def test_the_crossed_eye_unhides_the_card(self):
        self.assertEqual(self.data["unhidden"], {"stored": [], "deal": {"shown": ["ask:1", "ask:2", "ask:3"], "hidden": 0, "words": "0 hidden"}, "draws": 2})

    def test_a_hidden_card_whose_hash_changes_shows_again(self):
        self.assertEqual(self.data["changed"], {"deal": {"shown": ["ask:1", "ask:2", "ask:3"], "hidden": 0, "words": "0 hidden"}, "stored": ["ask:2@h2"]})

    def test_the_home_tile_hides_by_eye_too_and_has_its_own_switch(self):
        self.assertEqual(self.data["tile"], {"deal": {"shown": ["ask:1", "ask:2"], "hidden": 1, "words": "1 hidden"}, "switchOn": False})

    def test_the_funnel_switch_counts_the_cards_hidden_by_eye(self):
        self.assertEqual(self.data["item"], [{"id": "hidden-cards", "label": "Show hidden cards", "group": "Cards", "count": 1, "switch": True, "fallback": False,
                                              "hint": "Show hidden cards: the cards hidden with their eye come back, marked with a crossed eye"}])

    def test_the_browser_keeps_the_newest_keys_and_ignores_a_malformed_list(self):
        self.assertEqual(self.data["capped"], {"length": 500, "first": "old:1@h", "last": "ask:1@h1"})
        self.assertEqual(self.data["malformed"], [])

    def test_negative_control_a_key_without_the_hash_keeps_a_changed_card_hidden(self):
        found = probed("const cardKey = (card) => `${card.id}@${card.hash}`;", "const cardKey = (card) => card.id;")
        self.assertEqual(found["changed"]["deal"]["shown"], ["ask:1", "ask:3"])


if __name__ == "__main__":
    unittest.main()
