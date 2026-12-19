from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
NAMES = (
    "MATCH_TIMEOUT", "DROP_KEEP_MS", "HANDED_HOLD_MS", "fetchMatch", "noteArrivals", "listedKey", "textless", "withText", "deckCard", "listedCards", "cardKey", "storeKey",
    "droppedKeys", "backlogWhy", "handedBack", "awaitingAgent", "matchCycle", "reachWords", "paintReach", "drawMatch",
    "bareFiles", "matchDiff", "BUILD_FAILED", "brokenCard", "withUnshown", "bindRow", "bindKey", "signsAlone", "bindCards",
)
BIND_LEADS = "const cards = [...bindCards(matchFeed.served.bindings), ...(await listedCards(matchFeed.served.cards, epoch))];"
NO_BINDS = "const cards = await listedCards(matchFeed.served.cards, epoch);"
ALL_SETTLED = """    const settled = await Promise.allSettled(kept.map((card) => deckCard(card, dropped, handed, now)));
    const cards = settled.map((one, index) => (one.status === "fulfilled" ? one.value : brokenCard(kept[index], one.reason)));"""
ALL_OR_NOTHING = "    const cards = await Promise.all(kept.map((card) => deckCard(card, dropped, handed, now)));"
DAY_MS = 24 * 60 * 60 * 1000
PROBE = r"""
const vm = require("vm");
const timers = [];
const sandbox = {
  AbortController, TypeError, console, STORE: {dropped: "dropped", handed: "handed"}, storage: {}, swaps: [], sent: [], answers: [], refreshes: 0, now: 1e12,
  matchView: {cards: null, loading: false, epoch: 0, fetched: 0, backlog: [], timer: null, turn: 0, dom: {stack: {isConnected: true}, reach: {hidden: true, textContent: ""}}},
  matchFeed: {served: null, etag: "", unreachable: 0, diffs: new Map(), loads: new Set(), failed: new Map(), ids: null}, settings: {match: {refresh: 5}},
  document: {hidden: false, querySelectorAll: () => []}, clock: {format: (date) => `${date.getTime()}`}, matchShown: () => false, matchRefresh: () => 5,
  prJoined: (card) => card, unshownOf: () => [], unshownWords: () => "", placeOf: () => "", signedSeen: async () => ({hunks: {}, whole: new Set()}), h: (tag, attrs, ...children) => ({tag, children}),
  emptyState: (title, text) => ({tag: "empty", children: [title, text]}), fadeSwap: (box, nodes) => sandbox.swaps.push(nodes),
  ProgressStamp: {kept: (cards) => cards, next: () => null}, progressSeen: new Map(), fadeDone: () => null,
};
sandbox.window = sandbox;
sandbox.setTimeout = (run, ms) => timers.push({run, ms});
sandbox.clearTimeout = () => null;
sandbox.Date = class extends Date {
  static now() {
    return sandbox.now;
  }
};
sandbox.stored = (key, fallback) => (Object.hasOwn(sandbox.storage, key) ? JSON.parse(sandbox.storage[key]) : fallback);
sandbox.refresh = () => { sandbox.refreshes += 1; };
sandbox.fetch = (url, options) => {
  sandbox.sent.push([url, {...(options.headers || {})}]);
  const next = sandbox.answers.shift();
  if (next === "hang") {
    return new Promise((resolve, reject) => options.signal.addEventListener("abort", () => reject(new Error("aborted"))));
  }
  if (next === "reject") {
    return Promise.reject(new TypeError("Failed to fetch"));
  }
  const [status, body, tag] = next;
  return Promise.resolve({status, ok: status === 200, headers: {get: () => tag}, json: async () => body});
};
const words = (item) => (typeof item === "string" ? [item] : item && typeof item === "object" ? (item.children || []).flatMap(words) : []);
const flush = () => new Promise((resolve) => setImmediate(resolve));
vm.runInNewContext(require("fs").readFileSync(0, "utf8"), sandbox);
(async () => {
  const card = (id, extra) => ({id, ref: id, kind: "commit", title: id, hash: "h-" + id, created_ts: 100, blocked: "", stale: false, files: [{path: "a.py", patch: "@@"}], diff_sha256: "d", ...extra});
  const out = {};
  const drawReal = sandbox.drawMatch;

  sandbox.answers.push("reject");
  await sandbox.fetchMatch();
  out.fresh = {cards: sandbox.matchView.cards, swapped: sandbox.swaps.flat().flatMap(words), reach: {...sandbox.matchView.dom.reach}, armed: timers.filter((timer) => timer.run === sandbox.fetchMatch).length};

  sandbox.drawMatch = () => null;
  const kept = [{id: "kept"}];
  sandbox.matchView.cards = kept;
  sandbox.answers.push("reject");
  await sandbox.fetchMatch();
  out.kept = {same: sandbox.matchView.cards === kept, unreachable: sandbox.matchFeed.unreachable};

  timers.length = 0;
  sandbox.answers.push("hang");
  const hung = sandbox.fetchMatch();
  await flush();
  out.hung = {loading: sandbox.matchView.loading, timeouts: timers.map((timer) => timer.ms)};
  timers.filter((timer) => timer.ms === sandbox.MATCH_TIMEOUT).forEach((timer) => timer.run());
  await Promise.race([hung, new Promise((resolve) => setTimeout(resolve, 200))]);
  out.hung.after = {loading: sandbox.matchView.loading, rearmed: timers.some((timer) => timer.run === sandbox.fetchMatch)};

  sandbox.now += 1000;
  sandbox.storage.dropped = JSON.stringify([{key: "review:old@h-review:old@100", at: sandbox.now - 8 * @DAY@}, {key: "review:young@h-review:young@100", at: sandbox.now - @DAY@}, {key: "review:again@h-review:again@50", at: sandbox.now - @DAY@}, "review:legacy@h-review:legacy@100"]);
  sandbox.storage.handed = JSON.stringify({"review:back@h-review:back@100": {agent: "Skills", at: sandbox.now - 1000, reason: "fix it"}});
  sandbox.answers.push([200, {cards: ["old", "young", "again", "legacy", "back"].map((id) => card(`review:${id}`)), bindings: []}, '"t1"']);
  await sandbox.fetchMatch();
  out.parked = Object.fromEntries(sandbox.matchView.cards.map((one) => [one.id, one.parked]));
  out.unreachableAfter = sandbox.matchFeed.unreachable;
  out.refreshes = [sandbox.refreshes];

  sandbox.answers.push([304, null, '"t1"']);
  await sandbox.fetchMatch();
  out.etag = {sent: sandbox.sent[sandbox.sent.length - 1][1], cards: sandbox.matchView.cards.length};
  out.refreshes.push(sandbox.refreshes);

  sandbox.answers.push([200, {cards: [card("review:young"), card("review:new"), card("review:text", {files: [{path: "b.py", status: "M"}]})], bindings: []}, '"t2"']);
  await sandbox.fetchMatch();
  out.refreshes.push(sandbox.refreshes);
  out.unshipped = Object.fromEntries(sandbox.matchView.cards.map((one) => [one.id, Boolean(one.unshipped)]));

  sandbox.answers.push([404, null, ""]);
  await sandbox.matchDiff(sandbox.matchView.cards.find((one) => one.unshipped));
  out.failed = {after: [...sandbox.matchFeed.failed.keys()], loads: sandbox.matchFeed.loads.size};
  sandbox.answers.push([304, null, '"t2"']);
  await sandbox.fetchMatch();
  out.failed.next = [...sandbox.matchFeed.failed.keys()];

  timers.length = 0;
  sandbox.answers.push("hang");
  const slow = sandbox.matchDiff(sandbox.matchView.cards.find((one) => one.unshipped));
  await flush();
  timers.filter((timer) => timer.ms === sandbox.MATCH_TIMEOUT).forEach((timer) => timer.run());
  await Promise.race([slow, new Promise((resolve) => setTimeout(resolve, 200))]);
  out.slow = {failed: [...sandbox.matchFeed.failed.keys()], loads: sandbox.matchFeed.loads.size};

  const lastHeaders = () => sandbox.sent[sandbox.sent.length - 1][1];
  sandbox.matchShown = () => true;
  sandbox.answers.push([304, null, '"t2"']);
  await sandbox.fetchMatch();
  out.watched = {shown: lastHeaders()["X-Kvb-Watched"] || ""};
  timers.length = 0;
  sandbox.document.hidden = true;
  sandbox.answers.push([304, null, '"t2"']);
  await sandbox.fetchMatch();
  out.watched.hidden = lastHeaders()["X-Kvb-Watched"] || "";
  out.watched.armedHidden = timers.filter((timer) => timer.run === sandbox.fetchMatch).length;
  Object.assign(sandbox.document, {hidden: false});
  sandbox.matchShown = () => false;

  const realSeen = sandbox.signedSeen;
  sandbox.signedSeen = async (place, files) => (files.some((file) => file.path === "boom.py") ? Promise.reject(new Error("store gone")) : realSeen(place, files));
  sandbox.answers.push([200, {cards: [card("review:ok"), card("review:boom", {files: [{path: "boom.py", patch: "@@"}]})], bindings: []}, '"t3"']);
  await sandbox.fetchMatch();
  out.broken = {cards: Object.fromEntries((sandbox.matchView.cards || []).map((one) => [one.id, [one.hash, one.blocked_kind || ""]])), unreachable: sandbox.matchFeed.unreachable};

  const waiting = [{agent: "Main 2.0", fingerprint: "aaaa 1111"}, {agent: "Stage 2.0", fingerprint: "bbbb 2222"}];
  sandbox.answers.push([200, {cards: [card("review:after")], bindings: waiting}, '"t4"']);
  await sandbox.fetchMatch();
  const binds = () => sandbox.matchView.cards.filter((one) => one.kind === "bind");
  out.binds = {order: sandbox.matchView.cards.map((one) => one.kind), shown: binds().map((one) => [one.agent, one.fingerprint, one.waiting]), keys: binds().map(sandbox.storeKey)};
  sandbox.answers.push([200, {cards: [card("review:after")], bindings: [waiting[1], {agent: "Main 2.0", fingerprint: "cccc 3333"}]}, '"t5"']);
  await sandbox.fetchMatch();
  out.binds.again = binds().map(sandbox.storeKey);
  console.log(JSON.stringify(out));
})().catch((error) => {
  console.error(error.stack);
  process.exit(1);
});
"""


def extracted(source: str) -> str:
    """Returns:
        Every NAMES declaration of source, its constants as var, so the probe can swap a function for a stub.
    """
    parts = []
    for name in NAMES:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:async )?(?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: text of page-match.js to replace once, a negative control; empty for the file as it is.
        new: its replacement.

    Returns:
        What PROBE found over fetchMatch() and its helpers.
    """
    match = "\n".join((TEMPLATES / name).read_text(encoding="utf-8") for name in ("page-match.js", "page-match-feed.js", "matchbind.js"))
    if old:
        if old not in match:
            raise AssertionError(f"page-match.js lost {old!r}")
        match = match.replace(old, new, 1)
    script = f"{(TEMPLATES / 'matchclock.js').read_text(encoding='utf-8')}\n{extracted(match)}"
    done = subprocess.run(["node", "-e", PROBE.replace("@DAY@", str(DAY_MS))], input=script, capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestMatchFeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_rejected_read_on_a_fresh_page_says_the_hub_is_unreachable_and_never_that_no_card_waits(self):
        found = self.data["fresh"]
        self.assertIsNone(found["cards"])
        self.assertEqual(found["swapped"][0], "Hub unreachable since 1000000000000")
        self.assertNotIn("No card waits", found["swapped"])
        self.assertEqual(found["reach"], {"hidden": False, "textContent": "Hub unreachable since 1000000000000"})
        self.assertEqual(found["armed"], 1)

    def test_a_failed_read_keeps_the_deck_of_the_last_answer_and_the_next_answer_clears_the_notice(self):
        self.assertEqual(self.data["kept"], {"same": True, "unreachable": 1e12})
        self.assertEqual(self.data["unreachableAfter"], 0)

    def test_a_read_that_does_not_answer_in_ten_seconds_is_aborted_and_polling_goes_on(self):
        found = self.data["hung"]
        self.assertTrue(found["loading"])
        self.assertIn(10000, found["timeouts"])
        self.assertEqual(found["after"], {"loading": False, "rearmed": True})

    def test_negative_control_without_the_abort_a_hung_read_blocks_every_later_poll(self):
        found = probed("() => abort.abort()", "() => null")
        self.assertEqual(found["hung"]["after"], {"loading": True, "rearmed": False})

    def test_dropped_and_handed_back_cards_stay_on_the_deck_parked_and_a_drop_older_than_seven_days_hides_nothing(self):
        self.assertEqual(self.data["parked"], {"review:old": "", "review:young": "dropped", "review:again": "", "review:legacy": "", "review:back": "handed"})

    def test_negative_control_a_drop_without_expiry_hides_its_card_for_good(self):
        found = probed("now - drop.at < DROP_KEEP_MS", "true")
        self.assertEqual(found["parked"]["review:old"], "dropped")

    def test_an_unchanged_deck_is_read_with_its_etag_and_a_304_keeps_the_cards(self):
        self.assertEqual(self.data["etag"], {"sent": {"If-None-Match": '"t1"'}, "cards": 5})

    def test_a_new_card_reloads_the_state_for_the_tasks_badge_and_the_first_read_or_an_unchanged_one_does_not(self):
        self.assertEqual(self.data["refreshes"], [0, 0, 1])

    def test_a_card_listed_without_its_text_waits_for_its_diff_before_it_shows(self):
        self.assertEqual(self.data["unshipped"], {"review:young": False, "review:new": False, "review:text": True})

    def test_a_diff_that_does_not_load_marks_its_card_failed_until_the_next_answer_asks_again(self):
        self.assertEqual(self.data["failed"], {"after": ["review:text"], "loads": 0, "next": []})

    def test_a_diff_that_hangs_is_aborted_after_ten_seconds_and_marks_its_card_failed(self):
        self.assertEqual(self.data["slow"], {"failed": ["review:text"], "loads": 0})

    def test_negative_control_without_the_abort_a_hung_diff_stays_loading(self):
        found = probed("const timer = window.setTimeout(() => abort.abort(), MATCH_TIMEOUT);\n    try {\n      const response = await fetch(`/api/match/diff", "const timer = 0;\n    try {\n      const response = await fetch(`/api/match/diff")
        self.assertEqual(found["slow"], {"failed": [], "loads": 1})

    def test_only_a_read_of_a_shown_deck_in_a_visible_tab_says_the_operator_looks_and_a_hidden_tab_arms_no_poll(self):
        self.assertEqual(self.data["watched"], {"shown": "1", "hidden": "", "armedHidden": 0})

    def test_negative_control_a_hidden_tab_that_polls_on_arms_the_next_read(self):
        found = probed("    if (document.hidden) {\n      return;\n    }\n    if (matchShown()) {", "    if (matchShown()) {")
        self.assertEqual(found["watched"]["armedHidden"], 1)

    def test_a_card_this_browser_fails_to_shape_shows_as_an_error_and_the_rest_draw(self):
        self.assertEqual(self.data["broken"], {"cards": {"review:ok": ["h-review:ok", ""], "review:boom": ["build_failed", "build_failed"]}, "unreachable": 0})

    def test_negative_control_one_failing_card_fails_the_whole_read(self):
        found = probed(ALL_SETTLED, ALL_OR_NOTHING)
        self.assertNotEqual(found["broken"]["unreachable"], 0)
        self.assertNotIn("review:ok", found["broken"]["cards"])

    def test_each_waiting_session_is_its_own_bind_card_ahead_of_the_listed_cards_and_counts_every_waiting_one(self):
        found = self.data["binds"]
        self.assertEqual(found["order"], ["bind", "bind", "commit"])
        self.assertEqual(found["shown"], [["Main 2.0", "aaaa 1111", 2], ["Stage 2.0", "bbbb 2222", 2]])

    def test_a_session_that_asks_again_with_a_new_key_is_a_new_card_no_store_of_the_old_one_holds(self):
        found = self.data["binds"]
        self.assertEqual(found["again"][0], found["keys"][1])
        self.assertNotIn(found["again"][1], found["keys"])
        self.assertIn("cccc 3333", found["again"][1])

    def test_negative_control_without_the_bind_cards_no_waiting_session_reaches_the_deck(self):
        found = probed(BIND_LEADS, NO_BINDS)
        self.assertEqual(found["binds"]["order"], ["commit"])

    def test_negative_control_a_refused_diff_without_the_failed_mark_leaves_the_card_loading(self):
        found = probed("matchFeed.failed.set(card.id, ", "(() => null)(")
        self.assertEqual(found["failed"]["after"], [])


if __name__ == "__main__":
    unittest.main()
