from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
STORE = "kvb-orchestrator.hide-expired"
MODULES = ("kanban-marks.js", "kanban.js", "github.js", "taskquery.js", "githubmatch.js", "expiry.js")
WHOLE = ("page-expiry.js",)
PIECES = {
    "page-dom.js": ("keyOf",),
    "page-match.js": ("MATCH_KINDS", "MATCH_STAMPS", "greyStamp", "MATCH_SHOWS", "SHOW_STATES", "showState", "SHARED_CARD_KEYS", "sharedShown", "shownCard", "cardKey", "decisionOf", "showSplit"),
    "page-inbox.js": ("requestItems", "requestsOf"),
    "page-stream.js": ("BEHIND_FOOTER", "staleRequests", "streamHides", "streamRows", "drawStream"),
    "page-tasks-filter.js": ("generalCats", "clearEverywhere", "filterSpec"),
}
PROBE = r"""
const vm = require("vm");
const input = JSON.parse(process.argv[1]);
class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, kids: [], listeners: {}, checked: false});
  }
  setAttribute(key, value) {
    this.attrs[key] = String(value);
  }
  addEventListener(name, run) {
    (this.listeners[name] ||= []).push(run);
  }
  get textContent() {
    return this.kids.map((kid) => (kid instanceof El ? kid.textContent : typeof kid === "string" ? kid : "")).join("");
  }
  all() {
    return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]);
  }
  fire(name) {
    (this.listeners[name] || []).forEach((run) => run({target: this}));
  }
}
function h(tag, attrs, ...children) {
  const node = new El(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key === "on") {
      Object.entries(value).forEach(([name, run]) => node.addEventListener(name, run));
    } else if (key === "checked") {
      node.checked = value;
    } else if (value !== null && value !== undefined && value !== false) {
      node.setAttribute(key, value === true ? "" : value);
    }
  }
  node.kids.push(...children.flat().filter((child) => child !== null && child !== undefined));
  return node;
}
const calls = [];
const swaps = [];
const queries = [];
const cat = (id) => () => ({id});
const sandbox = {
  out: {}, calls, swaps, queries, h, El, storage: input.storage,
  state: {now: 0, tasks: [], inbox: [], lapsed: []}, ui: {screen: "stream", preset: 0, busy: false}, taskView: {q: ""}, matchView: {cards: null, decisions: new Map()},
  stream: {events: [], entries: [], error: "", dom: {count: {textContent: ""}, list: {}}}, triage: {footer: false, picked: new Map()}, TRIAGE_FOOTER: "footer", FEED_LIMIT: 400,
  taskQueryContext: () => ({me: "Operator", stale: () => false, running: () => false}), agentRowShown: () => true, live: () => false, nowSeconds: () => 100,
  pagedRows: (key, rows) => ({shown: rows, pager: null}), eventRow: (entry) => ({entry: entry.id}), tintEntry: (row) => row, inboxOf: () => null, withoutOutput: (item) => item,
  activeWaiting: () => false, lifeSig: () => "[]", repaintConsoles: () => null, keepTyping: (root, swap) => swap(), keepScroll: (root, swap) => swap(), emptyState: (title) => ({empty: title}),
  staleFooter: (items) => ({footer: items.map((item) => `${item.kind}:${item.id}`)}), fadeSwap: (box, nodes) => swaps.push(nodes),
  statusCat: cat("status"), waitsCat: cat("waits"), sourceCat: cat("from"), sourceEntries: () => [], agentCat: cat("agent"), kindCat: cat("kind"), repoCat: cat("repo"),
  opFilterCats: () => [], bookmarkCat: cat("bookmarks"), sharedActive: () => 0, lifeActive: () => 0, setTaskQuery: (text) => queries.push(text),
  drawMatch: (force) => calls.push(`match ${force}`), drawInbox: () => calls.push("inbox"), drawHome: () => calls.push("home"), Funnel: {paint: () => calls.push("paint")},
};
sandbox.stored = (key, fallback) => (Object.hasOwn(sandbox.storage, key) ? JSON.parse(sandbox.storage[key]) : fallback);
sandbox.keep = (key, value) => {
  sandbox.storage[key] = JSON.stringify(value);
  return true;
};
vm.runInNewContext(`${input.code}
  const STORE = "@STORE@";
  out.boot = expiryView.hide;
  out.pure = {
    marked: [{blocked_kind: "expired"}, {blocked_kind: "approval_expired"}, {request: "expired"}, {status: "expired"}].map(Expiry.expired),
    unmarked: [{blocked_kind: "claude", expires: 1}, {request: "open", claude: true, expires: 1}, {status: "allowed", expires: 1}, {expires: 1}, {}, null, undefined, "expired", 5].map(Expiry.expired),
    shown: [Expiry.shown(false, {request: "expired"}), Expiry.shown(true, {request: "expired"}), Expiry.shown(true, {request: "open"}), Expiry.shown(true, undefined)],
    valid: [true, "true", 1, null, undefined, {}].map(Expiry.valid),
    label: [Expiry.label(0), Expiry.label(3)],
  };

  const card = (id, kind, extra) => ({id: kind + ":" + id, ref: id, kind, title: id, hash: "h-" + id, blocked: "", stale: false, agent: "Skills", ...extra});
  const deck = [
    card("a1", "ask"),
    card("q2", "ask", {blocked: "expired", blocked_kind: "expired", expires: 1}),
    card("a3", "ask", {blocked: "answer it there", blocked_kind: "claude", expires: 1}),
    card("r1", "operator", {blocked: "approval lapsed", blocked_kind: "approval_expired"}),
    card("d1", "decision", {blocked: "waits", blocked_kind: "queued"}),
  ];
  matchView.cards = deck;
  const ids = (list) => list.map((one) => one.id);
  state.inbox = [
    {kind: "ask", id: "q1", request: "open", ts: 50},
    {kind: "operator", id: "o1", request: "stale", ts: 10},
    {kind: "operator", id: "o2", request: "failed", job: {id: "j2"}, ts: 5},
    {kind: "operator", id: "x1", request: "open", answered: true, ts: 4},
  ];
  state.lapsed = [
    {kind: "ask", id: "q2", request: "expired", expires: 1, ts: 30},
    {kind: "ask", id: "q3", request: "open", claude: true, expires: 1, ts: 25},
    {kind: "decision", id: "d2", request: "expired", expires: 1, ts: 20},
  ];
  stream.entries = [
    {id: "e1", ts: 50, kind: "ask", agent: "Skills", ref: {id: "z1", status: "expired"}},
    {id: "e2", ts: 40, kind: "ask", agent: "Skills", ref: {id: "z2", status: "allowed"}},
    {id: "e3", ts: 30, kind: "radio", agent: "Skills"},
    {id: "e4", ts: 20, kind: "decision", agent: "Skills", ref: {id: "z4", status: "claude"}},
  ];
  const footer = () => swaps[swaps.length - 1].find((node) => node && node.footer).footer;
  const look = () => {
    drawStream();
    return {match: ids(showSplit(deck, new Set()).shown), inbox: requestItems().map(keyOf), expiredChip: requestsOf("expired").map(keyOf), stream: ids(streamRows(staleRequests())), footer: footer()};
  };
  expiryView.hide = false;
  out.off = look();
  expiryView.hide = true;
  out.on = look();

  expiryView.hide = false;
  out.general = generalCats().map((one) => one.id);
  const before = expiredCat();
  const pane = before.draw()[0];
  const toggle = pane.all().find((node) => node.attrs["data-pick"] === "expired:hide");
  out.catOff = {id: before.id, label: before.label, glyph: before.glyph, count: before.count, role: toggle.attrs.role, checked: toggle.checked, words: pane.textContent, tip: Boolean(pane.attrs["data-tip"])};
  calls.length = 0;
  const drawn = swaps.length;
  toggle.checked = true;
  toggle.fire("change");
  out.switched = {hide: expiryView.hide, stored: storage[STORE], calls: [...calls], streamDrawn: swaps.length - drawn};
  const after = expiredCat();
  out.catOn = {count: after.count, checked: after.draw()[0].all().find((node) => node.attrs["data-pick"] === "expired:hide").checked, words: after.draw()[0].textContent};
  const spec = filterSpec(() => ({id: "match", name: "Match"}), () => []);
  out.badgeOn = spec.active();
  spec.reset();
  out.cleared = {hide: expiryView.hide, stored: storage[STORE], queries: [...queries], badge: spec.active()};
`.replace("@STORE@", input.store), sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def piece(source: str, name: str) -> str:
    """Args:
        source: a page script.
        name: a top-level const or function of it.

    Returns:
        Its declaration, a const as var so the probe's later scripts see it.
    """
    found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
    if found is None:
        raise AssertionError(f"{name} not found")
    return found.group(0).replace(f"const {name} = ", f"var {name} = ")


def probed(changes: dict[str, tuple[str, str]] | None = None, stored: str | None = None) -> dict:
    """Args:
        changes: template name to (old, new), one replacement each, for the negative controls.
        stored: the JSON text this browser keeps for the entry, None for nothing stored.

    Returns:
        What PROBE found over Expiry, the Everywhere entry, the Match deck, Waits on Operator and the Stream.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if changes and name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    parts = [read(name) for name in (*MODULES, *WHOLE)]
    parts += [piece(read(name), one) for name, names in PIECES.items() for one in names]
    payload = {"code": "\n".join(parts), "storage": {} if stored is None else {STORE: stored}, "store": STORE}
    done = subprocess.run(["node", "-e", PROBE, json.dumps(payload)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestExpiryMark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_only_the_hubs_expired_marks_count_as_expired(self):
        self.assertEqual(self.data["pure"]["marked"], [True, True, True, True])

    def test_an_item_whose_expiry_is_unknown_is_not_expired(self):
        self.assertEqual(self.data["pure"]["unmarked"], [False] * 9)

    def test_negative_control_reading_a_passed_expires_time_as_expired_hides_the_dialog_open_in_claude(self):
        found = probed({"expiry.js": ("|| item.status === WORD;", "|| item.status === WORD || item.expires < 10;")})
        self.assertEqual(found["pure"]["unmarked"][:4], [True, True, True, True])
        self.assertIn("ask:a3", found["off"]["match"])
        self.assertNotIn("ask:a3", found["on"]["match"])

    def test_the_entry_hides_only_while_on_and_only_a_stored_true_turns_it_on(self):
        self.assertEqual(self.data["pure"]["shown"], [True, False, True, True])
        self.assertEqual(self.data["pure"]["valid"], [True, False, False, False, False, False])
        self.assertEqual(self.data["pure"]["label"], ["Expired: 0 hidden", "Expired: 3 hidden"])

    def test_the_stored_choice_holds_across_pages_and_reloads_and_anything_but_true_is_off(self):
        self.assertFalse(self.data["boot"])
        self.assertTrue(probed(stored="true")["boot"])
        self.assertFalse(probed(stored='"yes"')["boot"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestExpiryPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_off_every_page_lists_its_expired_items(self):
        found = self.data["off"]
        self.assertEqual(found["match"], ["ask:a1", "ask:q2", "ask:a3", "operator:r1", "decision:d1"])
        self.assertEqual(found["inbox"], ["ask:q1", "operator:o1", "operator:o2", "ask:q2", "ask:q3", "decision:d2"])
        self.assertEqual(found["expiredChip"], ["ask:q2", "decision:d2"])
        self.assertEqual(found["stream"], ["e1", "e2", "e3", "e4"])
        self.assertEqual(found["footer"], ["ask:q2", "decision:d2", "operator:o1"])

    def test_on_match_drops_the_expired_and_approval_expired_cards_and_keeps_the_one_open_in_claude(self):
        self.assertEqual(self.data["on"]["match"], ["ask:a1", "ask:a3", "decision:d1"])

    def test_on_waits_on_operator_lists_no_expired_request(self):
        self.assertEqual(self.data["on"]["inbox"], ["ask:q1", "operator:o1", "operator:o2", "ask:q3"])
        self.assertEqual(self.data["on"]["expiredChip"], [])

    def test_on_the_stream_drops_the_expired_entries_and_footer_rows_and_keeps_the_stale_one(self):
        self.assertEqual(self.data["on"]["stream"], ["e2", "e3", "e4"])
        self.assertEqual(self.data["on"]["footer"], ["operator:o1"])

    def test_negative_control_without_the_match_term_the_expired_cards_stay(self):
        found = probed({"page-match.js": (" && expiryShown(card);", ";")})
        self.assertEqual(found["on"]["match"], found["off"]["match"])

    def test_negative_control_without_the_inbox_term_the_expired_requests_stay(self):
        found = probed({"page-inbox.js": (" && expiryShown(item)", "")})
        self.assertEqual(found["on"]["expiredChip"], ["ask:q2", "decision:d2"])

    def test_negative_control_without_the_stream_terms_the_expired_entry_and_footer_rows_stay(self):
        found = probed({"page-stream.js": (" && expiryShown(entry.ref)", "")})
        self.assertIn("e1", found["on"]["stream"])
        found = probed({"page-stream.js": ("const footer = backlog.filter(expiryShown);", "const footer = backlog;")})
        self.assertEqual(found["on"]["footer"], ["ask:q2", "decision:d2", "operator:o1"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestExpiryEverywhere(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_everywhere_group_lists_expired_after_agents_and_before_kinds(self):
        self.assertEqual(self.data["general"], ["status", "waits", "from", "agent", "expired", "kind", "repo", "bookmarks"])

    def test_negative_control_without_its_registration_the_group_has_no_expired_entry(self):
        found = probed({"page-tasks-filter.js": ("expiredCat(), ", "")})
        self.assertNotIn("expired", found["general"])

    def test_off_the_entry_shows_its_switch_off_with_no_count(self):
        self.assertEqual(self.data["catOff"], {"id": "expired", "label": "Expired", "glyph": "bi-hourglass-bottom", "count": 0, "role": "switch", "checked": False, "words": "Expired: 0 hidden", "tip": True})

    def test_the_switch_stores_the_choice_and_redraws_every_page_that_lists_expired_items(self):
        self.assertEqual(self.data["switched"], {"hide": True, "stored": "true", "calls": ["match true", "inbox", "home", "paint"], "streamDrawn": 1})

    def test_on_the_entry_counts_each_expired_item_once_across_requests_and_cards(self):
        self.assertEqual(self.data["catOn"], {"count": 3, "checked": True, "words": "Expired: 3 hidden"})

    def test_on_it_adds_one_to_the_badge_and_clear_turns_it_off_and_stores_that(self):
        self.assertEqual(self.data["badgeOn"], 1)
        self.assertEqual(self.data["cleared"], {"hide": False, "stored": "false", "queries": [""], "badge": 0})

    def test_negative_control_without_the_badge_term_the_entry_adds_nothing(self):
        self.assertEqual(probed({"page-tasks-filter.js": (" + expiryActive()", "")})["badgeOn"], 0)

    def test_negative_control_a_clear_that_skips_it_leaves_it_on(self):
        found = probed({"page-tasks-filter.js": ('    setTaskQuery("");\n    expiryReset();\n', '    setTaskQuery("");\n')})
        self.assertEqual((found["cleared"]["hide"], found["cleared"]["badge"]), (True, 1))


if __name__ == "__main__":
    unittest.main()
