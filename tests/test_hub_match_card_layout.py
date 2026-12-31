from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB
from test_hub_match_pr_links import extracted

TEMPLATES = HUB / "templates"
NAMES = (
    "MATCH_KINDS",
    "placeRow",
    "matchScore",
    "matchLead",
    "matchFacts",
    "sizeButton",
    "matchTools",
    "matchHead",
)
PROBE = r"""
const vm = require("vm");
const h = (tag, attrs, ...kids) => ({tag, attrs: {...attrs}, kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false)});
const sandbox = {
  cardAgent: (card, link) => link(card.agent), full: false, rings: [], MatchRisk: {riskOf: () => ""},
  revealed: (text) => text, revealedLines: (text) => text, questionParts: (text, tag, cls) => [h(tag, {class: cls}, text)], icon: () => null, named: (label, hint) => ({title: hint || label, "aria-label": label}),
  pill: (text, tone) => h("span", {class: "pill", "data-tone": tone}, text), modeChip: () => h("span", {class: "pill match-mode"}), prChips: () => [],
  sizeMode: () => "normal", matchHome: () => false, cycleSize: () => true, MatchSize: require(process.argv[4]), Shortcuts: {hint: (id, text) => text},
  matchAgent: (name) => h("button", {class: "agent-link match-agent"}, name), ageWords: () => "3 days",
  placeChip: (place) => h("button", {class: "match-where", "data-place": place}), worktreeWords: (worktree) => worktree, audit: {}, go: () => null, AUDIT_VIEW: ["audit"],
  ScoreRing: require(process.argv[2]), SignItems: require(process.argv[3]), h,
};
sandbox.scoreRing = (overall) => {
  sandbox.rings.push(overall);
  return h("div", {class: "score-ring", "data-overall": overall === null ? "" : String(overall)});
};
sandbox.fullSize = () => sandbox.full;
vm.runInNewContext(process.argv[1], sandbox);
const cls = (node) => (node && node.attrs && node.attrs.class) || "";
const has = (name) => (node) => cls(node).split(" ").includes(name);
const flat = (node) => (node && node.kids ? [node, ...node.kids.flatMap(flat)] : []);
const strings = (node) => (typeof node === "string" ? [node] : node && node.kids ? node.kids.flatMap(strings) : []);
const shape = (card) => {
  const head = sandbox.matchHead(card);
  const bar = head.kids.find(has("match-bar"));
  const score = flat(head).find(has("match-score"));
  const place = flat(head).find(has("match-place"));
  return {
    head: head.kids.map((kid) => kid.tag === "h2" ? "h2" : cls(kid)),
    bar: bar.kids.map(cls), who: bar.kids.find(has("match-who")).kids.map(cls), tools: bar.kids.find(has("match-tools")).kids.map(cls),
    score: score ? score.kids.map((kid) => [cls(kid), flat(kid).filter(has("match-metric")).map((chip) => chip.attrs["data-metric"])]) : null,
    place: place ? place.kids.map((chip) => chip.attrs["data-place"] || cls(chip)) : null,
    dash: strings(head).filter((text) => ["-", "–"].includes(text.trim())).length,
    facts: (head.kids.find(has("match-facts")) || {kids: []}).kids.map(cls),
  };
};
const commit = {kind: "commit", id: "review:1", agent: "Skills", born: 0, title: "feat: layout", message: "feat: layout\n\nWhy the head regroups.\nSecond line.", parent: "ab".repeat(20),
  branch: "feature/x", repo: "/repo", worktree: "/repo/.worktrees/feature/x", gate: "pass", stale: true, stale_reason: "HEAD moved",
  metrics: [{id: "fix", emoji: "🎯", label: "Fix", value: "92"}, {id: "break", emoji: "💥", label: "Break", value: "4"}, {id: "score", emoji: "🏆", label: "Score", value: "88"}]};
const lead = (card) => sandbox.matchLead(card).filter(Boolean).map((node) => [node.tag, strings(node).join("")]);
const out = {
  ringed: shape(commit),
  unscored: shape({...commit, metrics: commit.metrics.slice(0, 2)}),
  bare: shape({...commit, metrics: [], score: ""}),
  free: shape({kind: "decision", agent: "Skills", title: "Pick?", metrics: [], score: "fix 9"}),
  bind: shape({kind: "bind", id: "bind:1", agent: "Skills", title: "Bind?", metrics: []}),
  subject: [...strings(sandbox.matchHead(commit)), ...sandbox.matchLead(commit).slice(1).filter(Boolean).flatMap(strings)].filter((text) => text.includes("feat: layout")).length,
  leads: {commit: lead(commit), other: lead({...commit, message: "chore: other subject\n\nbody"}), only: lead({...commit, message: "feat: layout"}),
    cut: lead({kind: "decision", title: "Which of the three head bar layouts …", title_full: "Which of the three head bar layouts should the Match card use from now on?"})},
};
sandbox.full = true;
out.full = shape(commit);
out.fullTitle = flat(sandbox.matchHead(commit)).filter((node) => node.tag === "h2").length;
out.refused = flat(sandbox.matchHead({kind: "command", agent: "Skills", title: "git push", metrics: [], refused: "the approval ran out"})).filter(has("match-refused")).map((node) => strings(node).join(""));
out.rings = sandbox.rings;
console.log(JSON.stringify(out));
"""


def probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: text of page-match.js or matchlayout.js to replace once, a negative control; empty for the file as it is.
        new: its replacement.

    Returns:
        What PROBE found over the head of a commit card with and without a score, a decision card, and full size.
    """
    source = "\n".join((TEMPLATES / name).read_text(encoding="utf-8") for name in ("page-match.js", "matchlayout.js"))
    if old:
        if old not in source:
            raise AssertionError(f"page-match.js and matchlayout.js lost {old!r}")
        source = source.replace(old, new, 1)
    done = subprocess.run(
        [
            "node",
            "-e",
            PROBE,
            extracted(source, NAMES),
            str(TEMPLATES / "scorering.js"),
            str(TEMPLATES / "signitems.js"),
            str(TEMPLATES / "sizecycle.js"),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchCardLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_row_one_holds_who_then_kind_and_states_then_the_score_group_then_the_tools(
        self,
    ):
        ringed = self.data["ringed"]
        self.assertEqual(
            ringed["bar"], ["match-who", "states", "match-score", "match-tools"]
        )
        self.assertEqual(ringed["who"], ["agent-link match-agent", "match-age"])
        self.assertEqual(ringed["head"][:2], ["match-bar", "match-place"])

    def test_the_tool_group_holds_the_size_button_then_audit_and_a_bind_card_has_no_audit(
        self,
    ):
        self.assertEqual(
            self.data["ringed"]["tools"],
            ["btn small ghost match-size", "btn small ghost icon-only match-audit"],
        )
        self.assertEqual(self.data["bind"]["tools"], ["btn small ghost match-size"])

    def test_row_two_holds_branch_repository_worktree_rules_and_the_title_follows(
        self,
    ):
        ringed = self.data["ringed"]
        self.assertEqual(ringed["place"], ["branch", "repo", "worktree", "rules"])
        self.assertEqual(
            ringed["head"],
            [
                "match-bar",
                "match-place",
                "h2",
                "muted commit-parent",
                "match-stale",
            ],
        )

    def test_the_ring_carries_the_overall_score_and_the_fix_and_break_chips_sit_beside_it(
        self,
    ):
        self.assertEqual(
            self.data["ringed"]["score"],
            [["score-ring", []], ["match-metrics", ["fix", "break"]]],
        )
        self.assertEqual(set(self.data["rings"]), {88})

    def test_a_card_without_a_score_shows_no_ring_and_no_placeholder(self):
        self.assertEqual(
            self.data["unscored"]["score"], [["match-metrics", ["fix", "break"]]]
        )
        self.assertIsNone(self.data["bare"]["score"])
        self.assertEqual(
            self.data["bare"]["bar"], ["match-who", "states", "match-tools"]
        )
        self.assertEqual(
            [self.data[key]["dash"] for key in ("ringed", "unscored", "bare")],
            [0, 0, 0],
        )

    def test_a_free_score_line_without_chips_stays_a_pill_in_the_score_group(self):
        self.assertEqual(self.data["free"]["score"], [["pill", []]])

    def test_the_commit_subject_shows_once_and_the_message_body_follows_it(self):
        self.assertEqual(self.data["subject"], 1)
        leads = self.data["leads"]
        self.assertEqual(
            leads["commit"],
            [["h2", "feat: layout"], ["pre", "Why the head regroups.\nSecond line."]],
        )
        self.assertEqual(leads["other"][1], ["pre", "chore: other subject\n\nbody"])
        self.assertEqual(leads["only"], [["h2", "feat: layout"]])

    def test_the_title_shows_the_full_question_not_the_hub_cut(self):
        self.assertEqual(
            self.data["leads"]["cut"],
            [
                [
                    "h2",
                    "Which of the three head bar layouts should the Match card use from now on?",
                ]
            ],
        )

    def test_negative_control_the_cut_title_hides_the_end_of_the_question(self):
        found = probed(
            "card.title : card.title_full || card.title;", "card.title : card.title;"
        )
        self.assertEqual(
            found["leads"]["cut"], [["h2", "Which of the three head bar layouts …"]]
        )

    def test_full_size_keeps_the_bar_in_the_head_and_moves_every_fact_into_its_column(
        self,
    ):
        full = self.data["full"]
        self.assertEqual(full["head"], ["match-bar", "match-facts"])
        self.assertEqual(
            full["facts"], ["match-place", "muted commit-parent", "match-stale"]
        )
        self.assertEqual(full["bar"], self.data["ringed"]["bar"])
        self.assertEqual(self.data["fullTitle"], 0)

    def test_a_card_that_came_back_says_why_its_last_approval_did_not_start_it(self):
        self.assertEqual(self.data["refused"], ["Not started: the approval ran out"])

    def test_negative_control_a_ring_for_a_missing_overall_shows_the_placeholder(self):
        found = probed(
            "scored && scored.overall !== null ? scoreRing(", "scored ? scoreRing("
        )
        self.assertEqual(found["unscored"]["score"][0][0], "score-ring")
        self.assertIn(None, found["rings"])

    def test_negative_control_the_whole_message_repeats_the_subject(self):
        found = probed(
            "[card.title, card.title_full].includes(lines[0].trim())", "false"
        )
        self.assertEqual(found["subject"], 2)


if __name__ == "__main__":
    unittest.main()
