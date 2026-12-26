from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
INBOX = HUB / "templates" / "page-inbox.js"
NOTICE = "already done or removed elsewhere"
FUNCTIONS = ("handedBack", "handBack", "leaveDeck", "signPairs", "releaseMatch")
CONSTANTS = ("UNOPENED_WHY", "HELD_WHY", "RELEASE_OFFLINE", "HANDED_HOLD_MS", "HANDED_KEPT", "cardKey", "operatorsWhy", "backlogWhy", "cardContext", "rowTitle")
PROBE = r"""
const vm = require("vm");
const store = {};
const log = {};
const sandbox = {
  STORE: {handed: "handed", dropped: "dropped"}, OPEN_WORDS: "Open every file before Grant", REVEAL_WORDS: "Reveal masked code before Grant", SIGNED_ELSE: "The hub asked to sign something else.",
  stored: (key, fallback) => (key in store ? JSON.parse(store[key]) : fallback), keep: (key, value) => { store[key] = JSON.stringify(value); },
  state: {inbox: []}, ui: {offline: false}, refusedIds: new Map(), settledIds: new Set(), matchView: null, onLoad: () => null, onSubmit: () => null,
  decided: (cards) => cards.map((card) => [card, sandbox.matchView.decisions.get(card.id)]).filter(([, decision]) => decision),
  releasePlan: (picked) => ({skipped: [], lone: [], rest: picked, dismissals: [], gone: [], held: [], bad: []}),
  matchEntry: (card) => ({kind: "review", id: card.ref, verb: "approve"}),
  judgedCards: () => ({}),
  inboxSigned: async (entries) => {
    log.judged.push(entries[0].id);
    return sandbox.state.inbox.some((item) => item.id === entries[0].id) ? {entries, items: [], diffs: []} : {gone: true};
  },
  rejectSigned: async (messages) => { log.rejects.push(messages.map((message) => message.text)); return true; },
  submit: async (entries) => { log.submits.push(entries.map((entry) => entry.id)); sandbox.onSubmit(entries); return true; },
  load: async () => { log.loads += 1; sandbox.onLoad(); },
  toast: (title, lines) => { log.toasts.push([title, lines]); },
  notice: (spec) => { log.toasts.push([spec.title, []]); },
  settleRelease: async (done) => { log.released.push(...done.map(([one]) => one.id)); }, toFront: () => null, drawMatch: () => null, leftOutList: () => [], handOwners: () => [], decisionWords: (count) => `${count} decisions`, unreleasable: () => "",
};
const [definitions, notice] = [process.argv[1], process.argv[2]];
sandbox.GONE_NOTICE = notice;
vm.runInNewContext(definitions, sandbox);
const card = {id: "review:x", ref: "x", hash: "h1", title: "fix x", agent: "Store", kind: "commit"};
async function scenario(onLoad, inbox = []) {
  Object.assign(log, {judged: [], rejects: [], submits: [], toasts: [], released: [], loads: 0});
  sandbox.state.inbox = inbox;
  sandbox.ui.offline = false;
  sandbox.onLoad = onLoad;
  sandbox.matchView = {cards: [card], order: [card.id], decisions: new Map([[card.id, {verdict: "accept", card}]]), backlog: [], history: [], releasing: false, released: new Map()};
  await vm.runInNewContext("releaseMatch", sandbox)(sandbox.matchView.cards);
  const view = sandbox.matchView;
  return {...log, cards: view.cards.map((one) => one.id), order: [...view.order], decisions: [...view.decisions.keys()], releasing: view.releasing, dropped: store.dropped ? JSON.parse(store.dropped) : []};
}
(async () => {
  const out = {};
  out.fresh = await scenario(() => null, [{id: card.ref}]);
  out.listed = await scenario(() => { sandbox.state.inbox = [{id: card.ref}]; });
  out.gone = await scenario(() => null);
  sandbox.onSubmit = (entries) => sandbox.settledIds.add(entries[0].id);
  out.settled = await scenario(() => null, [{id: card.ref}]);
  sandbox.onSubmit = () => null;
  out.offline = await scenario(() => { sandbox.ui.offline = true; });
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error && error.stack || error); process.exit(1); });
"""


def definition(source: str, name: str, constant: bool) -> str:
    """Args:
        source: the text of page-match.js.
        name: a top-level constant or function of it.
        constant: whether name is a constant.

    Returns:
        Its definition, a constant rewritten as var; "" when the source has none.
    """
    pattern = rf"^  const {name} = (?:[^\n]*{{\n.*?^  }};|[^\n]*\[\n.*?;|[^\n]*;)$" if constant else rf"^  (?:async )?function {name}\(.*?^  }}$"
    found = re.search(pattern, source, re.MULTILINE | re.DOTALL)
    return "" if found is None else found.group(0).replace("  const ", "var ", 1)


def probed(source: str, notice: str) -> dict:
    """Args:
        source: the text of page-match.js, real or mutated.
        notice: GONE_NOTICE as page-inbox.js defines it.

    Returns:
        What PROBE found for a card listed after the release's load, one still missing, and a failed load.
    """
    parts = [definition(source, name, True) for name in CONSTANTS] + [definition(source, name, False) for name in FUNCTIONS]
    done = subprocess.run(["node", "-e", PROBE, "\n".join(parts), notice], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestReleaseGone(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MATCH.read_text(encoding="utf-8")
        cls.notice = re.search(r'^  const GONE_NOTICE = "([^"]*)";$', INBOX.read_text(encoding="utf-8"), re.MULTILINE).group(1)
        cls.data = probed(cls.source, cls.notice)

    def test_the_notice_is_the_inbox_one(self):
        self.assertEqual(self.notice, NOTICE)

    def test_a_card_the_state_already_lists_is_signed_without_an_extra_load(self):
        found = self.data["fresh"]
        self.assertEqual((found["loads"], found["judged"], found["submits"], found["rejects"]), (0, ["x"], [["x"]], []), found)

    def test_a_card_newer_than_the_last_poll_is_signed_after_the_release_reads_the_state(self):
        found = self.data["listed"]
        self.assertEqual((found["loads"], found["judged"], found["submits"], found["rejects"]), (1, ["x", "x"], [["x"]], []), found)
        self.assertFalse(found["releasing"], found)

    def test_a_card_still_missing_after_the_load_leaves_the_deck_with_one_notice_and_no_call(self):
        found = self.data["gone"]
        self.assertEqual((found["loads"], found["submits"], found["rejects"]), (1, [], []), found)
        self.assertEqual((found["cards"], found["order"], found["decisions"], found["dropped"]), ([], [], [], []), found)
        self.assertEqual(found["toasts"], [[f"Release: 1 {NOTICE}", ["fix x"]]], found)

    def test_a_card_answered_elsewhere_leaves_the_deck_and_goes_back_to_no_agent(self):
        found = self.data["settled"]
        self.assertEqual((found["submits"], found["released"], found["rejects"]), ([["x"]], [], []), found)
        self.assertEqual((found["cards"], found["decisions"], found["releasing"]), ([], [], False), found)
        self.assertEqual(self.data["fresh"]["released"], ["review:x"], self.data["fresh"])

    def test_a_failed_load_refuses_the_release_and_changes_nothing(self):
        found = self.data["offline"]
        self.assertEqual((found["loads"], found["judged"], found["submits"], found["rejects"]), (1, ["x"], [], []), found)
        self.assertEqual((found["cards"], found["decisions"], found["releasing"]), (["review:x"], ["review:x"], False), found)
        self.assertEqual([title for title, _ in found["toasts"]], ["Release: not signed"], found)

    def test_negative_control_without_the_load_a_card_newer_than_the_poll_is_not_signed(self):
        mutated = self.source.replace("      await load();\n", "", 1)
        self.assertNotEqual(mutated, self.source)
        self.assertEqual(probed(mutated, self.notice)["listed"]["submits"], [])


if __name__ == "__main__":
    unittest.main()
