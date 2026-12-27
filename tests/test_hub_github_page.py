"""Exercise requirement 124 B: the GitHub source of the Tasks list, the Home tile and the Resources panel over the recorded answers."""

from __future__ import annotations

import datetime
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from github_support import ALL_ON, Recorded, sampler, write_settings
from hub_support import HUB
from kvb_orchestrator import github

TEMPLATES = HUB / "templates"
NOW = 1_800_000_000
MIG = "https://mig.example"
PROBE = r"""
const vm = require("vm");
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const context = {console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, encodeURIComponent, URLSearchParams, require: (name) => require(require("path").join(input.dir, name))};
vm.createContext(context);
vm.runInContext(input.sources.join("\n") + "\nglobalThis.mods = {GitHubInbox, TaskQuery};", context);
const {GitHubInbox: G, TaskQuery: Q} = context.mods;
const view = input.view;
const rows = G.rowsOf(view);
const tasks = [{task: "work/a", title: "Agent work", kind: "task", worker: "Main", repo: "skills", branch: "-", workdir: "-", objective: "-", status: "running", ended: false, open_work: [], roles: {}}];
const ctx = {me: "Operator", stale: () => false, running: () => false};
const pick = (text) => [...tasks, ...rows].filter((row) => Q.matches(Q.parse(text), row, ctx)).map((row) => row.task);
const out = {
  tasks: rows.map((row) => row.task),
  kinds: rows.map((row) => row.kind),
  links: rows.map((row) => [row.task, row.url, row.mig]),
  prs: pick("from:prs"), issues: pick("from:issues"), agents: pick("from:agents"), github: pick("from:github"), both: pick("from:agents,issues"),
  notPrs: pick("-from:prs"), repoPrs: pick("from:prs repo:infinito-nexus/core"), all: pick(""), text: pick("from:github Mastodon"),
  bad: Q.parse("from:mars").errors.map((error) => error.error),
  stats: G.stats(view, input.now), empty: G.stats(null, input.now),
  ages: [G.ageText(null), G.ageText(30), G.ageText(7200), G.ageText(3 * 86400 + 5)],
  series: G.series([[100, 1, 2, 1, 40], [50, 3, 4, 0, 0], ["x"], [300, 1, 1, 1, 1], [200, 2, 2, 2, 20]], {from: 0, to: 250}),
  noMig: G.migLink({kind: "pr", head: "x", mig: ""}),
  issueMig: G.migLink({kind: "issue", mig: "https://m.example"}),
};
console.log(JSON.stringify(out));
"""


PAGE_PROBE = r"""
const vm = require("vm");
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const make = (tag, attrs, children) => ({tag, attrs: attrs || {}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false), listeners: (attrs && attrs.on) || {}});
const walk = (node) => (node && typeof node === "object" ? [node, ...node.children.flatMap(walk)] : []);
const textOf = (node) => (node && typeof node === "object" ? node.children.map(textOf).join("") : String(node));
const log = {went: [], adopted: []};
const context = {
  console, JSON, Math, Date, Object, Array, String, Number, Boolean, Map, Set, RegExp, Error, encodeURIComponent, URLSearchParams,
  require: (name) => require(require("path").join(input.dir, name)),
  h: (tag, attrs, ...children) => make(tag, attrs, children), s: (tag, attrs, ...children) => make(tag, attrs, children),
  icon: (name) => make("svg", {"data-icon": name}, []), named: (label, hint) => ({title: hint || label, "aria-label": label}),
  pill: (text, tone) => make("span", {class: "pill", "data-tone": tone}, [text]), counter: (value) => make("span", {class: "count"}, [String(value)]),
  tinted: (node, name, value) => Object.assign(node, value ? {tint: {[name]: value}} : {}),
  when: (ts) => make("time", {"data-ts": ts}, ["ago"]), emptyState: (title, text) => make("div", {class: "empty"}, [title, text]),
  revealed: String, commandChip: (text) => make("code", {class: "cmd-chip"}, [text]), absolute: {format: () => "d"}, stampOf: (t) => new Date(t * 1000), nowSeconds: () => input.now,
  taskView: {q: input.q}, taskQueryContext: () => ({me: "Operator", stale: () => true, running: () => true}),
  adoptTaskQuery: (text) => log.adopted.push(text), go: (screen, view) => log.went.push([screen, view]), ui: {offline: false},
  filterCat: (key, label, name, entries) => ({key, label, entries}),
  settings: {skips: []}, STORE: {githubRead: "kvb-orchestrator.github-read"}, stored: (key, fallback) => fallback, state: {}, faceArts: [],
};
vm.createContext(context);
vm.runInContext(input.sources.join("\n") + "\nglobalThis.probe = {githubView, shownGithub, githubItem, githubSection, githubSummary, sourceCat};", context);
const P = context.probe;
const out = {};
out.waitTile = textOf(P.githubSummary());
P.githubView.data = input.view;
const shown = P.shownGithub();
out.shown = shown.map((row) => row.task);
const section = P.githubSection(shown);
const anchors = walk(section).filter((node) => node.tag === "a");
out.anchors = anchors.map((node) => [node.attrs["data-link"] || "title", node.attrs.href, node.attrs.target, node.attrs.rel]);
out.rows = walk(section).filter((node) => node.attrs["data-github"]).map((node) => [node.attrs["data-github"], node.attrs["data-kind"]]);
out.pills = walk(section).filter((node) => node.attrs.class === "pill").map((node) => textOf(node));
out.empty = P.githubSection([]);
const tile = P.githubSummary();
out.stats = walk(tile).filter((node) => node.attrs["data-stat"]).map((node) => [node.attrs["data-stat"], textOf(node.children[0])]);
walk(tile).filter((node) => node.attrs["data-stat"] === "prs")[0].listeners.click();
out.clicked = [log.adopted, log.went];
out.sampled = textOf(walk(tile).find((node) => node.attrs.class === "muted gh-sampled"));
P.githubView.data = {...input.view, error: "gh: HTTP 401"};
out.note = textOf(walk(P.githubSummary()).find((node) => node.attrs["data-note"] === ""));
P.githubView.data = input.view;
const sub = P.sourceCat([{task: "a"}, {task: "b"}]);
out.sub = [sub.key, sub.label, sub.entries.map((entry) => [entry.value, entry.label, entry.count])];
console.log(JSON.stringify(out));
"""


def page_probed(query: str, changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        query: the Tasks filter the list draws under.
        changes: as for probed().

    Returns:
        What PAGE_PROBE found drawing the GitHub rows, the tile and the Source category.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    tasks_filter = read("page-tasks-filter.js")
    sub = tasks_filter[tasks_filter.index("  /**\n   * @param {Object[]} rows every agent task") : tasks_filter.index("  function repoCat(")]
    payload = {"sources": [read("kanban.js"), read("github.js"), read("taskquery.js"), read("githubmatch.js"), read("cardtint.js"), read("humanagents.js"), read("page-humans.js"), read("page-github.js"), sub], "view": served_view(), "now": NOW, "dir": str(TEMPLATES), "q": query}
    done = subprocess.run(["node", "-e", PAGE_PROBE], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def served_view() -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / github.GITHUB
        folder.mkdir()
        config = Path(tmp) / "settings.json"
        write_settings(config, ALL_ON)
        sampler.sample(folder, config, Recorded(0, ""), NOW)
        return github.served(folder, MIG)


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: file name to (old, new), one replacement each, for the negative controls.

    Returns:
        What PROBE found over github.js, kanban.js and taskquery.js and the recorded inbox.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    payload = {"sources": [read(name) for name in ("kanban.js", "github.js", "taskquery.js")], "view": served_view(), "now": NOW, "dir": str(TEMPLATES)}
    done = subprocess.run(["node", "-e", PROBE], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


PRS = ["kevinveenbirkenbach/infinito-nexus-core#7", "infinito-nexus/core#101", "kevinveenbirkenbach/skills#55"]
ISSUES = ["infinito-nexus/core#200", "kevinveenbirkenbach/skills#9", "infinito-nexus/gui#3"]


class TestGithubRows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_the_served_prs_and_issues_become_task_rows_prs_first(self):
        self.assertEqual(self.data["tasks"], PRS + ISSUES)
        self.assertEqual(self.data["kinds"], ["pr"] * 3 + ["issue"] * 3)

    def test_the_source_chip_github_prs_shows_only_prs(self):
        self.assertEqual(self.data["prs"], PRS)
        self.assertEqual(self.data["issues"], ISSUES)
        self.assertEqual(self.data["agents"], ["work/a"])
        self.assertEqual(self.data["github"], PRS + ISSUES)
        self.assertEqual(self.data["both"], ["work/a", *ISSUES])

    def test_from_combines_with_the_128_syntax(self):
        self.assertEqual(self.data["notPrs"], ["work/a", *ISSUES])
        self.assertEqual(self.data["repoPrs"], ["infinito-nexus/core#101"])
        self.assertEqual(self.data["text"], ["infinito-nexus/core#101", "infinito-nexus/core#200"])
        self.assertEqual(self.data["all"], ["work/a", *PRS, *ISSUES])

    def test_an_unknown_source_is_marked_malformed(self):
        self.assertEqual(self.data["bad"], ["from: agents, github, prs, issues, openproject, gantt, artifacts"])

    def test_every_row_links_to_github_and_core_and_fork_items_also_to_mig(self):
        links = {task: (url, mig) for task, url, mig in self.data["links"]}
        self.assertTrue(all(url.startswith("https://github.com/") for url, _ in links.values()))
        self.assertEqual(links["infinito-nexus/core#101"][1], f"{MIG}/updates?ref=update%2Fmastodon-pin")
        self.assertEqual(links["kevinveenbirkenbach/infinito-nexus-core#7"][1], f"{MIG}/updates?ref=fix%2Fjitsi-realign")
        self.assertEqual(links["infinito-nexus/core#200"][1], f"{MIG}/updates")
        self.assertEqual({task for task, (_, mig) in links.items() if not mig}, {"kevinveenbirkenbach/skills#55", "kevinveenbirkenbach/skills#9", "infinito-nexus/gui#3"})
        self.assertEqual((self.data["noMig"], self.data["issueMig"]), ("", "https://m.example/updates"))

    def test_negative_control_a_from_that_ignores_the_kind_lets_issues_through(self):
        found = probed({"github.js": ('prs: (row) => sourceOf(row) === "github" && row.kind === "pr",', 'prs: (row) => sourceOf(row) === "github",')})
        self.assertEqual(found["prs"], PRS + ISSUES)

    def test_negative_control_without_the_from_key_the_query_falls_back_to_text(self):
        found = probed({"taskquery.js": ('"source", "from", "branch"', '"source", "branch"')})
        self.assertNotEqual(found["prs"], PRS)


class TestGithubStats(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_the_tile_counts_open_prs_issues_waits_and_the_oldest_age(self):
        stats = self.data["stats"]
        oldest = NOW - datetime.datetime(2026, 10, 1, 8, tzinfo=datetime.UTC).timestamp()
        self.assertEqual((stats["prs"], stats["issues"], stats["waiting"], stats["sampled"], stats["checked"]), (3, 3, 4, NOW, NOW))
        self.assertEqual(stats["oldest"], oldest)
        self.assertEqual(self.data["empty"], {"prs": 0, "issues": 0, "waiting": 0, "oldest": None, "sampled": None, "checked": None, "error": "", "skipped": ""})

    def test_ages_read_in_their_largest_unit(self):
        self.assertEqual(self.data["ages"], ["–", "0 min", "2 h", "3 d"])

    def test_the_history_series_keep_the_points_in_the_window_in_time_order(self):
        series = self.data["series"]
        self.assertEqual(series["prs"], [[50, 3], [100, 1], [200, 2]])
        self.assertEqual(series["waiting"], [[50, 0], [100, 1], [200, 2]])
        self.assertEqual(series["age"], [[100, 60 / 86400], [200, 180 / 86400]])

    def test_negative_control_an_unsorted_history_draws_backwards(self):
        found = probed({"github.js": ("      .sort((a, b) => a[0] - b[0]);", "      ;")})
        self.assertEqual(found["series"]["prs"][0], [100, 1])


class TestGithubPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prs = page_probed("from:prs", {})
        cls.all = page_probed("", {})

    def test_the_list_under_from_prs_draws_only_the_pr_rows(self):
        self.assertEqual(self.prs["shown"], PRS)
        self.assertEqual(self.prs["rows"], [[task, "pr"] for task in PRS])
        self.assertEqual(self.all["shown"], PRS + ISSUES)
        self.assertIsNone(self.prs["empty"])

    def test_stale_and_running_tokens_hold_for_no_github_row(self):
        self.assertEqual(page_probed("stale:true", {})["shown"], [])

    def test_each_row_links_to_github_in_a_new_tab_and_core_and_fork_prs_also_to_mig(self):
        anchors = self.prs["anchors"]
        self.assertTrue(all(target == "_blank" and rel == "noopener noreferrer" for _, _, target, rel in anchors))
        github_links = [href for kind, href, _, _ in anchors if kind == "github"]
        self.assertEqual(github_links, ["https://github.com/kevinveenbirkenbach/infinito-nexus-core/pull/7", "https://github.com/infinito-nexus/core/pull/101", "https://github.com/kevinveenbirkenbach/skills/pull/55"])
        self.assertEqual([href for kind, href, _, _ in anchors if kind == "mig"], [f"{MIG}/updates?ref=fix%2Fjitsi-realign", f"{MIG}/updates?ref=update%2Fmastodon-pin"])

    def test_a_row_shows_draft_checks_review_and_why_it_waits(self):
        for word in ("draft", "checks red", "changes requested", "new review", "red checks", "review requested", "checks green", "checks running"):
            self.assertIn(word, self.prs["pills"])

    def test_the_home_tile_shows_open_prs_issues_waits_the_oldest_age_and_the_sample_time(self):
        self.assertEqual(self.all["stats"], [["prs", "3"], ["issues", "3"], ["waiting", "4"], ["oldest", "106 d"]])
        self.assertEqual(self.all["sampled"], "Sampled ago")
        self.assertEqual(self.all["note"], "Last sample failed: gh: HTTP 401")
        self.assertIn("The tile fills in on the next poll.", self.all["waitTile"])

    def test_a_tile_count_opens_the_tasks_list_filtered_by_its_source(self):
        self.assertEqual(self.all["clicked"], [["from:prs"], [["tasks", "list"]]])

    def test_the_source_category_offers_agents_prs_and_issues_with_their_counts(self):
        self.assertEqual(self.all["sub"], ["from", "Source", [["agents", "Agents", 2], ["prs", "GitHub PRs", 3], ["issues", "GitHub issues", 3]]])

    def test_negative_control_a_list_that_skips_the_filter_shows_issues_under_from_prs(self):
        found = page_probed("from:prs", {"page-github.js": ("filter((row) => TaskQuery.matches(query, row, context))", "filter(() => true)")})
        self.assertEqual(found["shown"], PRS + ISSUES)

    def test_negative_control_a_row_without_the_mig_link_loses_it(self):
        found = page_probed("from:prs", {"page-github.js": ("const mig = row.mig ?", "const mig = false ?")})
        self.assertEqual([href for kind, href, _, _ in found["anchors"] if kind == "mig"], [])


if __name__ == "__main__":
    unittest.main()
