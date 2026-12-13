from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
AA = 4.5
PROBE = r"""
const vm = require("vm");
const [ambienceSource, tintSource, pageSource] = JSON.parse(process.argv[1]);
const A = vm.runInNewContext(`${ambienceSource}\nAmbience;`, {});
const T = vm.runInNewContext(`${tintSource}\nCardTint;`, {});
const out = {};
const words = ["acme", "acme", "infinito-nexus", "kevinveenbirkenbach", "main", "feature/red", "/repo/.worktrees/feature/red"];
out.hues = words.map(T.hueOf);
out.inPalette = words.every((name) => T.PALETTE.includes(T.hueOf(name)));
out.spread = new Set(["a", "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l"].map(T.hueOf)).size;
out.sources = ["agents", "prs", "issues", "artifacts"].map(T.sourceHue);
out.kinds = ["command", "hotfix", "queue", "task"].map(T.kindHue);
out.unknown = [T.sourceHue("openproject") === T.hueOf("openproject"), T.kindHue("odd") === T.hueOf("odd")];
out.contrast = Object.fromEntries(["light", "dark"].map((mode) => {
  let low = {text: Infinity, muted: Infinity};
  for (const base of T.PALETTE) {
    for (const pole of T.PALETTE) {
      const found = T.contrastOf(base, pole, A.THEMES[mode], A);
      low = {text: Math.min(low.text, found.text), muted: Math.min(low.muted, found.muted)};
    }
  }
  return [mode, low];
}));
out.loud = T.contrastOf(60, 60, {...A.THEMES.dark, "pole-a": "0.9", "tint-l": "70%"}, A);
const place = {repo: "/home/u/Repositories/github.com/acme/app", worktree: "/home/u/.worktrees/app/feature", branch: "feature/red"};
const look = (source, kind, type, where) => ({source, sourceWord: source, kind, kindWord: kind, type, repo: where.repo || "", worktree: where.worktree || "", branch: where.branch || ""});
const tint = (one) => T.tintOf(one);
const command = tint(look("agents", "command", "command", place));
const issue = tint(look("issues", "", "issue", {repo: "acme/web", branch: "fix/x"}));
const pr = tint(look("prs", "", "pr", {repo: "acme/web", branch: "fix/x"}));
const queued = tint(look("agents", "queue", "queue", place));
const queueBare = tint(look("agents", "queue", "queue", {worktree: "/w"}));
const bare = tint(look("agents", "ask", "ask", {}));
out.poles = {command: command.poles.map((one) => one.pole), issue: issue.poles.map((one) => one.pole), pr: pr.poles.map((one) => one.pole),
  queue: queued.poles.map((one) => one.pole), queueBare: queueBare.poles.map((one) => one.pole), bare: bare.poles.length};
out.sameOwner = [command.poles[0].value, issue.poles[0].value, command.poles[0].hue === issue.poles[0].hue, command.vars["--pole-owner"] === issue.vars["--pole-owner"]];
out.missing = [issue.vars["--pole-worktree"], issue.vars["--pole-branch"], queued.vars["--pole-owner"], bare.vars["--pole-owner"]];
out.vars = command.vars;
out.kindless = [issue.vars["--tint-kind-hue"] === issue.vars["--tint-source-hue"], issue.vars["--tint-source-hue"]];
out.tip = command.tip;
out.issueTip = issue.tip;
out.parts = [T.repoParts("/x/github.com/acme/app.git"), T.repoParts("acme/app"), T.repoParts("app")];

class Node {
  constructor(tag, attrs) {
    this.tag = tag;
    this.attrs = attrs || {};
    this.dataset = {};
    this.props = {};
    this.title = this.attrs.title || "";
    this.style = {setProperty: (name, value) => { this.props[name] = value; }};
    this.head = null;
  }
  querySelector(selector) { return selector === ":scope > .match-head" ? this.head : null; }
}
const page = {
  CardTint: T, GitHubInbox: {SOURCES: [["agents", "Agents"], ["prs", "GitHub PRs"], ["issues", "GitHub issues"]]},
  KIND_WORDS: {task: "Task", command: "Command", hotfix: "Hotfix", queue: "Queue job"}, MATCH_KINDS: {commit: ["Commit"], command: ["Command"], ask: ["Ask"], decision: ["Decision"], rule: ["Rule"]},
  revealed: String, h: (tag, attrs) => new Node(tag, attrs),
};
vm.runInNewContext(`${pageSource}\nglobalThis.probe = {matchTintLook, streamTintLook, tintCard, tintEntry, tintSwatch};`, page);
const P = page.probe;
const article = new Node("article");
article.head = new Node("header");
P.tintCard(article, {id: "operator:x", kind: "command", agent: "Main", repo: place.repo, worktree: place.worktree, branch: place.branch});
out.card = {tint: article.dataset.tint, kind: article.dataset.tintKind, poles: article.dataset.poles, tip: article.head.title, source: article.props["--tint-source-hue"], branch: article.props["--pole-branch"]};
const github = new Node("article");
github.head = new Node("header", {title: "kept"});
P.tintCard(github, {id: "gh:1", github: true, kind: "pr", repo: "acme/web", branch: "fix/x", agent: "someone"});
out.github = {tint: github.dataset.tint, kind: github.dataset.tintKind, poles: github.dataset.poles, tip: github.head.title};
const row = new Node("li");
P.tintEntry(row, {kind: "github", ref: {item: "issue", repo: "acme/web"}});
const operator = new Node("li", {title: "blocked: waits"});
P.tintEntry(operator, {kind: "operator", ref: {check: "decision", repo: 7}});
out.stream = {row: [row.dataset.tint, row.dataset.poles, row.title], operator: [operator.dataset.tint, operator.dataset.tintKind, operator.dataset.poles, operator.title]};
out.looks = [P.streamTintLook({kind: "review", ref: {}}).kind, P.streamTintLook({kind: "register", ref: {}}).kind, P.streamTintLook({kind: "radio", ref: {}}).kind, P.matchTintLook({kind: "ask"}).kindWord];
const swatch = P.tintSwatch(270);
out.swatch = [swatch.attrs.class, swatch.attrs["aria-hidden"], swatch.props["--swatch-hue"]];
console.log(JSON.stringify(out));
"""


def probed() -> dict:
    """Returns:
        What PROBE found asking CardTint and the page glue of page-tint.js.
    """
    sources = [(TEMPLATES / name).read_text(encoding="utf-8") for name in ("ambience.js", "cardtint.js", "page-tint.js")]
    done = subprocess.run(["node", "-e", PROBE, json.dumps(sources)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPalette(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_name_maps_to_a_stable_hue_of_the_palette(self):
        hues = self.data["hues"]
        self.assertEqual(hues[0], hues[1])
        self.assertTrue(self.data["inPalette"])
        self.assertGreater(self.data["spread"], 4)

    def test_every_source_and_every_kind_has_its_own_tint(self):
        self.assertEqual(len(set(self.data["sources"])), 4, self.data["sources"])
        self.assertEqual(len(set(self.data["kinds"])), 4, self.data["kinds"])
        self.assertEqual(self.data["unknown"], [True, True])

    def test_every_hue_keeps_aa_contrast_in_both_themes(self):
        for mode, low in self.data["contrast"].items():
            with self.subTest(mode=mode):
                self.assertGreaterEqual(low["text"], AA, low)
                self.assertGreaterEqual(low["muted"], AA, low)

    def test_negative_control_a_loud_pole_fails_the_contrast_check(self):
        self.assertLess(self.data["loud"]["muted"], AA, self.data["loud"])

    def test_the_repository_gives_owner_and_owner_slash_name(self):
        self.assertEqual(self.data["parts"], [{"owner": "acme", "repository": "acme/app"}, {"owner": "acme", "repository": "acme/app"}, {"owner": "", "repository": "app"}])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_poles_per_type(self):
        self.assertEqual(self.data["poles"], {"command": ["owner", "repository", "worktree", "branch"], "issue": ["owner", "repository"], "pr": ["owner", "repository"],
                                              "queue": ["worktree", "branch"], "queueBare": ["worktree"], "bare": 0})

    def test_the_same_owner_gives_the_same_hue_on_every_card(self):
        self.assertEqual(self.data["sameOwner"], ["acme", "acme", True, True])

    def test_a_missing_pole_adds_no_colour(self):
        self.assertEqual(self.data["missing"], ["transparent"] * 4)

    def test_a_pole_colour_follows_the_theme_tokens(self):
        self.assertRegex(self.data["vars"]["--pole-owner"], r"^hsl\(\d+ var\(--tint-s\) var\(--tint-l\) / var\(--pole-a\)\)$")

    def test_a_card_without_a_kind_takes_its_source_hue_twice(self):
        self.assertEqual(self.data["kindless"], [True, "150"])

    def test_the_tooltip_names_source_kind_and_every_known_place(self):
        tip = self.data["tip"]
        for word in ("Source: agents", "Kind: command", "Owner: acme", "Repository: acme/app", "Worktree: /home/u/.worktrees/app/feature", "Branch: feature/red"):
            self.assertIn(word, tip)
        self.assertIn("Branch: fix/x", self.data["issueTip"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPageGlue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_an_agent_card_is_tinted_with_four_poles_and_its_head_names_them(self):
        card = self.data["card"]
        self.assertEqual((card["tint"], card["kind"], card["poles"], card["source"]), ("agents", "command", "4", "210"))
        self.assertTrue(card["tip"].startswith("Source: Agents · Kind: Command · Owner: acme"), card)
        self.assertTrue(card["branch"].startswith("hsl("), card)

    def test_a_github_card_shows_two_poles_and_keeps_a_head_tooltip(self):
        self.assertEqual(self.data["github"], {"tint": "prs", "kind": "", "poles": "2", "tip": "kept"})

    def test_stream_rows_tint_by_source_and_kind(self):
        self.assertEqual(self.data["stream"]["row"][:2], ["issues", "2"])
        self.assertIn("Source: GitHub issues", self.data["stream"]["row"][2])
        self.assertEqual(self.data["stream"]["operator"], ["agents", "decision", "0", "blocked: waits"])
        self.assertEqual(self.data["looks"], ["commit", "task", "", "Ask"])

    def test_the_swatch_carries_its_hue(self):
        self.assertEqual(self.data["swatch"], ["tint-swatch", "true", "270"])


if __name__ == "__main__":
    unittest.main()
