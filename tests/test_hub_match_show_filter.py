"""Exercise requirement 097: the Show filter of Match's context menu over card kinds and states."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

CONTEXT = HUB / "templates" / "page-context.js"
MATCH_NAMES = (
    "MATCH_KINDS", "MATCH_STAMPS", "MATCH_PAGE", "MATCH_TILE", "HIDDEN_CARDS", "lapsedCard", "greyStamp", "MATCH_SHOWS", "SHOW_GROUPS", "SHOW_STATES", "showState", "SHARED_CARD_KEYS", "sharedShown", "shownCard",
    "hiddenWords", "allHiddenWords", "waitsHidden", "matchWidget", "matchHidden", "veilsShown", "cardKey", "decisionOf", "showSplit", "showCounts", "matchFunnelItems", "toggleShow", "showAll",
    "matchShowItems", "decided", "unreleasable", "risky", "releasePlan",
)
REGISTERED = re.compile(r"^  \[MATCH_PAGE, MATCH_TILE\]\.forEach\(.*\);$", re.MULTILINE)
TEMPLATES = HUB / "templates"
MODULES = ("kanban-marks.js", "kanban.js", "github.js", "taskquery.js", "githubmatch.js", "view-store.js", "funnel.js")
CONTEXT_NAMES = ("CTX_MATCH", "CTX_LIMITS", "ctxOwn", "ctxSections", "ctxItem", "ctxRun")
PROBE = r"""
const vm = require("vm");
const sandbox = {
  RELEASE: "release",
  STORE: {hiddenCards: "kvb-orchestrator.match-hidden-cards"},
  storage: {},
  document: {getElementById: () => ({textContent: JSON.stringify({funnel: {widgets: {}}})})},
  setTimeout: () => 0,
  clearTimeout: () => null,
  matchView: {cards: null, order: [], decisions: new Map(), history: []},
  taskView: {q: ""},
  taskQueryContext: () => ({me: "Operator", stale: () => false, running: () => false}),
  refusedIds: new Map(),
  expiredWords: () => "expired 20:41, 3 minutes ago",
  draws: 0,
  closes: 0,
  out: {},
  ctxMenu: {checks: []},
  ctxFound: () => [],
  paletteItems: () => [],
  Nav: {TABS: [], tabOf: () => ""},
  ui: {screen: "match"},
  revealed: (text) => text,
  icon: () => null,
  face: () => null,
  named: (label, hint) => ({title: hint, "aria-label": label}),
};
sandbox.stored = (key, fallback) => (Object.hasOwn(sandbox.storage, key) ? JSON.parse(sandbox.storage[key]) : fallback);
sandbox.keep = (key, value) => {
  sandbox.storage[key] = JSON.stringify(value);
  return true;
};
sandbox.drawMatch = () => {
  sandbox.draws += 1;
};
sandbox.ctxClose = () => {
  sandbox.closes += 1;
};
sandbox.h = (tag, attrs, ...children) => ({tag, attrs: {...attrs}, children, setAttribute(name, value) { this.attrs[name] = value; }});
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const card = (id, kind, extra) => ({id: kind + ":" + id, ref: id, kind, entry: kind === "commit" ? "review" : kind, title: id, hash: "h-" + id, blocked: "", stale: false, ...extra});
  const deck = [
    card("c1", "commit"),
    card("c2", "commit", {stale: true, stale_reason: "tree moved"}),
    card("m1", "command", {blocked: "runs", blocked_kind: "running"}),
    card("a1", "ask"),
    card("a2", "ask", {blocked: "expired", blocked_kind: "expired"}),
    card("a3", "ask", {blocked: "answer it there", blocked_kind: "claude"}),
    card("d1", "decision", {blocked: "waits", blocked_kind: "queued"}),
    card("r1", "rule", {blocked: "held", blocked_kind: "other"}),
  ];
  const ids = (cards) => cards.map((one) => one.id);
  const setShow = (list) => ViewStore.start({funnel: {widgets: {"tasks/match": {show: list}}}});
  const shownList = () => (ViewStore.get("funnel.widgets")["tasks/match"] || {}).show || [];
  ViewStore.on("funnel.widgets", () => drawMatch(true));
  draws = 0;
  out.before = matchShowItems();
  matchView.cards = deck;
  out.counts = showCounts(deck);
  out.states = deck.map(showState);
  const items = matchShowItems();
  out.items = items.map((item) => [item.label, item.hint, typeof item.checked === "function" ? item.checked() : null]);
  items.find((item) => item.label === "Ask").run();
  out.askOff = {stored: shownList(), draws, checked: items.map((item) => (item.checked ? item.checked() : null))};
  const split = showSplit(deck, matchHidden());
  out.askSplit = {shown: ids(split.shown), hidden: split.hidden, words: hiddenWords(split.hidden)};
  setShow(["stale", "greyed"]);
  out.stateSplit = ids(showSplit(deck, matchHidden()).shown);
  setShow(["ask", "bogus", 5, null]);
  out.cleaned = [...matchHidden()];
  ViewStore.start({funnel: {widgets: {"tasks/match": {show: {ask: true}}}}});
  out.notList = [...matchHidden()];
  setShow(["commit", "command", "ask", "decision", "rule", HIDDEN_CARDS]);
  const none = showSplit(deck, matchHidden());
  out.allHidden = {shown: none.shown.length, hidden: none.hidden, words: allHiddenWords(none.hidden), one: allHiddenWords(1)};
  const drawn = draws;
  matchShowItems().find((item) => item.label === "Show all").run();
  out.showAll = {stored: shownList(), hidden: [...matchHidden()], drew: draws - drawn};
  const warnOf = (list, cards) => {
    setShow(list);
    matchView.waits = waitsHidden(showSplit(cards, new Set()).open, matchHidden());
    return [Funnel.warned(["tasks/match"]), Funnel.count(["tasks/match"])];
  };
  out.waits = {commit: warnOf(["commit"], deck), none: warnOf([], deck), stale: warnOf(["stale"], deck)};
  setShow(["ask"]);
  matchView.decisions.set("ask:a1", {verdict: "accept", feedback: "", label: "", hash: "h-a1", card: deck[3], risk: false});
  const kept = showSplit(deck, matchHidden());
  const picked = decided(deck);
  const plan = releasePlan(picked);
  out.decidedHidden = {open: ids(kept.open).includes("ask:a1"), hidden: kept.hidden, onRelease: picked.map(([one]) => one.id), rest: plan.rest.map(([one]) => one.id)};
  out.counted = showCounts(kept.open).ask;
  const inside = {closest: (selector) => (selector === CTX_MATCH ? {} : null)};
  const outside = {closest: () => null};
  out.sections = {inside: ctxSections(inside).map((section) => [section.scope, section.title, section.items.length]), outside: ctxSections(outside).map((section) => section.scope)};
  const show = ctxSections(inside)[0].items;
  const nodes = show.map(ctxItem);
  out.nodes = nodes.map((node) => [node.attrs.role, node.attrs["aria-checked"] === undefined ? null : node.attrs["aria-checked"]]);
  const closed = closes;
  ctxRun(show.find((item) => item.label === "Commit"));
  out.ticked = {closes: closes - closed, commit: nodes[0].attrs["aria-checked"], ask: nodes[2].attrs["aria-checked"], stored: shownList()};
  ctxRun(show.find((item) => item.label === "Show all"));
  out.closedOnShowAll = closes - closed;
  const gh = (id, kind) => ({id: "gh:" + id, ref: id, kind, github: true, source: "github", title: id, hash: "1", blocked: "", stale: false});
  matchView.decisions.clear();
  const mixed = [deck[0], deck[3], gh("core#1", "pr"), gh("core#2", "issue")];
  out.sourceCounts = Object.fromEntries(["agents", "prs", "issues", "commit", "ask"].map((key) => [key, showCounts(mixed)[key]]));
  const only = (hidden) => {
    setShow(hidden);
    return ids(showSplit(mixed, matchHidden()).shown);
  };
  out.sources = {noPrs: only(["prs"]), agentsOff: only(["agents"]), onlyIssues: only(["agents", "prs"]), none: only(["agents", "prs", "issues"]), all: only([])};
  setShow(["prs"]);
  matchView.counts = showCounts(mixed);
  const groups = [];
  Funnel.items("tasks/match", "show").forEach((item) => {
    const group = groups.find(([name]) => name === item.group) || groups[groups.push([item.group, []]) - 1];
    group[1].push([item.id, String(item.on)]);
  });
  out.panel = groups;
  out.tile = Funnel.items("panel:tasks/match", "show").filter((item) => item.on !== item.fallback).map((item) => item.id);
  out.count = [Funnel.count(["tasks/match"]), Funnel.count(["panel:tasks/match"])];
  setShow([]);
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: template name to (old, new), one replacement each, for the negative controls.

    Returns:
        What PROBE found over the 128 modules and the Show filter of page-match.js.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    modules = "\n".join(read(name) for name in MODULES)
    match = read("page-match.js")
    registered = REGISTERED.search(match)
    if registered is None:
        raise AssertionError("page-match.js lost the Show section of the Match funnels")
    script = f"{modules}\n{extracted(match, MATCH_NAMES)}\n{registered.group(0)}\n{extracted(CONTEXT.read_text(encoding='utf-8'), CONTEXT_NAMES)}"
    done = subprocess.run(["node", "-e", PROBE, script], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def extracted(source: str, names: tuple[str, ...]) -> str:
    parts = []
    for name in names:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


class TestMatchShowFilter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_no_show_items_before_the_first_fetch(self):
        self.assertEqual(self.data["before"], [])

    def test_every_card_counts_once_for_its_kind_once_for_its_state_and_once_for_its_source(self):
        self.assertEqual(self.data["counts"], {"commit": 2, "command": 1, "ask": 3, "decision": 1, "rule": 1, "expired": 2, "stale": 1, "greyed": 3, "agents": 8, "prs": 0, "issues": 0})
        self.assertEqual(self.data["states"], ["", "stale", "greyed", "", "expired", "expired", "greyed", "greyed"])

    def test_the_menu_lists_eleven_ticked_checkboxes_with_their_counts_then_show_all(self):
        self.assertEqual(self.data["items"], [
            ["Commit", "2", True], ["Command", "1", True], ["Ask", "3", True], ["Decision", "1", True], ["Rule", "1", True],
            ["Expired", "2", True], ["Stale", "1", True], ["Greyed", "3", True], ["Agents", "8", True], ["GitHub PRs", "0", True], ["GitHub issues", "0", True],
            ["Show all", "every kind and state", None],
        ])

    def test_unticking_ask_is_remembered_and_redraws(self):
        found = self.data["askOff"]
        self.assertEqual(found["stored"], ["ask"])
        self.assertEqual(found["draws"], 1)
        self.assertEqual(found["checked"], [True, True, False, True, True, True, True, True, True, True, True, None])

    def test_a_hidden_kind_leaves_the_deck_and_the_head_counts_it(self):
        self.assertEqual(self.data["askSplit"], {"shown": ["commit:c1", "commit:c2", "command:m1", "decision:d1", "rule:r1"], "hidden": 3, "words": "3 hidden"})

    def test_a_hidden_state_leaves_the_deck_whatever_the_kind(self):
        self.assertEqual(self.data["stateSplit"], ["commit:c1", "ask:a1", "ask:a2", "ask:a3"])

    def test_unknown_or_malformed_stored_values_are_ignored(self):
        self.assertEqual(self.data["cleaned"], ["ask"])
        self.assertEqual(self.data["notList"], [])

    def test_with_every_card_hidden_the_empty_state_names_the_count(self):
        self.assertEqual(self.data["allHidden"], {"shown": 0, "hidden": 8, "words": "8 cards hidden by your filter", "one": "1 card hidden by your filter"})

    def test_a_hidden_kind_with_a_waiting_card_turns_the_funnel_amber_with_its_count(self):
        self.assertEqual(self.data["waits"], {"commit": [1, 1], "none": [0, 0], "stale": [0, 1]})

    def test_negative_control_without_the_warn_hook_the_funnel_stays_plain(self):
        found = probed({"page-match.js": ("warn: () => matchView.waits", "warn: () => 0")})
        self.assertEqual(found["waits"]["commit"], [0, 1])

    def test_show_all_clears_the_filter_keeps_the_hidden_cards_switch_and_redraws_once(self):
        self.assertEqual(self.data["showAll"], {"stored": ["hidden-cards"], "hidden": [], "drew": 1})

    def test_a_decided_card_that_gets_hidden_stays_on_the_release_card_and_releases(self):
        found = self.data["decidedHidden"]
        self.assertFalse(found["open"])
        self.assertEqual(found["hidden"], 2)
        self.assertIn("ask:a1", found["onRelease"])
        self.assertIn("ask:a1", found["rest"])
        self.assertEqual(self.data["counted"], 2)

    def test_the_show_section_follows_the_element_items_only_inside_match(self):
        self.assertEqual(self.data["sections"]["inside"], [["match-show", "Show", 12]])
        self.assertEqual(self.data["sections"]["outside"], [])

    def test_a_show_checkbox_is_a_menuitemcheckbox_and_keeps_the_menu_open(self):
        self.assertEqual(self.data["nodes"][:11], [["menuitemcheckbox", "true"]] * 2 + [["menuitemcheckbox", "false"]] + [["menuitemcheckbox", "true"]] * 8)
        self.assertEqual(self.data["nodes"][11], ["menuitem", None])
        self.assertEqual(self.data["ticked"], {"closes": 0, "commit": "false", "ask": "false", "stored": ["ask", "commit"]})
        self.assertEqual(self.data["closedOnShowAll"], 1)


class TestMatchSourceFilter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_each_card_counts_for_its_source(self):
        self.assertEqual(self.data["sourceCounts"], {"agents": 2, "prs": 1, "issues": 1, "commit": 1, "ask": 1})

    def test_unticking_github_prs_leaves_the_agent_cards_and_the_issues(self):
        found = self.data["sources"]
        self.assertEqual(found["noPrs"], ["commit:c1", "ask:a1", "gh:core#2"])
        self.assertEqual(found["agentsOff"], ["gh:core#1", "gh:core#2"])
        self.assertEqual(found["onlyIssues"], ["gh:core#2"])
        self.assertEqual(found["none"], [])
        self.assertEqual(found["all"], ["commit:c1", "ask:a1", "gh:core#1", "gh:core#2"])

    def test_the_funnel_show_section_groups_source_kind_and_state_items_on_while_shown(self):
        self.assertEqual([title for title, _ in self.data["panel"]], ["Source", "Kind", "State", "Cards"])
        self.assertEqual(self.data["panel"][0][1], [["agents", "true"], ["prs", "false"], ["issues", "true"]])
        self.assertEqual([key for key, _ in self.data["panel"][1][1]], ["commit", "command", "ask", "decision", "rule"])
        self.assertEqual(self.data["panel"][3][1], [["hidden-cards", "false"]])

    def test_the_home_tile_keeps_its_own_show_state_and_the_count_covers_its_widget_only(self):
        self.assertEqual(self.data["tile"], [])
        self.assertEqual(self.data["count"], [1, 0])

    def test_negative_control_without_the_source_term_unticked_prs_stay_in_the_deck(self):
        found = probed({"page-match.js": (" && GitHubMatch.sourceShown(card, hidden) && sharedShown(card);", " && sharedShown(card);")})
        self.assertIn("gh:core#1", found["sources"]["noPrs"])

    def test_negative_control_a_from_term_that_ignores_the_kind_keeps_the_prs_under_only_issues(self):
        found = probed({"github.js": ('issues: (row) => sourceOf(row) === "github" && row.kind === "issue",', 'issues: (row) => sourceOf(row) === "github",')})
        self.assertEqual(found["sources"]["onlyIssues"], ["gh:core#1", "gh:core#2"])


if __name__ == "__main__":
    unittest.main()
