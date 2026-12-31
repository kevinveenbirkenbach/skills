from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
NAMES = (
    "MATCH_TIMEOUT", "DROP_KEEP_MS", "HANDED_HOLD_MS", "HAND_MS", "SETTLE_MS", "fetchMatch", "heldCard", "settleDeck", "swapFront", "askedFor", "keepView", "takePlace", "noteVersions", "judgedOf", "focusedOn", "noteArrivals", "listedKey", "textless", "withText", "deckCard", "listedCards", "cardKey", "storeKey",
    "droppedKeys", "backlogWhy", "handedBack", "awaitingAgent", "matchCycle", "reachWords", "paintReach", "drawMatch",
    "bareFiles", "matchDiff", "askAgain", "takeServed", "BUILD_FAILED", "brokenCard", "withUnshown", "logStep", "undoStep", "bindRow", "bindKey", "signsAlone", "bindCards",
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
  RELEASE: "release", listeners: new Set(), addEventListener: (type, run) => sandbox.listeners.add(run), removeEventListener: (type, run) => sandbox.listeners.delete(run),
  draftKeep: {cards: new Map()}, matchView: {cards: null, decisions: new Map(), judged: new Map(), order: [], shown: "", focus: null, drag: null, press: null, drafts: new Map(), history: [], loading: false, epoch: 0, fetched: 0, backlog: [], timer: null, turn: 0, dom: {stack: {isConnected: true, inert: false, contains: (node) => Boolean(node && node.inDeck)}, reach: {hidden: true, textContent: ""}, places: {hidden: true, textContent: ""}}},
  matchFeed: {served: null, etag: "", unreachable: 0, diffs: new Map(), loads: new Set(), failed: new Map(), ids: null, hand: -Infinity, second: {held: "", asks: []}, settled: () => null, hushes: () => false}, toasts: [], settings: {match: {refresh: 5}},
  document: {hidden: false, querySelectorAll: () => []}, clock: {format: (date) => `${date.getTime()}`}, matchShown: () => false, matchRefresh: () => 5,
  prJoined: (card) => card, unshownOf: () => [], unshownWords: () => "", placeOf: () => "", signedSeen: async () => ({hunks: {}, whole: new Set()}), h: (tag, attrs, ...children) => ({tag, children}),
  emptyState: (title, text) => ({tag: "empty", children: [title, text]}), fadeSwap: (box, nodes) => sandbox.swaps.push(nodes),
  ProgressStamp: {kept: (cards) => cards, next: () => null}, progressSeen: new Map(), fadeDone: () => null,
};
sandbox.window = sandbox;
sandbox.setTimeout = (run, ms) => timers.push({run, ms});
sandbox.cleared = [];
sandbox.clearTimeout = (timer) => sandbox.cleared.push(timer);
sandbox.Date = class extends Date {
  static now() {
    return sandbox.now;
  }
};
sandbox.stored = (key, fallback) => (Object.hasOwn(sandbox.storage, key) ? JSON.parse(sandbox.storage[key]) : fallback);
sandbox.refresh = () => { sandbox.refreshes += 1; };
sandbox.toast = (title) => { sandbox.toasts.push(title); };
sandbox.vanish = (node, then) => then();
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

  const ask = (id, at, extra) => card(id, {kind: "ask", created_ts: at, files: [], ...extra});
  const listed = [card("review:a"), card("review:b")];
  const arrival = async (cards) => {
    sandbox.answers.push([200, {cards: [...listed, ...cards], bindings: []}, `"${sandbox.sent.length}"`]);
    await sandbox.fetchMatch();
    return sandbox.matchView.order.join(" ");
  };
  await arrival([]);
  sandbox.matchShown = () => true;
  const field = {inDeck: true, matches: () => true};
  const hands = {
    free: {}, moved: {since: 9000}, rested: {since: 11000}, typing: {field}, "typing elsewhere": {field: {...field, inDeck: false}}, detail: {focus: {}}, dragging: {drag: {}}, pressing: {press: {}}, drafting: {drafts: new Map([["review:a@h-review:a|line", {}]])},
    "drafting elsewhere": {drafts: new Map([["review:b@h-review:b|line", {}]])},
  };
  out.arrivals = {};
  out.settled = {};
  for (const [name, {since, field: focused, ...hand}] of Object.entries(hands)) {
    Object.assign(sandbox.matchView, {order: ["review:a", "review:b", "release"], shown: "review:a", focus: null, drag: null, press: null, drafts: new Map(), ...hand});
    Object.assign(sandbox.matchFeed, {hand: since ? sandbox.now - since : -Infinity, second: {held: "", asks: []}});
    Object.assign(sandbox.document, {activeElement: focused || null});
    sandbox.matchFeed.settled();
    sandbox.toasts.length = 0;
    timers.length = 0;
    out.arrivals[name] = await arrival([ask(`ask:${name}-2`, 20), ask(`ask:${name}-1`, 10), ask(`ask:${name}-0`, 5, {blocked: "x", blocked_kind: "expired"})]);
    out.settled[name] = sandbox.matchView.dom.stack.inert;
    out.toasted = {...out.toasted, [name]: sandbox.toasts.length};
  }
  timers.filter((timer) => timer.ms === sandbox.SETTLE_MS).forEach((timer) => timer.run());
  const fresh = (order, second) => {
    Object.assign(sandbox.matchView, {order, shown: "review:a", focus: null, drag: null, press: null, drafts: new Map(), history: []});
    Object.assign(sandbox.matchFeed, {hand: sandbox.now, second});
    sandbox.document.activeElement = null;
  };
  const nobody = {held: "", asks: []};
  fresh(["review:a", "review:b"], nobody);
  sandbox.matchView.history = [{id: "review:b", front: "review:b", order: ["review:b", "review:a"]}];
  const pair = [ask("ask:p1", 1), ask("ask:p2", 2)];
  out.promoted = [await arrival(pair)];
  out.undone = sandbox.matchView.history[0].order.join(" ");
  sandbox.matchFeed.hand = -Infinity;
  timers.length = 0;
  sandbox.listeners.clear();
  out.promoted.push(await arrival(pair), sandbox.matchView.dom.stack.inert);
  const pressed = (target, key = "Tab") => {
    let stopped = false;
    sandbox.listeners.forEach((run) => run({target, key, preventDefault: () => null, stopImmediatePropagation: () => { stopped = true; }}));
    return stopped;
  };
  out.keys = [pressed({inDeck: true}), pressed({inDeck: false})];
  sandbox.toasts.length = 0;
  out.said = [[{inDeck: true}, "F8"], [{inDeck: false}, "d"], [{inDeck: true}, "d"]].map(([target, key]) => {
    pressed(target, key);
    return sandbox.toasts.length;
  });
  out.pad = [sandbox.matchFeed.hushes({target: {inDeck: true}}, "d"), sandbox.matchFeed.hushes({target: {inDeck: false}}, "d"), sandbox.toasts.length];
  timers.filter((timer) => timer.ms === sandbox.SETTLE_MS).forEach((timer) => timer.run());
  out.promoted.push(sandbox.matchView.dom.stack.inert, sandbox.listeners.size);
  out.pad.push(sandbox.matchFeed.hushes({target: {inDeck: true}}, "d"));
  out.left = [true, false].map((force) => {
    sandbox.swapFront(sandbox.matchView.dom.stack, {dataset: {}}, force);
    return sandbox.matchView.dom.stack.inert;
  });
  sandbox.matchFeed.settled();
  sandbox.swapFront(sandbox.matchView.dom.stack, {dataset: {vanishing: "true"}}, false);
  out.fading = sandbox.matchView.dom.stack.inert;
  timers.length = 0;
  sandbox.cleared.length = 0;
  sandbox.settleDeck(sandbox.matchView.dom.stack);
  sandbox.settleDeck(sandbox.matchView.dom.stack);
  out.twice = [sandbox.listeners.size, sandbox.cleared.includes(1)];
  sandbox.matchFeed.settled();
  out.twice.push(sandbox.listeners.size, sandbox.matchView.dom.stack.inert);
  fresh(["review:a", "review:b", "ask:p1", "ask:p2"], {held: "review:a", asks: ["ask:p1", "ask:p2"]});
  sandbox.matchFeed.hand = -Infinity;
  out.moved = await arrival(pair);
  out.behind = [];
  for (const early of [true, false]) {
    const both = [ask(`ask:${early}-1`, 1), ask(`ask:${early}-2`, 2)];
    fresh(["review:c", "review:a", "review:b"], nobody);
    Object.assign(sandbox.matchView, {shown: "review:c", undone: null});
    const step = (id, order) => {
      sandbox.logStep(id);
      Object.assign(sandbox.matchView, {order, shown: order[0]});
    };
    if (early) {
      step("review:c", ["review:a", "review:b", "review:c"]);
    }
    await arrival(both.slice(0, 1));
    await arrival(both);
    if (!early) {
      step("review:c", [...both.map((one) => one.id), "review:a", "review:b", "review:c"]);
      await arrival(both);
    }
    sandbox.undoStep();
    sandbox.matchView.shown = sandbox.matchView.order[0];
    const back = sandbox.matchView.order.join(" ");
    const waits = await arrival(both);
    sandbox.matchFeed.hand = -Infinity;
    out.behind.push([back, waits, await arrival(both)]);
  }
  await arrival(pair);
  sandbox.matchShown = () => false;
  fresh(["review:a", "review:b"], nobody);
  out.away = await arrival([...pair, ask("ask:z", 3)]);
  sandbox.matchView.order = ["review:a", "ask:x", "release"];
  await arrival([ask("ask:x", 1)]);
  sandbox.matchView.order = ["review:a", "release", "ask:x"];
  out.arrivals.later = await arrival([ask("ask:x", 1)]);
  Object.assign(sandbox.matchView, {order: ["release", "review:a"], shown: "release", drafts: new Map()});
  out.arrivals.release = await arrival([ask("ask:y", 1)]);
  const version = (id, hash, branch, parent) => card(id, {hash, branch, parent, title: "feat: x", handover: {task: `operator/${id}`, command: `commit --review ${id}`, directory: "/w"}, worktree: `/w/${branch}`});
  const resent = async (hash, branch, parent, verdict) => {
    const old = version("review:v1", "tree-1", "feature/x", "p1");
    const order = ["review:a", "review:v1", "review:b"];
    Object.assign(sandbox.matchView, {cards: [card("review:a"), old, card("review:b")], order, shown: "review:v1", decisions: new Map(verdict ? [["review:v1", {verdict}]] : []), judged: new Map([["review:v1@tree-1", new Map([["a.py", "fine"]])]]), focus: {key: "review:v1@tree-1", page: 3, released: ["a.py"]}, drafts: new Map(), history: [{id: "review:v1", front: "review:v1", order, decision: {verdict: "reject"}}, {id: "review:a", front: "review:a", order, decision: {verdict: "reject"}}]});
    sandbox.draftKeep.cards = new Map([["review:v1", {id: "review:v1", hash: "tree-1"}]]);
    Object.assign(sandbox.matchFeed, {second: {held: "review:v1", asks: []}});
    sandbox.answers.push([200, {cards: [card("review:a"), card("review:b"), version("review:v2", hash, branch, parent)], bindings: []}, `"${sandbox.sent.length}"`]);
    await sandbox.fetchMatch();
    const next = `review:v2@${hash}`;
    return {order: sandbox.matchView.order.join(" "), undo: [sandbox.matchView.history[0].id, sandbox.matchView.history[0].front, ...sandbox.matchView.history[0].order].join(" "), undone: sandbox.matchView.history.map((step) => Boolean(step.decision)), shown: sandbox.matchView.shown, focus: {...sandbox.matchView.focus}, verdicts: [...(sandbox.matchView.judged.get(next) || [])], comments: (sandbox.draftKeep.cards.get("review:v2") || {}).id || ""};
  };
  out.versions = [await resent("tree-1", "feature/x", "p1", ""), await resent("tree-2", "feature/x", "p1", ""), await resent("tree-1", "feature/y", "p1", ""), await resent("tree-1", "feature/x", "p2", ""), await resent("tree-1", "feature/x", "p1", "reject")];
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
    script = f"{(TEMPLATES / 'matchclock.js').read_text(encoding='utf-8')}\n{(TEMPLATES / 'needsyou.js').read_text(encoding='utf-8')}\n{(TEMPLATES / 'shortcuts.js').read_text(encoding='utf-8')}\n{extracted(match)}"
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

    def test_a_new_ask_comes_first_as_its_agent_stands_still_and_behind_the_card_the_hand_is_on(self):
        found = self.data["arrivals"]
        for name in ("free", "rested", "typing elsewhere", "drafting elsewhere"):
            self.assertEqual(found[name], f"ask:{name}-1 ask:{name}-2 review:a review:b release")
            self.assertTrue(self.data["settled"][name])
        for name in ("moved", "typing", "detail", "dragging", "pressing", "drafting"):
            self.assertEqual(found[name], f"review:a ask:{name}-1 ask:{name}-2 review:b release")
            self.assertFalse(self.data["settled"][name])

    def test_an_ask_behind_a_held_card_says_so_as_a_detail_view_may_stay_open_for_long(self):
        self.assertEqual({name for name, count in self.data["toasted"].items() if count}, {"moved", "typing", "detail", "dragging", "pressing", "drafting"})

    def test_a_front_card_that_leaves_by_itself_settles_the_deck_and_one_the_operator_sent_away_does_not(self):
        self.assertEqual(self.data["left"], [False, True])

    def test_a_refresh_while_the_card_already_fades_does_not_settle_the_deck(self):
        self.assertFalse(self.data["fading"])

    def test_a_commit_card_sent_again_takes_the_place_the_comments_and_with_the_same_content_the_open_view(self):
        same, changed, stranger, *_ = self.data["versions"]
        placed = {"order": "review:a review:v2 review:b", "undo": "review:v1 review:v2 review:a review:v2 review:b", "undone": [False, True], "shown": "review:v2", "comments": "review:v1"}
        self.assertEqual(same, {**placed, "focus": {"key": "review:v2@tree-1", "page": 3, "released": None}, "verdicts": [["a.py", "fine"]]})
        self.assertEqual(changed, {**placed, "focus": {"key": "review:v1@tree-1", "page": 3, "released": ["a.py"]}, "verdicts": []})
        self.assertEqual((stranger["order"], stranger["shown"], stranger["verdicts"], stranger["comments"]), ("review:a review:v1 review:b", "review:v1", [], ""))

    def test_the_same_tree_on_another_parent_closes_the_open_view_and_a_waiting_reject_keeps_its_comments(self):
        *_, moved, rejected = self.data["versions"]
        self.assertEqual((moved["order"], moved["focus"]["key"], moved["verdicts"]), ("review:a review:v2 review:b", "review:v1@tree-1", []))
        self.assertEqual((rejected["order"], rejected["comments"]), ("review:a review:v2 review:b", ""))

    def test_a_second_change_starts_the_pause_anew_and_leaves_one_listener(self):
        self.assertEqual(self.data["twice"], [1, True, 0, False])

    def test_an_ask_behind_a_held_card_comes_first_once_the_hand_rests_and_the_deck_takes_nothing_for_a_moment(self):
        self.assertEqual(self.data["promoted"], ["review:a ask:p1 ask:p2 review:b", "ask:p1 ask:p2 review:a review:b", True, False, 0])
        self.assertEqual(self.data["keys"], [True, False])
        self.assertEqual((self.data["said"], self.data["pad"]), ([0, 0, 1], [True, False, 2, False]))

    def test_an_ask_the_operator_moved_meanwhile_is_not_pulled_forward(self):
        self.assertEqual(self.data["moved"], "review:a review:b ask:p1 ask:p2")

    def test_a_backspace_finds_a_new_ask_behind_the_card_it_brings_back(self):
        self.assertEqual(self.data["undone"], "review:b ask:p1 ask:p2 review:a")

    def test_after_a_backspace_both_questions_that_came_one_after_the_other_wait_and_come_to_the_front(self):
        for early, found in zip(("true", "false"), self.data["behind"], strict=True):
            with self.subTest(arrived_after_the_step=early):
                both = f"ask:{early}-1 ask:{early}-2"
                self.assertEqual(found, [*[f"review:c {both} review:a review:b"] * 2, f"{both} review:c review:a review:b"])

    def test_while_another_page_is_open_a_new_ask_leads_whatever_the_hand_does(self):
        self.assertEqual(self.data["away"], "ask:z review:a review:b")

    def test_a_release_card_the_operator_sees_stays_in_front(self):
        self.assertEqual(self.data["arrivals"]["release"], "release ask:y review:a")

    def test_an_ask_sent_to_the_back_stays_there(self):
        self.assertEqual(self.data["arrivals"]["later"], "review:a release ask:x")

    def test_negative_control_without_the_arrival_step_a_new_ask_never_leads(self):
        found = probed("    if (waiting.length) {", "    if (false) {")
        self.assertEqual(found["arrivals"]["free"], "review:a review:b release")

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
