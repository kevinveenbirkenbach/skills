"""Exercise requirement 155: label chips in GitHub's colour, red blocking labels, the open threads chip and the Merge warnings."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from github_support import ALL_ON, Recorded, sampler, write_settings
from hub_support import HUB
from kvb_orchestrator import github, settings
from kvb_orchestrator.errors import ToolError

TEMPLATES = HUB / "templates"
NOW = 1_800_000_000
HEAD = "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d"
CORE_PR = "https://github.com/infinito-nexus/core/pull/101"
THREADS = {"nodes": [{"isResolved": False}, {"isResolved": True}, {"isResolved": False}]}
LABELS = {"nodes": [{"name": "blocked", "color": "D73A4A"}, {"name": "docs", "color": "0075ca"}, {"name": "odd", "color": "red"}]}
UNIT = r"""
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const G = require(`${input.dir}/github.js`);
const A = require(`${input.dir}/githubactions.js`);
const M = require(`${input.dir}/githubmatch.js`);
const blocked = {labels: ["blocked", "docs"], label_colors: {blocked: "d73a4a", docs: "0075ca"}, open_threads: 0};
const out = {
  chips: G.labelChips(blocked, input.blocking),
  inks: ["fef2c0", "000000", "ffffff", "0e8a16"].map(G.inkOf),
  noColor: G.labelChips({labels: ["x"], label_colors: {x: "zzzzzz"}}, []),
  blockingOf: G.blockingOf(["WIP", " Do Not Merge ", "docs", "blocked-ish"], input.blocking),
  noList: G.blockingOf(["blocked"], null),
  threads: [0, 1, 2, -1, null].map(G.threadsWords),
  warnBlocked: A.mergeWarnings({labels: ["blocked", "Do not merge", "docs"], open_threads: 0}, input.blocking),
  warnThreads: A.mergeWarnings({labels: ["docs"], open_threads: 2}, input.blocking),
  warnBoth: A.mergeWarnings({labels: ["wip"], open_threads: 1}, input.blocking),
  warnClean: A.mergeWarnings({labels: ["docs"], open_threads: 0}, input.blocking),
  question: A.mergeQuestion({task: "o/r#7"}, ["Blocking label: blocked"]),
  cards: input.view ? G.rowsOf(input.view).map(M.cardOf).map((card) => ({id: card.id, labels: card.labels, label_colors: card.label_colors, open_threads: card.open_threads})) : [],
};
console.log(JSON.stringify(out));
"""
PAGE = r"""
const vm = require("vm");
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const make = (tag, attrs, children) => {
  const node = {tag, attrs: attrs || {}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false), listeners: {...((attrs && attrs.on) || {})}};
  node.addEventListener = (type, run) => { node.listeners[type] = run; };
  return node;
};
const textOf = (node) => (node && typeof node === "object" ? node.children.map(textOf).join("") : String(node));
const log = {proofs: [], toasts: [], asked: []};
let answer = true;
const context = {
  console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, Promise, encodeURIComponent, URLSearchParams,
  Ambience: require(`${input.dir}/ambience.js`),
  h: (tag, attrs, ...children) => make(tag, attrs, children), icon: (name) => make("svg", {"data-icon": name}, []), named: (label, hint) => ({title: hint, "aria-label": label}),
  pill: (text, tone) => make("span", {class: "pill", "data-tone": tone}, [text]), revealed: String, nowSeconds: () => 1800000000, ui: {offline: false},
  tinted: (node, name, value) => Object.assign(node, value ? {tint: {[name]: value}} : {}),
  btn: (label, cls, run) => make("button", {class: cls, on: {click: run}}, [label]), Shortcuts: {hint: (id, text) => text},
  toast: (title, lines) => log.toasts.push([title, lines]),
  proofFor: async (items) => { log.proofs.push(items.map((one) => one.action)); return {proof: {}}; },
  sendJson: async () => ({ok: true, data: {}}), fail: () => ["failed"], fetch: async () => ({ok: false}),
  drawTasks: () => {}, drawGithubPanel: () => {}, drawMatch: () => {}, drawSkips: () => {},
  marksOf: () => [], judgedOf: (card) => new Map(card.files.map((file) => [file.path, "fine"])),
  settings: {skips: [], blocking_labels: input.blocking},
  window: {confirm: (question) => { log.asked.push(question); return answer; }, open: () => {}, setTimeout: () => 0},
};
vm.createContext(context);
vm.runInContext(input.sources.join("\n") + "\nglobalThis.probe = {githubPills, githubMerge, githubAccept, githubBlockingOf};", context);
const P = context.probe;
const flush = async () => { for (let turn = 0; turn < 5; turn += 1) await new Promise((done) => setTimeout(done, 0)); };
const files = [{path: "a.yml", status: "M", additions: 1, deletions: 1}];
const pr = (extra) => ({id: "gh:o/r#7", task: "o/r#7", kind: "pr", repo: "o/r", number: 7, title: "Pin", sha: input.head, checks: "SUCCESS", draft: false, waits: [], review: "",
  labels: [], label_colors: {}, open_threads: 0, files, changed: files.length, base: "main", ...extra});
const blocked = pr({labels: ["blocked", "docs"], label_colors: {blocked: "d73a4a", docs: "0075ca"}});
const threaded = pr({open_threads: 2});
const run = async (step, card, said) => {
  for (const key of Object.keys(log)) log[key] = [];
  answer = said;
  await step(card);
  await flush();
  return {asked: log.asked, proofs: log.proofs, toasts: log.toasts.map(([title]) => title)};
};
(async () => {
  const chips = (card) => P.githubPills(card).filter((node) => node && /gh-label|gh-threads/.test(node.attrs.class)).map((node) => ({
    text: textOf(node), cls: node.attrs.class, tone: node.attrs["data-tone"], blocking: node.attrs["data-blocking"], ink: node.attrs["data-ink"] || "", tint: node.tint || {},
  }));
  const out = {
    blockedChips: chips(blocked), threadChips: chips(threaded), cleanChips: chips(pr({})),
    mergeBlockedNo: await run(P.githubMerge, blocked, false), mergeBlockedYes: await run(P.githubMerge, blocked, true),
    mergeThreads: await run(P.githubMerge, threaded, true), mergeClean: await run(P.githubMerge, pr({labels: ["docs"]}), true),
    acceptBlockedNo: await run(P.githubAccept, blocked, false), acceptClean: await run(P.githubAccept, pr({}), true),
    typed: P.githubBlockingOf(" blocked, WIP,, wip , Do not merge ,blocked"),
  };
  console.log(JSON.stringify(out));
})();
"""


def node(script: str, payload: dict) -> dict:
    done = subprocess.run(["node", "-e", script], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def unit(view: dict | None) -> dict:
    return node(UNIT, {"dir": str(TEMPLATES), "blocking": github.BLOCKING, "view": view})


def page(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: file name -> (old, new) text replaced once before the probe runs, a negative control by mutation.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    return node(PAGE, {"dir": str(TEMPLATES), "blocking": github.BLOCKING, "head": HEAD, "sources": [read(name) for name in ("signitems.js", "github.js", "githubactions.js", "page-github.js")]})


class TestSampler(unittest.TestCase):
    def test_open_threads_counts_only_the_unresolved_review_threads(self):
        self.assertEqual(sampler.open_threads({"reviewThreads": THREADS}), 2)
        self.assertEqual(sampler.open_threads({"reviewThreads": {"nodes": [{"isResolved": True}]}}), 0)
        self.assertEqual(sampler.open_threads({}), 0)

    def test_negative_control_counting_every_thread_counts_the_resolved_one_too(self):
        self.assertEqual(len(THREADS["nodes"]), 3)
        self.assertNotEqual(sampler.open_threads({"reviewThreads": THREADS}), len(THREADS["nodes"]))

    def test_label_colors_keep_the_six_hex_digits_lower_cased_and_drop_a_malformed_one(self):
        self.assertEqual(sampler.label_colors({"labels": LABELS}), {"blocked": "d73a4a", "docs": "0075ca"})

    def test_the_detail_query_asks_label_colours_and_the_review_threads_within_one_connection(self):
        query = sampler.details(["x"])["query"]
        self.assertIn("labels(first: 10) { nodes { name color } }", query)
        self.assertIn(f"reviewThreads(first: {sampler.THREADS_LIMIT}) {{ nodes {{ isResolved }} }}", query)
        self.assertEqual(query.count("reviewThreads"), 1)


class TestSetting(unittest.TestCase):
    def test_the_default_blocking_labels_are_blocked_do_not_merge_and_wip(self):
        self.assertEqual(settings.SETTINGS["blocking_labels"], ["blocked", "do not merge", "wip"])
        self.assertEqual(settings.valid_settings(settings.SETTINGS)["blocking_labels"], ["blocked", "do not merge", "wip"])
        self.assertIn("blocking_labels", settings.LATE)

    def test_labels_are_trimmed_and_an_empty_list_is_allowed(self):
        self.assertEqual(github.blocking_setting([" hold ", "WIP"]), ["hold", "WIP"])
        self.assertEqual(github.blocking_setting([]), [])

    def test_negative_control_duplicates_regardless_of_case_long_or_multiline_labels_are_refused(self):
        for raw in (["wip", "WIP"], ["x" * 51], ["a\nb"], [""], "wip", [3], ["l"] * 21):
            with self.subTest(raw=raw), self.assertRaises(ToolError):
                github.blocking_setting(raw)


class TestChips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = unit(None)

    def test_a_pr_labelled_blocked_and_docs_shows_two_chips_blocked_tinted_red(self):
        self.assertEqual(self.data["chips"], [
            {"name": "blocked", "color": "d73a4a", "ink": "light", "blocking": True},
            {"name": "docs", "color": "0075ca", "ink": "light", "blocking": False},
        ])

    def test_the_ink_follows_the_better_contrast_of_the_label_colour(self):
        self.assertEqual(self.data["inks"], ["dark", "light", "dark", "light"])

    def test_a_label_without_a_valid_colour_keeps_its_chip_without_one(self):
        self.assertEqual(self.data["noColor"], [{"name": "x", "color": "", "ink": "", "blocking": False}])

    def test_blocking_labels_match_regardless_of_case_and_surrounding_space_but_never_partly(self):
        self.assertEqual(self.data["blockingOf"], ["WIP", " Do Not Merge "])
        self.assertEqual(self.data["noList"], [])

    def test_the_threads_chip_names_the_count_and_is_absent_at_zero(self):
        self.assertEqual(self.data["threads"], ["", "1 open thread", "2 open threads", "", ""])

    def test_merge_warnings_name_the_blocking_labels_and_the_open_thread_count(self):
        self.assertEqual(self.data["warnBlocked"], ["Blocking labels: blocked, Do not merge"])
        self.assertEqual(self.data["warnThreads"], ["2 open threads on GitHub"])
        self.assertEqual(self.data["warnBoth"], ["Blocking label: wip", "1 open thread on GitHub"])
        self.assertEqual(self.data["warnClean"], [])
        self.assertEqual(self.data["question"], "Merge o/r#7 anyway?\nBlocking label: blocked")


class TestCardData(unittest.TestCase):
    def test_stubbed_gh_labels_and_thread_counts_reach_the_served_item_and_the_match_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out, sources = root / "github", root / "sources.json"
            out.mkdir()
            write_settings(sources, ALL_ON)
            run = Recorded(0, "")
            run.nodes["core_review"] = {**run.nodes["core_review"], "labels": LABELS, "reviewThreads": THREADS}
            written = sampler.sample(out, sources, run, NOW)
            view = github.served(out, "")
        raw = next(row for row in written["prs"] if row["url"] == CORE_PR)
        self.assertEqual((raw["labels"], raw["label_colors"], raw["open_threads"]), (["blocked", "docs", "odd"], {"blocked": "d73a4a", "docs": "0075ca"}, 2))
        served = next(row for row in view["prs"] if row["url"] == CORE_PR)
        self.assertEqual((served["label_colors"], served["open_threads"]), ({"blocked": "d73a4a", "docs": "0075ca"}, 2))
        self.assertTrue(all(row["open_threads"] == 0 for row in view["prs"] if row["url"] != CORE_PR))
        self.assertTrue(all("open_threads" not in row and row["label_colors"] == {} for row in view["issues"]))
        card = next(card for card in unit(view)["cards"] if card["id"] == "gh:infinito-nexus/core#101")
        self.assertEqual(card, {"id": "gh:infinito-nexus/core#101", "labels": ["blocked", "docs", "odd"], "label_colors": {"blocked": "d73a4a", "docs": "0075ca"}, "open_threads": 2})

    def test_negative_control_the_hub_drops_a_colour_of_a_label_the_item_lacks_and_a_negative_thread_count(self):
        raw = {"url": CORE_PR, "repo": "infinito-nexus/core", "number": 101, "labels": ["docs"], "label_colors": {"docs": "0075ca", "ghost": "ffffff", "bad": "XYZ"}, "open_threads": -4}
        shown = github.entry(raw, "pr", "")
        self.assertEqual((shown["label_colors"], shown["open_threads"]), ({"docs": "0075ca"}, 0))


class TestPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page({})

    def test_the_card_head_shows_the_label_chips_in_their_colour_and_blocked_red(self):
        self.assertEqual(self.data["blockedChips"], [
            {"text": "blocked", "cls": "pill gh-label", "tone": "bad", "blocking": "true", "ink": "light", "tint": {"--label": "#d73a4a"}},
            {"text": "docs", "cls": "pill gh-label", "tone": "neutral", "blocking": "false", "ink": "light", "tint": {"--label": "#0075ca"}},
        ])

    def test_two_open_threads_show_a_chip_and_none_shows_no_chip(self):
        self.assertEqual([chip["text"] for chip in self.data["threadChips"]], ["2 open threads"])
        self.assertEqual(self.data["cleanChips"], [])

    def test_merge_on_a_blocked_pr_asks_first_naming_the_label_and_a_no_sends_nothing(self):
        found = self.data["mergeBlockedNo"]
        self.assertEqual(len(found["asked"]), 1)
        self.assertIn("blocked", found["asked"][0])
        self.assertEqual((found["proofs"], found["toasts"]), ([], ["Merge: not sent"]))

    def test_merge_warns_but_never_blocks_a_yes_signs_the_merge(self):
        found = self.data["mergeBlockedYes"]
        self.assertEqual((len(found["asked"]), found["proofs"]), (1, [["merge"]]))

    def test_merge_on_a_pr_with_open_threads_asks_first_naming_the_count(self):
        found = self.data["mergeThreads"]
        self.assertEqual(found["asked"], ["Merge o/r#7 anyway?\n2 open threads on GitHub"])
        self.assertEqual(found["proofs"], [["merge"]])

    def test_merge_on_a_clean_pr_asks_nothing(self):
        self.assertEqual((self.data["mergeClean"]["asked"], self.data["mergeClean"]["proofs"]), ([], [["merge"]]))

    def test_approve_and_merge_on_a_blocked_pr_asks_and_a_no_keeps_the_approve_only(self):
        found = self.data["acceptBlockedNo"]
        self.assertEqual((len(found["asked"]), found["proofs"]), (1, [["approve"]]))
        self.assertIn("Merge left out: approve only", found["toasts"])
        self.assertEqual((self.data["acceptClean"]["asked"], self.data["acceptClean"]["proofs"]), ([], [["approve", "merge"]]))

    def test_the_typed_blocking_labels_keep_the_first_spelling_of_each(self):
        self.assertEqual(self.data["typed"], ["blocked", "WIP", "Do not merge"])

    def test_negative_control_without_the_warnings_merge_never_asks(self):
        found = page({"githubactions.js": ("    return [...(labels.length ?", "    return [] || [...(labels.length ?")})
        self.assertEqual((found["mergeBlockedNo"]["asked"], found["mergeBlockedNo"]["proofs"]), ([], [["merge"]]))

    def test_the_templates_hold_no_inline_style_and_no_jinja_delimiters(self):
        for name in ("github.js", "githubactions.js", "page-github.js", "githubmatch.js"):
            text = (TEMPLATES / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                for token in ("{{", "{%", "{#", "style=", ".style.", chr(0x2014)):
                    self.assertNotIn(token, text)


if __name__ == "__main__":
    unittest.main()
