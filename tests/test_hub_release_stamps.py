from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MATCH = (TEMPLATES / "page-match.js", TEMPLATES / "page-released.js")
NAMES = ("RELEASE", "RELEASE_TICK", "RELEASE_KEPT", "RELEASE_FADE", "lapsedCard", "DROP_KINDS", "droppable", "needsAction", "deckOrder", "releasedRows", "releaseCard")
PROBE = r"""
const vm = require("vm");
const ReleaseStates = require(process.argv[2]);
class El {
  constructor(tag, attrs, kids) { this.tag = tag; this.attrs = attrs; this.kids = kids; this.dataset = {}; }
  setAttribute(key, value) { this.attrs[key] = value; }
  all() { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
}
const h = (tag, attrs, ...kids) => new El(tag, attrs || {}, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false && kid !== ""));
const clock = {now: 1000000};
const timers = [];
const sandbox = {
  ReleaseStates, h, timers, clockNow: clock, out: {},
  matchView: {released: new Map(), releasing: false, release: null, lingers: 0, releaseTick: null, backlog: []},
  state: {inbox: []},
  keyOf: (item) => `${item.kind}:${item.id}`,
  window: {setTimeout: (run, ms) => timers.push(ms), clearTimeout: () => null},
  drawMatch: () => null,
  picked: [],
  decided: () => sandbox.picked,
  releasePlan: (pairs) => ({lone: [], rest: pairs, dismissals: [], gone: [], held: [], bad: []}),
  unreleasable: () => "",
  undoWords: () => "S undoes it",
  matchAct: (cls) => h("button", {class: `match-act ${cls}`}),
  revealed: (words) => words,
  widenToggle: () => null,
  icon: () => null,
  paint: () => null,
  draggable: () => null,
  releasedRow: (row) => h("li", {class: "match-decision", "data-card": row.card.id, "data-release": row.state.name}),
  overviewRow: (card, decision) => h("li", {class: "match-decision", "data-card": card.id, "data-verdict": decision.verdict}),
};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext("Date.now = () => clockNow.now;", sandbox);
vm.runInNewContext(`
  const at = (ms) => { clockNow.now = ms; };
  const card = (id, kind) => ({id, ref: id, kind, title: id, agent: "Stage"});
  const accept = {verdict: "accept"};
  const commit = card("review:c", "commit");
  const command = card("operator:o", "command");
  const ask = card("ask:a", "ask");
  const fresh = card("review:n", "commit");
  const ids = (article) => article.all().filter((node) => node.attrs.class === "match-decision").map((node) => [node.attrs["data-card"], node.attrs["data-release"] || node.attrs["data-verdict"]]);
  const duplicated = (rows) => [...new Set(rows.map(([id]) => id).filter((id, index, list) => list.indexOf(id) !== index))];

  picked = [[commit, accept], [command, accept], [ask, accept]];
  out.before = ids(releaseCard([], 0, releasedRows()).card);
  [[commit, accept], [command, accept], [ask, accept]].forEach(([c, d]) => matchView.released.set(c.id, {card: c, decision: d, phase: "key"}));
  const keyed = releasedRows();
  out.during = ids(releaseCard([], 0, keyed).card);
  out.twoLists = duplicated([...keyed.map((row) => [row.card.id, row.state.name]), ...picked.map(([c, d]) => [c.id, d.verdict])]);
  out.duringShows = ReleaseStates.cardShows(picked.length, keyed.map((row) => row.state.name), matchView.lingers, Date.now());

  at(1000000);
  [commit, command, ask].forEach((c) => { matchView.released.get(c.id).phase = "signed"; });
  state.inbox = [{kind: "operator", id: "o", job: {status: "running"}}];
  picked = [[fresh, accept]];
  matchView.lingers = Date.now() + RELEASE_KEPT;
  timers.length = 0;
  const signed = releasedRows();
  out.after = ids(releaseCard([], 0, signed).card);
  out.afterDuplicated = duplicated(out.after);
  out.wake = timers.slice(-1)[0];
  out.stamps = signed.map((row) => [row.card.id, row.stamp && row.stamp.symbol, row.stamp && row.stamp.label]);

  const names = () => releasedRows().map((row) => row.state.name);
  picked = [];
  const shows = (ms) => { at(1000000 + ms); return ReleaseStates.cardShows(picked.length, names(), matchView.lingers, Date.now()); };
  out.linger = [shows(0), shows(1000), shows(2000)];
  out.order = deckOrder(["release", "operator:o"], [{...command, blocked: "runs", blocked_kind: "running"}], shows(2000));
  out.orderKey = deckOrder(["release", "operator:o"], [{...command, blocked: "runs", blocked_kind: "running"}], ReleaseStates.cardShows(0, ["key", "done"], 0, Date.now()));

  state.inbox = [{kind: "operator", id: "o", job: {status: "failed", code: 2}}];
  at(1000000 + RELEASE_FADE - 1);
  out.fading = releasedRows().map((row) => [row.card.id, row.state.name]);
  at(1000000 + RELEASE_FADE);
  out.faded = releasedRows().map((row) => [row.card.id, row.state.name]);
  at(1000000 + 60 * RELEASE_FADE);
  state.inbox = [];
  out.failedStays = releasedRows().map((row) => [row.card.id, row.stamp.symbol, row.stamp.label]);
  out.bounds = [RELEASE_KEPT, RELEASE_FADE];
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""
STAMP_PROBE = r"""
const R = require(process.argv[1]);
const stamp = (phase, command, item) => R.stamp(R.rowState(phase, command, item));
console.log(JSON.stringify([
  stamp("key", true, null),
  stamp("signed", true, {job: null}),
  stamp("signed", true, {job: {status: "queued"}}),
  stamp("signed", true, {job: {status: "running"}}),
  stamp("signed", true, {job: {status: "done", code: 0}}),
  stamp("signed", true, {job: {status: "failed", code: 3}}),
  stamp("signed", false, {job: null}),
].map((found) => found && [found.name, found.symbol, found.label])));
"""


def extracted() -> str:
    source = "\n".join(path.read_text(encoding="utf-8") for path in MATCH)
    parts = []
    for name in NAMES:
        found = re.search(rf"^  const {name} = [^\n]*;$", source, re.MULTILINE) or re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def node(*args: str) -> object:
    done = subprocess.run(["node", "-e", *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestReleaseStamps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node(PROBE, extracted(), str(TEMPLATES / "releasestates.js"))
        cls.stamps = node(STAMP_PROBE, str(TEMPLATES / "releasestates.js"))

    def test_each_card_has_one_row_before_during_and_after_its_release(self):
        self.assertEqual(self.found["before"], [["review:c", "accept"], ["operator:o", "accept"], ["ask:a", "accept"]])
        self.assertEqual(self.found["during"], [["review:c", "key"], ["operator:o", "key"], ["ask:a", "key"]])
        self.assertEqual(self.found["after"], [["review:c", "done"], ["operator:o", "runs"], ["ask:a", "done"], ["review:n", "accept"]])
        self.assertEqual(self.found["afterDuplicated"], [])

    def test_negative_control_the_two_list_render_is_found(self):
        self.assertEqual(self.found["twoLists"], ["review:c", "operator:o", "ask:a"])

    def test_the_stamp_follows_the_job_state_with_its_words_for_the_tooltip(self):
        self.assertEqual(self.stamps, [
            None, ["signed", "✍️", "Signing"], ["runs", "⏳", "Running"], ["runs", "⏳", "Running"],
            ["done", "✅", "Done"], ["failed", "❌", "Exit 3"], ["done", "✅", "Done"],
        ])
        self.assertEqual(self.found["stamps"], [["review:c", "✅", "Done"], ["operator:o", "⏳", "Running"], ["ask:a", "✅", "Done"]])

    def test_the_release_card_shows_while_the_key_waits_then_lingers_one_to_two_seconds(self):
        self.assertTrue(self.found["duringShows"])
        self.assertEqual(self.found["linger"], [True, True, False])
        self.assertEqual(self.found["orderKey"], ["release", "operator:o"])
        self.assertLessEqual(self.found["wake"], self.found["bounds"][0])

    def test_negative_control_a_fully_signed_batch_keeps_no_release_card(self):
        self.assertEqual(self.found["order"], ["operator:o"])

    def test_done_cards_fade_and_a_failed_one_keeps_its_exit_also_once_the_inbox_drops_it(self):
        self.assertEqual(self.found["fading"], [["review:c", "done"], ["operator:o", "failed"], ["ask:a", "done"]])
        self.assertEqual(self.found["faded"], [["operator:o", "failed"]])
        self.assertEqual(self.found["failedStays"], [["operator:o", "❌", "Exit 2"]])


if __name__ == "__main__":
    unittest.main()
