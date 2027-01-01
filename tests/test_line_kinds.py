from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB
from kvb_orchestrator.following import follow_text

TEMPLATES = HUB / "templates"
KINDS = TEMPLATES / "linekinds.js"
GATE = 'const blockers = (marks) => ofKind(marks, "blocker");'
NO_GATE = "const blockers = () => [];"
PARTS = {
    TEMPLATES / "page-inbox.js": ("heldByBlockers", "approveOne"),
    TEMPLATES / "page-grant.js": ("bulk",),
    TEMPLATES / "page-match.js": ("acceptsRunning", "acceptGate","risky", "releasePlan", "acceptHint", "syncAccept", "countAccept", "acceptCard", "unseenWords", "unseenWhy"),
}
KINDS_PROBE = r"""
const K = require(process.argv[1]);
const where = (mark) => `${mark.path}:${mark.line}`;
const fresh = K.saved([], {mark: null}, "fix it", 1, {path: "a.py", line: 3});
const follow = K.saved(fresh, {mark: null, kind: "followup"}, "later", 2, {path: "a.py", line: 4});
const kept = K.saved(follow, {mark: 1, kind: K.kindOf(fresh[0])}, "fix it now", 3, {path: "x.py", line: 9});
const changed = K.saved(kept, {mark: 1, kind: "feedback"}, "fix it now", 4, {path: "x.py", line: 9});
const orphan = K.saved(changed, {mark: 99, kind: "followup"}, "gone", 5, {path: "b.py", line: 1});
const two = [...fresh, {id: 7, path: "c.py", line: 2, comment: "and this", kind: "blocker"}];
const gate = (marks) => K.gated("Grant", marks, where);
const sets = {a: fresh, b: changed, c: []};
const passed = K.passing([{id: "a"}, {id: "b"}, {id: "c"}], (item) => sets[item.id]);
console.log(JSON.stringify({
  fresh, follow, kept, changed, orphan,
  kinds: [K.kindOf({}), K.kindOf({kind: "x"}), K.kindOf(null), K.DEFAULT],
  gates: [[], fresh, follow.slice(1), changed, two].map(gate),
  passing: {kept: passed.kept.map((item) => item.id), skipped: passed.skipped.map((item) => item.id)},
  text: K.followText("review", "0123456789abcdef", ["a.py:4: later", "b.py:1: gone"]),
  tones: K.NAMES.map((name) => [name, K.KINDS[name].label, K.KINDS[name].tone]),
}));
"""
WIRING_PROBE = r"""
const vm = require("vm");
const LineKinds = require(process.argv[2]);
const flat = (node) => (node === null || node === undefined ? [] : typeof node === "string" ? [node] : (node.kids || []).flatMap(flat));
const h = (tag, attrs, ...kids) => ({tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false), addEventListener: () => null, focus: () => null});
const blocker = {id: 1, path: "a.py", from: 3, until: 3, line: 3, comment: "fix it", kind: "blocker"};
const later = {id: 2, path: "a.py", from: 4, until: 4, line: 4, comment: "later", kind: "followup"};
const sandbox = {
  LineKinds, h, MatchRisk: {riskOf: () => ""}, out: {}, submitted: [], toasts: [], sheets: [], decided: [],
  lines: new Map([["ask:held", [blocker, later]], ["ask:free", [later]]]),
  lineMarksOf: (ref) => sandbox.lines.get(ref) || [],
  keyOf: (item) => `${item.kind}:${item.id}`,
  lineSpanOf: (mark) => `${mark.path}:${mark.from}`,
  lineNoteOf: (mark) => `${mark.path}:${mark.from}: ${mark.comment}`,
  toast: (title, lines, ok) => sandbox.toasts.push([title, lines, ok]),
  collecting: () => false, collect: () => null, acceptRule: () => null, openItem: () => null, shownPick: (label) => label, short: (text) => text, viewOf: () => ({}),
  entryOf: (item, verb, label) => ({kind: item.kind, id: item.id, verb, label}),
  submit: (entries) => { sandbox.submitted.push(entries.map((entry) => entry.id)); return true; },
  withGrantNotes: (item, granted) => granted,
  deniable: () => true, batchable: () => true, solo: () => false, grantLabel: () => "",
  pill: () => null, ITEM_LABELS: {}, KIND_TONES: {}, pickChips: () => null, revealed: (words) => words, titleOfItem: (item) => item.title, strange: () => false, prUnshown: () => false, reviewFacts: () => null, diffBlocks: () => null, commandChip: () => null, SIGNED_FIELD: {}, signedField: () => null, askFacts: () => null,
  renderedDiff: () => null, DENY_REASON: 2000, diffView: {opened: new Set()}, revealedKeys: () => new Set(), closeSheet: () => null, grantSolo: () => true, denialOf: () => ({}), mentionWire: () => "", setLineMarks: () => null, lineNotes: () => "",
  openSheet: (label, body) => sandbox.sheets.push(body.flatMap(flat)), denyNote: () => "", grantNote: () => "", reasonChips: () => null, btn: () => null, openGate: () => null,
  cards: new Map([["review:held", [blocker, later]], ["review:free", [later]]]),
  marksOf: (card) => sandbox.cards.get(card.id) || [],
  lineWhere: (path, line) => `${path}:${line}`,
  markLine: (mark) => `${mark.path}:${mark.line}: ${mark.comment}`,
  unreleasable: () => "", needsPick: () => false, acceptLabel: () => "", refusedHere: () => false, PICK_AT_LEAST_ONE: "pick",
  Shortcuts: {hint: (id, hint) => hint},
  decide: (card, verdict) => sandbox.decided.push([card.id, verdict]),
  SignItems: require(require("path").join(process.argv[2], "..", "signitems.js")), AWAITS_WHY: "waits", UNOPENED_WHY: "open first", filesSeen: () => null, unseen: {}, unseenOf: (card) => sandbox.unseen[card.id] || [], onSummary: () => false,
};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const ask = (id) => ({kind: "ask", id, title: id});
  const card = (id) => ({id, ref: id, kind: "commit", title: id, gate: "pass", files: [], diff_sha256: "d"});
  out.approve = [approveOne(ask("held")), approveOne(ask("free"))];
  out.approved = submitted.splice(0);
  bulk([ask("held"), ask("free")], "Grant all green", false);
  out.bulk = sheets.pop();
  bulk([ask("held"), ask("free")], "Deny selection", true);
  out.denyBulk = sheets.pop();
  const button = () => ({disabled: false, attrs: {}, dataset: {}, setAttribute(key, value) { this.attrs[key] = value; }, toggleAttribute(key, force) { if (force) { this.attrs[key] = ""; } else { delete this.attrs[key]; } return Boolean(force); }, querySelector: () => null, appendChild: (kid) => kid});
  out.accept = [card("review:held"), card("review:free")].map((one) => {
    const found = button();
    syncAccept(found, one);
    return [found.disabled, found.attrs["aria-label"], found.dataset.tip];
  });
  out.running = [["running", "runs"], ["terminal", "runs in a shell"]].map(([kind, why]) => {
    const found = button();
    syncAccept(found, {...card("review:free"), blocked: why, blocked_kind: kind});
    return [found.disabled, found.dataset.tip.startsWith("Accept: not possible now")];
  });
  acceptCard(card("review:held"));
  acceptCard(card("review:free"));
  out.decided = decided;
  const accept = {verdict: "accept"};
  const plan = releasePlan([[card("review:held"), accept], [card("review:free"), accept], [card("review:gone"), {verdict: "reject"}]]);
  out.plan = Object.fromEntries(Object.entries(plan).map(([name, pairs]) => [name, pairs.map(([one]) => one.id)]));
  const old = {id: "review:old", ref: "review:old", kind: "commit", title: "old", gate: "pass", files: null};
  const mixed = releasePlan([[old, accept], [card("review:free"), accept]]);
  out.unshipped = [mixed.skipped.map(([one]) => one.id), mixed.rest.map(([one]) => one.id), mixed.bad.length];
  const row = {id: "operator:row", ref: "operator:row", kind: "command", title: "row", gate: "", files: [], awaits: ["abc"]};
  const alone = releasePlan([[row, accept]]);
  const together = releasePlan([[row, accept], [card("review:abc"), accept]]);
  out.awaits = [alone.skipped.map(([one, , why]) => [one.id, why]), alone.rest.length, together.skipped.length, together.rest.map(([one]) => one.id)];
  out.toasts = toasts.map(([title]) => title);
  unseen["review:held"] = [{path: "a.py"}];
  unseen["review:free"] = [{path: "b.py"}];
  out.unseen = [card("review:held"), card("review:free")].map((one) => {
    const found = button();
    syncAccept(found, one);
    return [found.disabled, found.attrs["aria-label"], found.dataset.tip];
  });
  out.unseenStale = (() => {
    const found = button();
    syncAccept(found, {...card("review:free"), stale: true, stale_reason: "the diff moved on"});
    return [found.disabled, found.dataset.tip];
  })();
  const again = releasePlan([[card("review:free"), accept]]);
  out.unseenPlan = [again.skipped.map(([one, , why]) => [one.id, why]), again.rest.length];
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def extracted() -> str:
    parts = []
    for page, names in PARTS.items():
        source = page.read_text(encoding="utf-8")
        for name in names:
            found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
            if found is None:
                raise AssertionError(f"{name} not found in {page}")
            parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def node(*args: str) -> dict:
    done = subprocess.run(["node", "-e", *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def gateless(scratch: Path) -> Path:
    """Returns:
        A copy of linekinds.js whose blockers() finds none: the gate removed,
        the negative control's module.
    """
    source = KINDS.read_text(encoding="utf-8")
    if GATE not in source:
        raise AssertionError(f"{KINDS} holds no blockers() to remove")
    copy = scratch / "linekinds.js"
    copy.write_text(source.replace(GATE, NO_GATE), encoding="utf-8")
    shutil.copy(KINDS.with_name("signitems.js"), scratch)
    return copy


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLineKinds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kinds = node(KINDS_PROBE, str(KINDS))
        cls.wired = node(WIRING_PROBE, extracted(), str(KINDS))

    def test_a_new_comment_is_a_blocker_unless_the_switch_says_otherwise(self):
        self.assertEqual(self.kinds["kinds"], ["blocker", "blocker", "blocker", "blocker"])
        self.assertEqual(self.kinds["fresh"], [{"id": 1, "path": "a.py", "line": 3, "comment": "fix it", "kind": "blocker"}])
        self.assertEqual(self.kinds["follow"][1], {"id": 2, "path": "a.py", "line": 4, "comment": "later", "kind": "followup"})

    def test_an_edit_keeps_or_changes_its_kind_in_place(self):
        self.assertEqual([(mark["id"], mark["comment"], mark["kind"]) for mark in self.kinds["kept"]], [(1, "fix it now", "blocker"), (2, "later", "followup")])
        self.assertEqual([(mark["id"], mark["path"], mark["kind"]) for mark in self.kinds["changed"]], [(1, "a.py", "feedback"), (2, "a.py", "followup")])
        self.assertEqual(self.kinds["orphan"][-1], {"id": 5, "path": "b.py", "line": 1, "comment": "gone", "kind": "followup"})

    def test_each_kind_has_its_chip_red_amber_or_grey(self):
        self.assertEqual(self.kinds["tones"], [["blocker", "Blocker", "bad"], ["followup", "Follow-up", "warn"], ["feedback", "Feedback", "neutral"]])

    def test_the_gate_holds_exactly_while_a_blocker_holds_and_names_them(self):
        gates = self.kinds["gates"]
        self.assertEqual([(gate["disabled"], gate["label"]) for gate in gates], [(False, "Grant"), (True, "Grant (1 blocker)"), (False, "Grant"), (False, "Grant"), (True, "Grant (2 blockers)")])
        self.assertIn("a.py:3: fix it", gates[1]["hint"])
        self.assertTrue(all(name in gates[4]["hint"] for name in ("a.py:3: fix it", "c.py:2: and this")))

    def test_a_bulk_grant_skips_every_card_with_a_blocker(self):
        self.assertEqual(self.kinds["passing"], {"kept": ["b", "c"], "skipped": ["a"]})

    def test_the_page_and_the_hub_write_the_same_follow_up_call(self):
        self.assertEqual(self.kinds["text"], follow_text("review", "0123456789abcdef", ["a.py:4: later", "b.py:1: gone"]))
        self.assertEqual(self.kinds["text"].splitlines()[1:], ["follow/0123456789abcdef-1 a.py:4: later", "follow/0123456789abcdef-2 b.py:1: gone"])

    def test_tasks_grant_and_bulk_grant_leave_a_blocked_card_out(self):
        self.assertEqual(self.wired["approve"][0], None)
        self.assertEqual(self.wired["approved"], [["free"]])
        self.assertIn("Grant (1 blocker): not possible now", self.wired["toasts"])
        self.assertIn("Grant 1", self.wired["bulk"])
        self.assertIn("Grant (1 blocker): held", self.wired["bulk"])
        self.assertIn("Deny 2", self.wired["denyBulk"])

    def test_match_accept_and_release_leave_a_blocked_card_out(self):
        held, free = self.wired["accept"]
        self.assertEqual(held[:2], [True, "Accept (1 blocker)"])
        self.assertIn("a.py:3: fix it", held[2])
        self.assertEqual(free[:2], [False, "Accept"])
        self.assertEqual(self.wired["decided"], [["review:free", "accept"]])
        self.assertEqual(self.wired["plan"]["skipped"], ["review:held"])
        self.assertEqual(self.wired["plan"]["rest"], ["review:free", "review:gone"])

    def test_accept_of_a_card_whose_job_runs_stays_clickable_while_a_shell_block_stays_refused(self):
        self.assertEqual(self.wired["running"], [[False, False], [True, True]])

    def test_unseen_files_keep_accept_grey_and_still_name_the_blockers_of_the_card(self):
        held, free = self.wired["unseen"]
        self.assertEqual(held[:2], [True, "Accept (1 blocker): 1 unseen"])
        self.assertIn("1 file unseen", held[2])
        self.assertIn("a.py:3: fix it", held[2])
        self.assertEqual(free[:2], [True, "Accept: 1 unseen"])
        self.assertNotIn("fix it", free[2])

    def test_unseen_files_of_a_stale_card_name_the_stale_reason_too(self):
        disabled, tip = self.wired["unseenStale"]
        self.assertTrue(disabled)
        self.assertIn("1 file unseen", tip)
        self.assertIn("the diff moved on", tip)

    def test_negative_control_a_tip_that_only_adds_the_blocker_marks_hides_the_stale_reason(self):
        tip = "revealed(held ? `${words}. ${hint}` : words)"
        source = extracted()
        self.assertIn(tip, source)
        found = node(WIRING_PROBE, source.replace(tip, "revealed(gate.disabled ? `${words}. ${gate.hint}` : words)", 1), str(KINDS))
        self.assertNotIn("the diff moved on", found["unseenStale"][1])

    def test_a_release_leaves_out_an_accepted_card_whose_files_became_unseen_again(self):
        skipped, rest = self.wired["unseenPlan"]
        self.assertEqual([one for one, _ in skipped], ["review:free"])
        self.assertTrue(skipped[0][1].startswith("open first"))
        self.assertIn("b.py", skipped[0][1])
        self.assertEqual(rest, 0)

    def test_negative_control_without_the_running_exception_accept_greys_out(self):
        rule = '  var acceptsRunning = (card) => card.blocked_kind === "running" && card.blocked_by !== "cli";'
        source = extracted()
        self.assertIn(rule, source)
        found = node(WIRING_PROBE, source.replace(rule, "  var acceptsRunning = () => false;", 1), str(KINDS))
        self.assertEqual(found["running"][0], [True, True])

    def test_a_row_waits_for_its_commit_card_and_runs_after_it_in_the_same_release(self):
        self.assertEqual(self.wired["awaits"], [[["operator:row", "waits: abc"]], 0, 0, ["review:abc", "operator:row"]])

    def test_a_commit_card_without_a_diff_is_left_out_and_never_blocks_the_others(self):
        self.assertEqual(self.wired["unshipped"], [["review:old"], ["review:free"], 0])

    def test_negative_control_without_the_gate_a_blocked_card_grants(self):
        with tempfile.TemporaryDirectory() as scratch:
            ungated = node(WIRING_PROBE, extracted(), str(gateless(Path(scratch))))
        self.assertEqual(ungated["approved"], [["held"], ["free"]])
        self.assertIn("Grant 2", ungated["bulk"])
        self.assertEqual(ungated["accept"][0][:2], [False, "Accept"])
        self.assertEqual(ungated["decided"], [["review:held", "accept"], ["review:free", "accept"]])
        self.assertEqual((ungated["plan"]["skipped"], ungated["plan"]["rest"]), ([], ["review:held", "review:free", "review:gone"]))


if __name__ == "__main__":
    unittest.main()
