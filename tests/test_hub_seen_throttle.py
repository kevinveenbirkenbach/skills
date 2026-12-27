from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

SEEN = HUB / "templates" / "page-seen.js"
OPENED = HUB / "templates" / "page-opened.js"
PICKS = ((SEEN, ("HUB_HASH", "MARKS_ROUTE", "MARKS_ASK", "SEEN_FLUSH_MS", "cardMarks", "seenSync", "seenFlush", "marksAsk", "verdictsBack")), (OPENED, ("seenStore", "seenAsk")))
SCHEDULE = "    const asked = cardMarks.asked.has(cardKey(card));\n    if (!matchView.seenTimer && (matchView.seenPending.size || !asked)) {\n      matchView.seenTimer = window.setTimeout(seenFlush, asked ? SEEN_FLUSH_MS : 0);\n    }\n"
ASK = "cardMarks.asked.has(key) ? [] : MatchSeen.allOf(card)"
PROBE = r"""
const vm = require("vm");
const MatchSeen = require(process.argv[2]);
const timers = new Map();
const sent = [];
let next = 0;
const sandbox = {
  MatchSeen, OPENED_ROUTE: "/api/match/opened", seenPaint: () => null, openedFrom: () => null, matchOpenKey: (card) => card.id,
  cardKey: (card) => `${card.id}@${card.hash}`, judgedOf: () => new Map(), focusedOn: () => false, toast: () => null, fail: () => [],
  window: {setTimeout: (fn, ms) => { next += 1; timers.set(next, [fn, ms]); return next; }, clearTimeout: (id) => timers.delete(id)},
  matchView: {seenHunks: new Set(), seenPending: new Set(), seenCard: null, seenTimer: 0},
  sendJson: async (route, body) => {
    sent.push([route, body]);
    return {ok: true, status: 200, data: route === sandbox.MARKS_ROUTE ? {seen: [], verdicts: {}} : {seen: [], kept: true}};
  },
};
vm.runInNewContext(process.argv[1], sandbox);
const hash = (letter) => letter.repeat(64);
const card = {id: "review:1", hash: "d1", files: [{path: "a.py"}, {path: "b.py"}, {path: "c.py"}], hunks: {"a.py": [hash("a")], "b.py": [hash("b")], "c.py": [hash("c")]}};
const other = {id: "review:2", hash: "d2", files: [{path: "d.py"}], hunks: {"d.py": [hash("d")]}};
const delays = () => [...timers.values()].map(([, ms]) => ms);
const settle = () => new Promise((resolve) => setImmediate(resolve));
const flush = async () => {
  const [id, [fn]] = timers.entries().next().value;
  timers.delete(id);
  await fn();
};
const marks = () => sent.filter(([route]) => route === sandbox.MARKS_ROUTE).map(([, body]) => [body.card, body.record.length, body.ask.length]);
(async () => {
  const out = {};
  sandbox.seenSync(card, []);
  sandbox.seenSync(card, card.hunks["a.py"]);
  out.first = delays();
  await flush();
  ["b.py", "c.py", "a.py"].forEach((path) => sandbox.seenSync(card, card.hunks[path]));
  out.later = delays();
  await flush();
  sandbox.seenSync(card, card.hunks["a.py"]);
  out.idle = delays();
  sandbox.seenSync({...card, hash: "d9"}, []);
  out.changed = delays();
  await flush();
  sandbox.matchView.seenPending.add(hash("e"));
  sandbox.matchView.seenTimer = sandbox.window.setTimeout(() => null, 1000);
  sandbox.seenSync(other, []);
  await settle();
  out.switched = delays();
  out.marks = marks();
  console.log(JSON.stringify(out));
})();
"""


def throttled(changes: tuple[tuple[str, str], ...] = ()) -> dict:
    """Args:
        changes: (old, new) replacements applied once to page-seen.js, a negative control; empty for the file as it is.

    Returns:
        The flush delays the page set while it walked one card, and every marks write as [card, records, asks].
    """
    parts = []
    for path, names in PICKS:
        text = path.read_text(encoding="utf-8")
        if path == SEEN:
            for old, new in changes:
                if old not in text:
                    raise AssertionError(f"page-seen.js lost {old!r}")
                text = text.replace(old, new, 1)
        for name in names:
            found = re.search(rf"^  const {name} = [^\n]*;$", text, re.MULTILINE) or re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", text, re.MULTILINE | re.DOTALL)
            if found is None:
                raise AssertionError(f"{path.name} lost {name}")
            parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    done = subprocess.run(["node", "-e", PROBE, "\n".join(parts), str(HUB / "templates" / "matchseen.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSeenThrottle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = throttled()

    def test_a_card_never_asked_flushes_right_after_the_draw(self):
        self.assertEqual(self.data["first"], [0])

    def test_later_hunks_of_the_card_share_one_flush_per_interval(self):
        self.assertEqual(self.data["later"], [1000])

    def test_hunks_already_kept_schedule_no_flush(self):
        self.assertEqual(self.data["idle"], [])

    def test_a_card_whose_diff_changed_is_asked_again_at_once(self):
        self.assertEqual(self.data["changed"], [0])

    def test_hashes_waiting_for_the_last_card_go_at_once_when_the_card_changes(self):
        self.assertEqual(self.data["switched"], [0])
        self.assertEqual(self.data["marks"][-1], ["review:1", 1, 0])

    def test_only_the_first_flush_of_a_card_asks_for_all_its_hunks(self):
        self.assertEqual(self.data["marks"], [["review:1", 1, 3], ["review:1", 2, 0], ["review:1", 0, 3], ["review:1", 1, 0]])

    def test_negative_control_a_flush_per_seen_hunk_fires_without_waiting(self):
        found = throttled(((SCHEDULE, "    matchView.seenTimer = matchView.seenTimer || window.setTimeout(seenFlush, 0);\n"),))
        self.assertEqual((found["later"], found["idle"]), ([0], [0]))

    def test_negative_control_every_flush_asking_the_whole_card_resends_its_hunks(self):
        found = throttled(((ASK, "MatchSeen.allOf(card)"),))
        self.assertEqual(found["marks"][1], ["review:1", 2, 3])


if __name__ == "__main__":
    unittest.main()
