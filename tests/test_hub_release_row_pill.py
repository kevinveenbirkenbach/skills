from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MATCH = (TEMPLATES / "page-match.js", TEMPLATES / "page-released.js")
NAMES = ("MATCH_KINDS", "menuEntry", "verdictMenu", "overviewRow", "releasePill", "releasedRow", "releaseChip")
REOPEN_NAMES = (
    "toFront",
    "toBack",
    "logStep",
    "withdrawVerdict",
    "backToStack",
    "reopenCard",
)
REOPEN_PROBE = r"""
const vm = require("vm");
const sandbox = {
  out: {},
  matchView: {order: ["a", "b", "release", "c", "d"], shown: "", history: [], decisions: new Map([["a", {verdict: "accept"}], ["b", {verdict: "reject"}], ["c", {verdict: "accept"}]])},
  refusedIds: new Set(["ref-b", "ref-c"]),
  draws: 0,
  drawMatch: () => { sandbox.draws += 1; },
};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const snap = () => ({order: [...matchView.order], decisions: [...matchView.decisions].map(([id, one]) => [id, one.verdict]), refused: [...refusedIds], steps: matchView.history.length, draws: draws});
  out.start = snap();
  reopenCard({id: "b", ref: "ref-b"});
  out.reopened = snap();
  undoLast = () => { const step = matchView.history.pop(); matchView.order = step.order; matchView.decisions.set(step.id, step.decision); };
  undoLast();
  out.undone = snap();
  backToStack({id: "b", ref: "ref-b"});
  out.stacked = snap();
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""
PROBE = r"""
const vm = require("vm");
const ReleaseStates = require(process.argv[2]);
class El {
  constructor(tag, attrs, kids) { this.tag = tag; this.attrs = attrs; this.kids = kids; }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
  els() { return this.kids.filter((kid) => kid instanceof El); }
  classes() { return String(this.attrs.class || "").split(" ").filter(Boolean); }
  shown() { return this.attrs["aria-hidden"] === "true" ? "" : this.kids.map((kid) => (kid instanceof El ? kid.shown() : String(kid))).join(""); }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false && kid !== ""));
const sandbox = {
  h, out: {}, ReleaseStates,
  MATCH_VERDICTS: {accept: ["Accept", "ok", "bi-check-lg"], reject: ["Reject", "bad", "bi-x-lg"], drop: ["Drop", "neutral", "bi-trash"]},
  matchView: {released: new Map()},
  needing: null,
  needsOf: () => sandbox.needing,
  SignItems: {needText: () => ""},
  needsStamp: (row, cls) => h("button", {type: "button", class: `needs-you-stamp ${cls}`, on: {click: () => null}}, "✋ Needs you"),
  named: (label, hint) => ({title: hint || label, "aria-label": label}),
  revealed: (words) => words,
  revealedLines: (words) => words,
  icon: (name, cls) => h("svg", {class: cls ? `bi ${cls}` : "bi", "data-icon": name, "aria-hidden": "true"}),
  iconBtn: (name, label, cls, run) => h("button", {type: "button", class: `${cls} icon-only`, "aria-label": label, on: {click: run}}),
  glassFace: () => h("svg", {class: "match-glass-face", "aria-hidden": "true"}),
  agentFace: () => h("span", {class: "face"}),
  rowTitle: (card) => card.title,
  caret: () => h("svg", {class: "caret"}),
  verdictOf: (card, verdict) => sandbox.MATCH_VERDICTS[verdict],
  risky: () => false,
  unreleasable: () => "",
  acceptGate: () => ({disabled: false}),
  releasedWhat: () => "what",
  lapsedCard: () => false,
  pickOnly: () => false,
  droppable: () => false,
  acceptBlock: () => "",
  shownPick: (words) => words,
  pickChips: (words) => words,
  dropWords: () => "Drop",
  decide: () => null, acceptCard: () => null, rejectCard: () => null, dropCard: () => null, backToStack: () => null, drawMatch: () => null,
};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const card = (id, kind) => ({id, ref: id, kind, title: id, agent: "Stage"});
  const column = (row) => {
    const kids = row.els().find((kid) => kid.classes().includes("row")).els();
    const slot = kids[4] || h("none", {});
    const sized = slot.tag === "details" ? slot.els().find((kid) => kid.tag === "summary") : slot;
    return {count: kids.length, tag: slot.tag, sized: sized.classes().includes("match-verdict-size"), last: kids[6] ? kids[6].classes()[0] : null};
  };
  const pillOf = (row) => row.all().find((node) => node.classes().includes("match-release-state"));
  const looks = (pill) => ({tag: pill.tag, role: pill.attrs.role || null, tabindex: pill.attrs.tabindex === undefined ? null : pill.attrs.tabindex, handlers: Object.keys(pill.attrs.on || {}),
    shown: pill.shown().trim(), glass: pill.all().some((node) => node.classes().includes("release-glass")), moving: pill.attrs["data-moving"] || null,
    label: pill.attrs["aria-label"] || null});
  const states = {
    signing: ReleaseStates.rowState("signed", true, {job: null}),
    runs: ReleaseStates.rowState("signed", true, {job: {status: "running"}}),
    done: ReleaseStates.rowState("signed", true, {job: {status: "done", code: 0}}),
    failed: ReleaseStates.rowState("signed", true, {job: {status: "failed", code: 2}}),
  };
  out.released = Object.fromEntries(Object.entries(states).map(([name, found]) => {
    const row = releasedRow({card: card("operator:" + name, "command"), state: found});
    return [name, {column: column(row), pill: looks(pillOf(row))}];
  }));
  out.decided = ["accept", "reject"].map((verdict) => column(overviewRow(card("review:" + verdict, "commit"), {verdict, feedback: "", label: "", hash: "h"})));
  needing = {kind: "yes-no", job: "j1", task: "operator:needs"};
  const needs = releasedRow({card: card("operator:needs", "command"), state: ReleaseStates.rowState("signed", true, {job: {status: "running", needs_you: true}})});
  out.needs = {column: column(needs), stamp: pillOf(needs).classes()};
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def extracted(source: str, names: tuple) -> str:
    parts = []
    for name in names:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def probe(source: str) -> dict:
    done = subprocess.run(["node", "-e", PROBE, extracted(source, NAMES), str(TEMPLATES / "releasestates.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def reopen_probe(source: str) -> dict:
    done = subprocess.run(
        ["node", "-e", REOPEN_PROBE, extracted(source, REOPEN_NAMES)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestReleaseReopen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = reopen_probe(
            "\n".join(path.read_text(encoding="utf-8") for path in MATCH)
        )

    def test_a_reopen_withdraws_only_that_verdict(self):
        after = self.found["reopened"]
        self.assertEqual(after["decisions"], [["a", "accept"], ["c", "accept"]], after)
        self.assertEqual(after["refused"], ["ref-c"], after)

    def test_a_reopen_puts_the_card_first_and_leaves_the_rest_in_order(self):
        self.assertEqual(
            self.found["reopened"]["order"],
            ["b", "a", "release", "c", "d"],
            self.found["reopened"],
        )

    def test_a_reopen_redraws_once_and_logs_one_step_that_backspace_restores(self):
        after, undone = self.found["reopened"], self.found["undone"]
        self.assertEqual((after["draws"], after["steps"]), (1, 1), after)
        self.assertEqual(
            (undone["order"], sorted(undone["decisions"])),
            (self.found["start"]["order"], sorted(self.found["start"]["decisions"])),
            undone,
        )

    def test_back_to_the_stack_still_sends_the_card_last(self):
        self.assertEqual(self.found["stacked"]["order"][-1], "b", self.found["stacked"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestReleaseRowPill(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = probe("\n".join(path.read_text(encoding="utf-8") for path in MATCH))

    def test_a_released_row_puts_its_state_pill_in_the_decision_column_with_the_select_size(self):
        for verdict in self.found["decided"]:
            self.assertEqual((verdict["count"], verdict["tag"], verdict["sized"]), (7, "details", True), self.found["decided"])
        for name, row in self.found["released"].items():
            with self.subTest(state=name):
                self.assertEqual((row["column"]["count"], row["column"]["tag"], row["column"]["sized"]), (7, "span", True), row)

    def test_the_state_pill_is_a_status_without_a_button_role_tab_stop_or_handler(self):
        for name, row in self.found["released"].items():
            with self.subTest(state=name):
                pill = row["pill"]
                self.assertEqual((pill["tag"], pill["role"], pill["tabindex"], pill["handlers"]), ("span", "status", None, []), pill)

    def test_the_pill_shows_its_pill_word_and_keeps_the_label_as_tooltip(self):
        shown = {name: (row["pill"]["shown"], row["pill"]["label"]) for name, row in self.found["released"].items()}
        self.assertEqual(shown, {"signing": ("Signing", "Signed"), "runs": ("Runs", "Runs"), "done": ("Done", "Done, exit 0"), "failed": ("Exit 2", "Exit 2")})

    def test_only_the_runs_pill_carries_the_hourglass(self):
        moving = {name: (row["pill"]["glass"], row["pill"]["moving"]) for name, row in self.found["released"].items()}
        self.assertEqual(moving, {"signing": (False, "false"), "runs": (True, "true"), "done": (False, "false"), "failed": (False, "false")})

    def test_a_failed_row_puts_dismiss_where_back_to_the_stack_sits(self):
        lasts = {name: row["column"]["last"] for name, row in self.found["released"].items()}
        self.assertEqual(lasts, {"signing": "match-decision-slot", "runs": "match-decision-slot", "done": "match-decision-slot", "failed": "btn"})

    def test_the_needs_you_stamp_keeps_its_button_in_the_same_slot(self):
        self.assertEqual((self.found["needs"]["column"]["count"], self.found["needs"]["column"]["tag"], self.found["needs"]["column"]["sized"]), (7, "button", True), self.found["needs"])
        self.assertIn("needs-you-stamp", self.found["needs"]["stamp"])


if __name__ == "__main__":
    unittest.main()
