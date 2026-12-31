"""Requirement 430: unsent text is kept per tab, bounded, expires and clears on sign-out."""

from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PARTS = ("draftstore.js", "page-drafts.js", "page-state.js", "page-passkey.js", "page-match.js", "page-match-feed.js", "page-load.js")
STORE = """
const D = require(process.argv[1]);
const now = 10 * D.LIFE_MS;
const names = (rows) => rows.map((row) => row.key);
const many = Array.from({length: D.KEPT + 5}, (_, index) => index).reduce((rows, index) => D.put(rows, `sheet:${index}`, {text: "words"}, now + index), []);
const third = {text: "x".repeat(Math.floor(D.SIZE * 0.4))};
const large = ["a", "b", "c"].reduce((rows, key, index) => D.put(rows, key, third, now + index), []);
const small = D.put([], "small", {text: "kept"}, now);
const listed = D.put(small, "gone", {text: "left the deck"}, now);
const here = (key) => key === "small";
const away = D.swept(listed, here, now);
const twice = D.swept(away, here, now + D.GONE_MS - 1);
console.log(JSON.stringify({
  many: [many.length === D.KEPT, names(many)[0] === `sheet:${D.KEPT + 4}`, names(many).includes("sheet:0")],
  large: [names(large), JSON.stringify(large).length < 5000000],
  oversized: names(D.put(small, "huge", {text: "x".repeat(D.SIZE)}, now + 1)),
  deleted: names(D.put(small, "small", undefined, now + 1)),
  old: [names(D.valid(small, now + D.LIFE_MS - 1)), names(D.valid(small, now + D.LIFE_MS))],
  junk: names(D.valid([null, 7, {key: 1}, {key: "no-time", value: "x"}, ...small], now)).concat(names(D.valid({key: "x"}, now))),
  away: [names(away), names(twice), names(D.swept(twice, here, now + D.GONE_MS))],
  back: D.swept(away, () => true, now + 1).some((row) => row.gone),
}));
"""
TAB = r"""
const fs = require("fs");
const vm = require("vm");
const [store, page, state, passkey, match, feed, load] = process.argv.slice(1).map((path) => fs.readFileSync(path, "utf8"));
const cardKey = (card) => `${card.id}@${card.hash}`;
const storeKey = new Function("cardKey", "return " + feed.match(/const storeKey = (.*);$/m)[1])(cardKey);
const cut = (source, name) => source.slice(source.indexOf(`function ${name}(`), source.indexOf("\n  }\n", source.indexOf(`function ${name}(`)) + 4);
const browser = {rows: {}, blocked: false, tabs: new Set(), locks: new Map()};
const moment = () => new Promise((resolve) => setImmediate(resolve));
const locksOf = (own) => ({
  request: (name, _options, run) => {
    if (browser.locks.has(name)) {
      return Promise.reject(Object.assign(new Error("held"), {name: "TimeoutError"}));
    }
    browser.locks.set(name, own);
    return run();
  },
  query: async () => ({held: [...browser.locks.keys()].map((name) => ({name})), pending: []}),
});
const tab = (session = {}) => {
  const toasts = [];
  const timers = [];
  const own = {session, heard: [], places: [], close: () => {
    browser.tabs.delete(own);
    [...browser.locks].filter(([, holder]) => holder === own).forEach(([name]) => browser.locks.delete(name));
  }};
  browser.tabs.add(own);
  const window = {
    localStorage: {getItem: (key) => browser.rows[key] ?? null, setItem: (key, value) => {
      if (browser.blocked) {
        throw new Error("QuotaExceededError");
      }
      if (browser.rows[key] !== value) {
        browser.rows[key] = value;
        [...browser.tabs].filter((other) => other !== own).forEach((other) => other.heard.forEach((run) => run({key})));
      }
    }},
    sessionStorage: {removeItem: () => null, getItem: (key) => session[key] ?? null, setItem: (key, value) => {
      session[key] = value;
    }},
    location: {assign: (place) => own.places.push(place)}, navigator: {locks: locksOf(own)}, setTimeout: () => 0, clearTimeout: () => null,
    setInterval: (run) => timers.push(run), addEventListener: (name, run) => (name === "storage" ? own.heard : timers).push(run),
  };
  const context = {
    window, AbortSignal: {timeout: () => null}, STORE: {drafts: "drafts"}, drafts: new Map(), toast: (title) => toasts.push(title), sendJson: async () => ({ok: true}), fail: () => [],
    diffView: {markSeq: 0, marks: new Map(), drafts: new Map()}, lineMarksOf: (ref) => context.diffView.marks.get(ref) || [], mentionWire: (field) => field.value,
    fieldFill: (field, text) => {
      field.value = text;
    },
    radioParts: {speaks: []}, composerFill: (part, kept) => {
      part.text.value = kept.text;
    },
    composerText: (field) => field.changed(), lineDraftKey: (draft) => draft.ref, lineWhere: () => "",
    matchView: {cards: null, markSeq: 0, ...Object.fromEntries(["marks", "drafts", "decisions", "others", "toggles"].map((name) => [name, new Map()]))},
    cardKey, storeKey, ScriptPick: {picked: (card) => card.params},
    forgetDraft: () => null, drawMatch: () => null, matchFeed: {unreachable: 0}, githubView: {data: null},
    AbortController, windowQuery: () => "", fetch: async () => ({status: 401, ok: false}), SSO_LOGIN: "sign in", STATE_TIMEOUT: 1, loadTicket: 0, loadsInFlight: 0, refreshQueued: false,
  };
  vm.createContext(context);
  vm.runInContext(`${store.replace(/if \(typeof module[^]*$/, "")}\n${cut(state, "stored")}\n${cut(state, "keep")}\n${page}\nasync ${cut(passkey, "signOut")}\n${cut(match, "decisionOf")}\n${cut(match, "decided")}\nasync ${cut(load, "load")}\nglobalThis.probe = {draftsBoot, sheetDraft, composerDraft, signOut, settleDrafts, cardSent, decided, load};`, context);
  context.probe.draftsBoot();
  const composer = () => {
    const runs = [];
    const field = (value) => ({value, changed: () => runs[0](), addEventListener: (_name, run) => runs.push(run)});
    const part = {text: field(""), channel: field("post"), recipient: field("Docs")};
    context.probe.composerDraft(part);
    context.radioParts.speaks.push(part);
    return {part, type: (words) => {
      part.text.value = words;
      runs[0]();
    }};
  };
  return {...context.probe, composer, session, places: own.places, close: own.close, decisions: context.matchView.decisions, lines: context.diffView.marks, drafts: context.drafts, toasts, tick: () => timers.forEach((run) => run())};
};
const kept = () => JSON.parse(browser.rows.drafts || "[]").map((row) => row.key).sort();
"""
PAGE = TAB + r"""
(async () => {
  const out = {};
  const one = tab();
  const two = tab();
  one.drafts.set("q1", "first tab");
  one.tick();
  two.drafts.set("q2", "second tab");
  two.tick();
  out.tabs = kept();
  const field = {value: "src/app.py:3: new note"};
  one.sheetDraft("review:r1", field);
  one.tick();
  out.untouched = kept();
  field.value += "\nmy reason";
  one.tick();
  const again = tab();
  const next = {value: "src/app.py:3: new note\nsrc/app.py:9: later note"};
  const forget = again.sheetDraft("review:r1", next);
  out.sheet = next.value;
  out.other = again.drafts.get("q2");
  forget();
  again.tick();
  out.forgotten = kept();
  const radio = tab();
  const [spot, tile] = [radio.composer(), radio.composer()];
  spot.type("a long message");
  tile.type("a short one");
  tile.type("");
  radio.tick();
  const reloaded = tab({...radio.session});
  out.composers = [reloaded.composer(), reloaded.composer()].map(({part}) => part.text.value);
  spot.type("");
  radio.tick();
  out.emptied = kept();
  browser.blocked = true;
  again.drafts.set("q3", "a");
  again.tick();
  again.drafts.set("q3", "ab");
  again.tick();
  out.blocked = [again.toasts.length, again.drafts.get("q3")];
  browser.blocked = false;
  again.drafts.set("q3", "typed before the sign-in ran out");
  again.tick();
  await again.load();
  again.tick();
  out.expired = [again.places.slice(), tab().drafts.get("q3")];
  await again.signOut();
  again.drafts.set("q4", "typed while the page leaves");
  again.tick();
  out.signedOut = kept();
  console.log(JSON.stringify(out));
})();
"""

TABS = TAB + r"""
const texts = () => JSON.parse(browser.rows.drafts || "[]").filter((row) => row.key.startsWith("composer")).map((row) => row.value.text).sort();
const old = (...rows) => {
  browser.rows.drafts = JSON.stringify(rows.map(([key, value]) => ({key, at: Date.now(), value})));
};
const message = (text) => ({text, channel: "post", to: "Docs"});
const opened = async (session) => {
  const made = tab(session);
  const composer = made.composer();
  await moment();
  return {...made, ...composer, shows: () => composer.part.text.value};
};
const tabs = async (out) => {
  old(["composer", message("from before the update")]);
  const one = await opened({});
  one.tick();
  const two = await opened({});
  out.update = [one.shows(), two.shows(), texts()];
  one.type("first");
  two.type("second");
  one.tick();
  two.tick();
  out.both = texts();
  two.type("");
  two.tick();
  out.sent = texts();
  const copy = await opened({...one.session});
  copy.type("in the copied tab");
  copy.tick();
  out.copied = texts();
  copy.type("");
  copy.tick();
  one.close();
  const reload = await opened(one.session);
  out.reload = [reload.shows(), two.shows()];
  reload.close();
  const next = await opened({});
  next.tick();
  out.closed = [next.shows(), texts()];
};
const shapes = async (out) => {
  old(["line:r1", {marks: "none"}], ["line:r2", null], ["sheet:s", 7], ["other:q", {text: "x"}], ["composer:gone", {text: 5}], ["line:r3", {marks: [{id: 3}], drafts: []}], ["other:good", "words"]);
  const odd = await opened({});
  odd.drafts.set("other", "more");
  odd.tick();
  out.odd = [[...odd.lines.keys()], [...odd.drafts.keys()], odd.shows(), kept()];
};
const rejects = async (out) => {
  const card = {id: "review:r", ref: "r", hash: "h", title: "t", params: {}};
  const picks = () => [first, second].map((page) => page.decided([]).map(([gone, decision]) => [Boolean(gone.withdrawn), decision.feedback]));
  old();
  const first = tab();
  first.settleDrafts([card]);
  first.decisions.set(card.id, {verdict: "reject", feedback: "split it", label: "", hash: "h", card});
  first.tick();
  const second = tab();
  second.settleDrafts([card]);
  out.waits = [second.decided([card]).length, ...picks()];
  first.decisions.delete(card.id);
  first.cardSent(card);
  second.settleDrafts([]);
  out.released = picks();
  first.settleDrafts([card]);
  first.decisions.set(card.id, {verdict: "reject", feedback: "again", label: "", hash: "h", card});
  first.tick();
  browser.rows.drafts = "[]";
  second.drafts.set("q", "x");
  second.tick();
  out.own = first.decided([]).length;
};
const needs = async (out) => {
  const card = {id: "operator:operator/clean", ref: "operator/clean", kind: "command", hash: "h", title: "t", params: {}, need_gb: 5, directory: "/r"};
  const after = (now) => {
    const page = tab();
    page.settleDrafts([now]);
    const decision = page.decisions.get(card.id);
    page.close();
    return decision ? decision.verdict : "";
  };
  old();
  const first = tab();
  first.settleDrafts([card]);
  first.decisions.set(card.id, {verdict: "accept", feedback: "", label: "", hash: "h", card});
  first.tick();
  const rows = browser.rows.drafts;
  out.needs = [card, {...card, need_gb: 0}, {...card, need_gb: null}, {...card, directory: "/other"}].map((now) => {
    browser.rows.drafts = rows;
    return after(now);
  });
};
(async () => {
  const out = {};
  for (const run of [tabs, shapes, rejects, needs]) {
    await run(out).catch((error) => {
      out[run.name] = String(error);
    });
  }
  console.log(JSON.stringify(out));
})();
"""


def node(script: str, *names: str) -> dict:
    done = subprocess.run(["node", "-e", script, *(str(TEMPLATES / name) for name in names)], capture_output=True, text=True, timeout=30, check=False)
    if done.returncode:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


class TestDraftStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node(STORE, "draftstore.js")

    def test_the_newest_entries_stay_within_a_count_and_a_size(self):
        self.assertEqual(self.found["many"], [True, True, False])
        self.assertEqual(self.found["large"], [["c", "b"], True])
        self.assertEqual(self.found["oversized"], ["small"])

    def test_an_entry_goes_when_deleted_or_old_and_junk_is_ignored(self):
        self.assertEqual(self.found["deleted"], [])
        self.assertEqual(self.found["old"], [["small"], []])
        self.assertEqual(self.found["junk"], ["small"])

    def test_the_text_of_a_card_that_left_goes_later_and_a_returning_card_keeps_it(self):
        self.assertEqual(self.found["away"], [["gone", "small"], ["gone", "small"], ["small"]])
        self.assertFalse(self.found["back"])


class TestDraftKeeping(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node(PAGE, *PARTS)

    def test_two_tabs_keep_each_others_text(self):
        self.assertEqual(self.found["tabs"], ["other:q1", "other:q2"])
        self.assertEqual(self.found["other"], "second tab")

    def test_a_sheet_keeps_only_what_was_typed_and_takes_lines_that_came_later(self):
        self.assertEqual(self.found["untouched"], ["other:q1", "other:q2"])
        self.assertEqual(self.found["sheet"], "src/app.py:3: new note\nmy reason\nsrc/app.py:9: later note")
        self.assertEqual(self.found["forgotten"], ["other:q1", "other:q2"])

    def test_only_the_first_composer_takes_the_text_back_and_a_sent_one_leaves_the_others_text(self):
        self.assertEqual(self.found["composers"], ["a long message", ""])
        self.assertEqual(self.found["emptied"], ["other:q1", "other:q2"])

    def test_a_blocked_browser_store_says_so_once_and_the_page_goes_on(self):
        self.assertEqual(self.found["blocked"], [1, "ab"])

    def test_an_expired_sign_in_leaves_for_the_sign_in_page_and_keeps_the_text(self):
        self.assertEqual(self.found["expired"], [["sign in"], "typed before the sign-in ran out"])

    def test_signing_out_clears_everything_and_nothing_is_kept_afterwards(self):
        self.assertEqual(self.found["signedOut"], [])


class TestTabs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node(TABS, *PARTS)

    def test_each_open_tab_keeps_its_own_message_and_sending_one_leaves_the_other(self):
        self.assertEqual(self.found["both"], ["first", "second"])
        self.assertEqual(self.found["sent"], ["first"])
        self.assertEqual(self.found["copied"], ["first", "in the copied tab"])

    def test_the_text_kept_before_the_update_comes_back_once(self):
        text = "from before the update"
        self.assertEqual(self.found["update"], [text, "", [text]])

    def test_a_reload_keeps_a_tabs_text_and_a_new_tab_takes_over_that_of_a_closed_one(self):
        self.assertEqual(self.found["reload"], ["first", ""])
        self.assertEqual(self.found["closed"], ["first", ["first"]])

    def test_an_entry_of_another_shape_is_dropped_alone_and_the_page_starts(self):
        self.assertNotIn("shapes", self.found)
        lines, others, composer, kept = self.found["odd"]
        self.assertEqual((lines, others, composer), (["r3"], ["good", "other"], ""))
        self.assertEqual(kept, ["line:r3", "other:good", "other:other"])

    def test_an_accept_comes_back_after_a_reload_only_on_a_card_with_the_need_and_directory_it_was_made_on(self):
        self.assertEqual(self.found["needs"], ["accept", "", "", ""])

    def test_a_restored_reject_goes_once_another_tab_sent_it_and_an_own_one_stays(self):
        self.assertEqual(self.found["waits"], [1, [[True, "split it"]], [[True, "split it"]]])
        self.assertEqual(self.found["released"], [[], []])
        self.assertEqual(self.found["own"], 1)


if __name__ == "__main__":
    unittest.main()
