from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB
from kvb_orchestrator import seen
from kvb_orchestrator.errors import ToolError

TEMPLATES = HUB / "templates"
A = "a" * 64
B = "b" * 64
C = "c" * 64
PICKS = {
    "page-seen.js": ("HUB_HASH", "MARKS_ROUTE", "MARKS_ASK", "REVEALED_SEEN", "SEEN_FLUSH_MS", "cardMarks", "revealedPatch", "matchSeenView", "patchShown", "seenSync", "seenFlush", "marksAsk", "verdictsBack", "focusSeen"),
    "page-match.js": ("matchOpenKey", "fileHunks", "unseenOf"),
    "page-prdiffs.js": ("prUnshown", "prMute", "prWaiting"),
    "page-opened.js": ("seenStore", "seenAsk"),
}
PROBE = r"""
const vm = require("vm");
const timers = [];
const sent = [];
const sandbox = {
  MatchSeen: require(process.argv[2]), diffView: {revealed: new Map()}, OPENED_ROUTE: "/api/opened",
  matchView: {seenHunks: new Set([process.argv[3], process.argv[4]]), seenPending: new Set(), seenTimer: 0, seenCard: null, focus: {key: "review:7@d7", page: 0, steps: []}},
  window: {setTimeout: (fn) => timers.push(fn)}, seenPaint: () => null, markOpened: () => null, openedFrom: () => null, matchFold: () => ({mode: "open"}), diffShown: () => true,
  sendJson: async (route, body) => { sent.push([route, body]); return {ok: true, data: {seen: [], kept: true, verdicts: {}}}; },
  cardKey: (card) => card.id, judgedOf: () => new Map(), focusedOn: () => false,
  toasts: [], fail: (result) => [`${result.status} ${result.text}`], toast: (title, lines, ok) => sandbox.toasts.push([title, lines, ok]),
};
vm.runInNewContext(process.argv[1], sandbox);
sandbox.card = {id: "review:7", kind: "commit", diff_sha256: "d7", files: [{path: "a.py"}, {path: "b.py"}], hunks: {"a.py": [process.argv[3]], "b.py": [process.argv[4]]}};
const unseen = () => vm.runInNewContext("unseenOf(card).map((file) => file.path)", sandbox);
(async () => {
  const out = {before: unseen()};
  sandbox.diffView.revealed.set("review:7@d7", new Map([["a.py", "@@ -1 +1 @@\n-x\n+clear"]]));
  out.revealed = unseen();
  vm.runInNewContext("focusSeen(card)", sandbox);
  vm.runInNewContext(`seenSync(card, [${JSON.stringify(process.argv[5])}])`, sandbox);
  out.drawn = unseen();
  await timers[0]();
  out.sent = sent.filter(([route]) => route === sandbox.OPENED_ROUTE).map(([, body]) => body);
  out.marked = sent.filter(([route]) => route === sandbox.MARKS_ROUTE).map(([, body]) => body);
  sandbox.many = Array.from({length: 12001}, (_, index) => index.toString(16).padStart(64, "0"));
  sent.length = 0;
  out.big = await vm.runInNewContext("marksAsk(card, many, 'fine', many)", sandbox);
  out.parts = sent.map(([, body]) => body);
  const answer = sandbox.sendJson;
  sandbox.sendJson = async (route, body) => (body.ask[0] === sandbox.many[5000] ? {ok: false, status: 400, text: "record must list at most 5000", data: null} : answer(route, body));
  out.failed = [await vm.runInNewContext("marksAsk(card, many, 'fine', many)", sandbox), sandbox.toasts];
  console.log(JSON.stringify(out));
})();
"""


def picked(name: str, text: str) -> str:
    """Args:
        name: a template of PICKS.
        text: its source, real or mutated.

    Returns:
        Its picked constants and functions, each const turned var so the probe reaches them.
    """
    parts = []
    for symbol in PICKS[name]:
        found = re.search(rf"^  const {symbol} = [^\n]*;$", text, re.MULTILINE) or re.search(rf"^  (?:async )?function {symbol}\(.*?^  }}$", text, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} lost {symbol}")
        parts.append(found.group(0).replace(f"const {symbol} = ", f"var {symbol} = "))
    return "\n".join(parts)


def probed(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: per template an (old, new) replacement applied once, a negative control; None for the templates as they
            are.

    Returns:
        The unseen files of a card whose two files were seen, once its first file was revealed, once that page was drawn,
        and what the page sent to a hub that keeps marks after the draw.
    """
    sources = []
    for name in PICKS:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        old, new = (changes or {}).get(name, ("", ""))
        if old:
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        sources.append(picked(name, text))
    done = subprocess.run(["node", "-e", PROBE, "\n".join(sources), str(TEMPLATES / "matchseen.js"), A, B, C], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestRevealedSeen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_revealed_file_is_unseen_until_its_page_was_drawn(self):
        self.assertEqual((self.data["before"], self.data["revealed"], self.data["drawn"]), ([], ["a.py"], []))

    def test_the_hub_hears_the_new_hash_and_asks_for_the_cards_hashes_but_never_hears_the_reveal(self):
        self.assertEqual(self.data["sent"], [{"record": [], "ask": [A, B]}, {"record": [C], "ask": [A, B]}])
        self.assertEqual(self.data["marked"], [{"card": "review:7", "record": [C], "verdict": "seen", "ask": [A, B]}])

    def test_marks_past_the_hubs_limit_go_in_parts_the_hub_takes_and_their_answers_join(self):
        self.assertEqual([[len(body["record"]), len(body["ask"])] for body in self.data["parts"]], [[5000, 5000], [5000, 5000], [2001, 2001]])
        for body in self.data["parts"]:
            seen.checked(record=body["record"], ask=body["ask"])
        self.assertEqual(self.data["big"], {"seen": [], "verdicts": {}})

    def test_negative_control_unparted_marks_are_refused_by_the_hub(self):
        found = probed({"page-seen.js": ("list.slice(index * MARKS_ASK, (index + 1) * MARKS_ASK)", "list")})
        with self.assertRaises(ToolError):
            seen.checked(record=found["parts"][0]["record"], ask=found["parts"][0]["ask"])

    def test_a_refused_part_answers_no_marks_and_says_why(self):
        self.assertEqual(self.data["failed"], [None, [["Review marks not kept", ["400 record must list at most 5000"], False]]])

    def test_negative_control_a_refused_part_dropped_without_a_word(self):
        found = probed({"page-seen.js": ('        toast("Review marks not kept", fail(failed), false);\n', "")})
        self.assertEqual(found["failed"], [None, []])

    def test_negative_control_the_masked_hashes_count_a_revealed_file_seen_before_its_clear_text_was_drawn(self):
        found = probed({"page-match.js": ("MatchSeen.blocking(matchSeenView(card), matchView.seenHunks)", "MatchSeen.blocking(card, matchView.seenHunks)")})
        self.assertEqual(found["revealed"], [])

    def test_negative_control_an_unfiltered_write_sends_the_fingerprint_of_the_clear_text(self):
        found = probed({"page-seen.js": ("[...matchView.seenPending].filter((hash) => HUB_HASH.test(hash))", "[...matchView.seenPending]")})
        self.assertEqual(found["sent"][-1]["record"], ["revealed\nreview:7@d7\na.py", C])


if __name__ == "__main__":
    unittest.main()
