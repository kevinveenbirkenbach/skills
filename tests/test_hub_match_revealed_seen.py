from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
A = "a" * 64
B = "b" * 64
C = "c" * 64
PICKS = {
    "page-seen.js": ("HUB_HASH", "REVEALED_SEEN", "revealedPatch", "matchSeenView", "patchShown", "seenSync", "seenFlush", "focusSeen"),
    "page-match.js": ("matchOpenKey", "fileHunks", "unseenOf"),
    "page-prdiffs.js": ("prUnshown", "prWaiting"),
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
  sendJson: async (route, body) => { sent.push(body); return {ok: true, data: {seen: [], kept: true}}; },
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
  out.sent = sent;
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

    def test_negative_control_the_masked_hashes_count_a_revealed_file_seen_before_its_clear_text_was_drawn(self):
        found = probed({"page-match.js": ("MatchSeen.blocking(matchSeenView(card), matchView.seenHunks)", "MatchSeen.blocking(card, matchView.seenHunks)")})
        self.assertEqual(found["revealed"], [])

    def test_negative_control_an_unfiltered_write_sends_the_fingerprint_of_the_clear_text(self):
        found = probed({"page-seen.js": ("[...matchView.seenPending].filter((hash) => HUB_HASH.test(hash))", "[...matchView.seenPending]")})
        self.assertEqual(found["sent"][-1]["record"], ["revealed\nreview:7@d7\na.py", C])


if __name__ == "__main__":
    unittest.main()
