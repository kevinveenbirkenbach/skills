"""Exercise requirement 133: the pull request links of a Match card, parsed by PrLinks and drawn in the card head."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MATCH_NAMES = ("MATCH_KINDS", "prChips", "matchScore", "matchLead", "matchFacts", "matchHead", "focusHead")
HOME = "/home/x/Repositories/github.com/infinito-nexus/gui"
PROBE = r"""
const vm = require("vm");
const sandbox = {
  out: {},
  MatchRisk: {riskOf: () => ""},
  revealed: (text) => text, revealedLines: (text) => text, questionParts: (text, tag, cls) => [{tag, attrs: {class: cls}, children: [text]}],
  icon: (name) => ({tag: "svg", attrs: {name}, children: []}),
  named: (label, hint) => ({title: hint || label, "aria-label": label}),
  pill: (text, tone) => ({tag: "span", attrs: {class: "pill", "data-tone": tone}, children: [text]}),
  matchTools: () => null,
  agentLink: () => null, AvatarBadge: {CHIP: 25}, cardAgent: (card, link) => link(card.agent),
  matchAgent: () => null,
  ageWords: () => "now",
  placeRow: () => null,
  placeChip: () => null,
  iconBtn: () => null,
  modeChip: () => null,
  fullSize: () => false,
  Shortcuts: {hint: (id, text) => text},
  h: (tag, attrs, ...children) => ({tag, attrs: {...attrs}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false)}),
};
vm.runInNewContext(process.argv[1] + "\n" + process.argv[2], sandbox);
console.log(JSON.stringify(sandbox.out));
"""
CASES = r"""
const slugs = (texts, directory) => PrLinks.refs(texts, directory).map((ref) => ref.slug);
const HOME = "@HOME@";
out.parse = {
  merge: slugs(["gh pr merge 108 --repo infinito-nexus/gui --disable-auto"], ""),
  short: slugs(["gh pr view 7 -R a/b"], ""),
  url: slugs(["https://github.com/a/b/pull/7"], ""),
  plain: slugs(["http://github.com/a/b/pull/7"], ""),
  www: slugs(["see http://www.github.com/a/b/pull/7"], ""),
  hash: slugs(["a/b#7"], ""),
  together: slugs(["gh pr view 7 -R a/b", "see https://github.com/a/b/pull/7 and a/b#7"], ""),
  home: slugs(["gh pr merge 108"], HOME),
  homeDeep: slugs(["gh pr merge 108"], HOME + "/.worktrees/feature/x"),
  noHome: slugs(["gh pr merge 108"], "/tmp/x"),
  repoWins: slugs(["gh pr merge 9 --repo=a/b"], HOME),
  chained: slugs(["cd /tmp && gh pr merge --squash 9 -R 'a/b' ; echo done"], ""),
  reason: slugs([undefined, "follows up on a/b#7."], ""),
  caseless: slugs(["A/B#7 a/b#7"], ""),
  five: slugs(["a/b#1 a/b#2 c/d#3 e/f#4 g/h#5"], ""),
};
out.urls = PrLinks.refs(["gh pr merge 108 --repo infinito-nexus/gui"], "").map((ref) => ref.url);
out.rejected = {
  evil: slugs(["https://evil.example/a/b/pull/7"], ""),
  evilSubdomain: slugs(["https://github.com.evil.example/a/b/pull/7 https://evil.example/a/b#7"], ""),
  zero: slugs(["a/b#0"], ""),
  long: slugs(["a/b#12345678"], ""),
  spacedRepoFlag: slugs(['gh pr view 7 --repo "a b/c"'], HOME),
  spacedUrl: slugs(["https://github.com/a b/c/pull/7"], ""),
  spacedHome: slugs(["gh pr merge 7"], "/home/x/github.com/a b/c"),
  deepRepoFlag: slugs(["gh pr merge 7 --repo a/b/c"], HOME),
  noNumber: slugs(["gh pr list --repo a/b"], HOME),
  longPart: slugs([`${"a".repeat(101)}/b#7`], ""),
  issueUrl: slugs(["https://github.com/a/b/issues/7"], ""),
  plain: slugs(["make test", "-"], "/tmp"),
};
const flat = (node) => [node, ...(node.children || []).filter((child) => typeof child === "object").flatMap(flat)];
const links = (card) => {
  const head = matchHead({kind: "command", agent: "Main", born: 0, metrics: [], title: "t", ...card});
  const states = flat(head).find((node) => node.attrs && node.attrs.class === "states");
  return {
    inStates: flat(states).filter((node) => node.tag === "a").map((node) => ({...node.attrs, icon: node.children[0].attrs.name, words: node.children[1].children[0]})),
    inHead: flat(head).filter((node) => node.tag === "a").length,
  };
};
out.card = {
  one: links({command: "gh pr merge 108", directory: HOME, reason: "-"}),
  many: links({command: "a/b#1 a/b#2 c/d#3 e/f#4", directory: "/tmp", reason: "-"}),
  none: links({command: "make test", directory: "/tmp", reason: "-"}),
  decision: links({kind: "decision", reason: "merge https://github.com/a/b/pull/7?"}),
  focus: flat(focusHead({kind: "command", agent: "Main", command: "gh pr merge 108", directory: HOME, reason: "-"})).filter((node) => node.tag === "a").map((node) => node.attrs.href),
  focusGithub: flat(focusHead({kind: "pr", agent: "bob", github: true, command: "", reason: "a/b#7"})).filter((node) => node.tag === "a").length,
};
const views = (card) => {
  const nodes = flat(matchHead({kind: "commit", agent: "Main", born: 0, metrics: [], title: "t", parent: "@P1@ @P2@", view: "resolution", ...card}));
  const title = nodes.findIndex((node) => node.tag === "h2");
  return nodes.filter((node) => /commit-(upstream|parent)/.test((node.attrs || {}).class || "")).map((node) => ({
    class: node.attrs.class, tone: node.attrs["data-tone"] || null, words: node.children.filter((child) => typeof child === "string").join(""), lead: nodes.indexOf(node) < title,
  }));
};
out.views = {approved: views({}), counted: views({upstream: "https://github.com/o/r @HEAD@"}), branched: views({upstream: "https://github.com/o/r feature/iam @HEAD@"}), "named default": views({upstream: "https://github.com/o/r default @HEAD@"})};
""".replace("@HOME@", HOME).replace("@P1@", "ab" * 20).replace("@P2@", "cd" * 20).replace("@HEAD@", "ef" * 20)


def probed(changes: dict[str, tuple[str, str]]) -> dict:
    """Args:
        changes: template name to (old, new), one replacement each, for the negative controls.

    Returns:
        What PROBE found over prlinks.js and the card head of page-match.js.
    """

    def read(name: str) -> str:
        text = (TEMPLATES / name).read_text(encoding="utf-8")
        if name in changes:
            old, new = changes[name]
            if old not in text:
                raise AssertionError(f"{name} lost {old!r}")
            text = text.replace(old, new, 1)
        return text

    script = f"{read('signitems.js')}\n{read('prlinks.js')}\n{extracted(read('page-match.js') + chr(10) + read('matchlayout.js'), MATCH_NAMES)}"
    done = subprocess.run(["node", "-e", PROBE, script, CASES], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def extracted(source: str, names: tuple[str, ...]) -> str:
    """Args:
        source: a page-*.js template.
        names: its top-level constants and functions to lift out.

    Returns:
        Their source, each const turned into a var so the probe's context sees it.
    """
    parts = []
    for name in names:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchPrLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed({})

    def test_a_gh_pr_call_with_a_repo_flag_yields_its_pull_request(self):
        self.assertEqual(self.data["parse"]["merge"], ["infinito-nexus/gui#108"])
        self.assertEqual(self.data["urls"], ["https://github.com/infinito-nexus/gui/pull/108"])
        self.assertEqual(self.data["parse"]["repoWins"], ["a/b#9"])
        self.assertEqual(self.data["parse"]["chained"], ["a/b#9"])

    def test_the_three_reference_forms_each_yield_the_same_pull_request_and_collapse_to_one(self):
        parse = self.data["parse"]
        self.assertEqual([parse["short"], parse["url"], parse["plain"], parse["www"], parse["hash"], parse["together"]], [["a/b#7"]] * 6)
        self.assertEqual(parse["reason"], ["a/b#7"])
        self.assertEqual(parse["caseless"], ["A/B#7"])

    def test_a_gh_pr_call_without_a_repo_flag_takes_the_repo_from_a_github_com_directory_only(self):
        parse = self.data["parse"]
        self.assertEqual((parse["home"], parse["homeDeep"], parse["noHome"]), (["infinito-nexus/gui#108"], ["infinito-nexus/gui#108"], []))

    def test_negative_control_malformed_parts_and_other_hosts_yield_no_link(self):
        for name, found in self.data["rejected"].items():
            with self.subTest(case=name):
                self.assertEqual(found, [])

    def test_five_distinct_references_yield_three(self):
        self.assertEqual(self.data["parse"]["five"], ["a/b#1", "a/b#2", "c/d#3"])

    def test_the_chip_sits_in_the_pill_row_of_the_card_head_and_opens_github_in_a_new_tab(self):
        one = self.data["card"]["one"]
        self.assertEqual(one["inHead"], 1)
        self.assertEqual(one["inStates"], [{
            "class": "pill match-pr-link", "data-tone": "neutral", "href": "https://github.com/infinito-nexus/gui/pull/108", "target": "_blank", "rel": "noopener noreferrer",
            "title": "Open pull request infinito-nexus/gui#108 on GitHub (new tab)", "aria-label": "Pull request infinito-nexus/gui#108", "icon": "bi-github", "words": "infinito-nexus/gui#108",
        }])

    def test_a_card_shows_at_most_three_chips_and_none_without_a_reference(self):
        card = self.data["card"]
        self.assertEqual([link["words"] for link in card["many"]["inStates"]], ["a/b#1", "a/b#2", "c/d#3"])
        self.assertEqual((card["none"]["inHead"], len(card["decision"]["inStates"])), (0, 1))
        self.assertEqual((card["focus"], card["focusGithub"]), (["https://github.com/infinito-nexus/gui/pull/108"], 0))

    def test_a_resolution_card_says_both_parents_approved_and_one_counting_an_upstream_leads_with_that_in_the_warning_tone(self):
        merge = f"merge resolution only: both parents approved ({'ab' * 6}, {'cd' * 6})"
        counted = f"merge resolution only · second side counted as reviewed: in https://github.com/o/r default branch {'ef' * 6}"
        self.assertEqual(self.data["views"]["approved"], [{"class": "muted commit-parent", "tone": None, "words": merge, "lead": False}])
        self.assertEqual(self.data["views"]["counted"], [{"class": "commit-upstream", "tone": "warn", "words": counted, "lead": True},
                                                     {"class": "muted commit-parent", "tone": None, "words": f"merge of {'cd' * 6} into {'ab' * 6}", "lead": False}])

    def test_a_card_whose_side_counted_through_an_upstream_branch_leads_with_its_url_branch_and_head(self):
        branched = f"merge resolution only · second side counted as reviewed: in https://github.com/o/r refs/heads/feature/iam {'ef' * 6}"
        self.assertEqual(self.data["views"]["branched"][0], {"class": "commit-upstream", "tone": "warn", "words": branched, "lead": True})

    def test_a_branch_named_default_never_reads_like_the_default_branch(self):
        named = f"merge resolution only · second side counted as reviewed: in https://github.com/o/r refs/heads/default {'ef' * 6}"
        self.assertEqual(self.data["views"]["named default"][0]["words"], named)

    def test_negative_control_a_stubbed_parser_shows_no_chip(self):
        found = probed({"prlinks.js": ("    return found;\n  }\n\n  return {LIMIT, refs};", "    return [];\n  }\n\n  return {LIMIT, refs};")})
        self.assertEqual(found["parse"]["merge"], [])
        self.assertEqual(found["card"]["one"]["inStates"], [])


if __name__ == "__main__":
    unittest.main()
