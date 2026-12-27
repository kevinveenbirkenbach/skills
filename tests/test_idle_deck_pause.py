from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

TEMPLATES = HUB / "templates"
MATCH = TEMPLATES / "page-match.js"
BLOCKS = ("toBack", "releaseLast", "deckOrder", "idleDeck", "shuffleCycle", "deckSlot", "shuffleFree", "shuffleGlide", "shuffleStep", "shuffleLand", "holdDeck", "pauseDeck", "pauseAct", "matchOrder", "decisionOf")
LINES = ("RELEASE", "SHUFFLE_GLIDE_MS", "SHUFFLE_REST_MS", "DECK_STEP_MS", "lapsedCard", "DROP_KINDS", "droppable", "needsAction")
PROBE = r"""
const vm = require("vm");
const IdleDeck = require(process.argv[2]);
const sandbox = {out: {}, IdleDeck};
vm.runInNewContext(`
  var timers = new Map();
  var clock = {now: 0, seq: 0};
  var Date = {now: () => clock.now};
  var window = {
    setTimeout: (fn, ms) => {
      clock.seq += 1;
      timers.set(clock.seq, {fn, at: clock.now + ms});
      return clock.seq;
    },
    clearTimeout: (id) => timers.delete(id),
  };
  var calm = {matches: false};
  var matchShown = () => true;
  var Shortcuts = {hint: (key, hint) => hint};
  var named = (label, hint) => ({title: hint || label, "aria-label": label});
  var h = (tag, attrs, ...kids) => {
    const props = {};
    return {tag, attrs: attrs || {}, kids: kids.flat(), props, style: {setProperty: (name, value) => { props[name] = value; }}};
  };
  var matchView = {order: [], decisions: new Map(), front: null, shown: "", shuffle: null, paused: null, slot: "later", flying: false, drag: null, press: null, parked: new Set()};
  var deck = [];
  var drawMatch = () => {
    const cards = matchOrder(deck);
    matchView.order = deckOrder(matchView.order, cards, matchView.decisions.size > 0);
    const byOpen = new Map(cards.filter((card) => !decisionOf(card)).map((card) => [card.id, card]));
    const rotation = matchView.order.filter((id) => id === RELEASE || byOpen.has(id));
    matchView.shown = rotation[0] || "";
    deckSlot(rotation, byOpen);
    matchView.front = rotation[0] === RELEASE ? null : byOpen.get(rotation[0]) || null;
  };
  var next = (end) => [...timers].filter(([, timer]) => timer.at <= end).sort((one, other) => one[1].at - other[1].at)[0];
  var tick = (ms) => {
    const end = clock.now + ms;
    for (let due = next(end); due; due = next(end)) {
      timers.delete(due[0]);
      clock.now = due[1].at;
      due[1].fn();
    }
    clock.now = end;
  };
  var reset = (cards) => {
    timers.clear();
    clock.now = 1000;
    calm.matches = false;
    Object.assign(matchView, {order: [], decisions: new Map(), front: null, shown: "", shuffle: null, paused: null, slot: "later", flying: false, drag: null, press: null, parked: new Set()});
    deck = cards;
  };
  var top = () => (matchView.front ? matchView.front.id : "release");
  var fillOf = () => (Object.hasOwn(IdleDeck.SLOTS, matchView.slot) ? Number(pauseAct(matchView.slot).kids[0].kids[0].props["--fill"]) : null);
`, sandbox);
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  const card = (id, ts, kind) => ({id, hash: id, created_ts: ts, stale: false, blocked: kind ? "not now" : "", blocked_kind: kind});
  const idleCards = () => [card("q1", 1, "running"), card("q2", 2, "queued"), card("q3", 3, "running")];

  reset(idleCards());
  drawMatch();
  out.idle = {slot: matchView.slot, top: top(), fill: fillOf()};
  tick(SHUFFLE_REST_MS / 2);
  out.halfway = fillOf();
  pauseDeck();
  out.paused = {slot: matchView.slot, armed: Boolean(matchView.shuffle)};
  const frozen = fillOf();
  tick(1000);
  out.frozen = [frozen, fillOf()];
  tick(3 * SHUFFLE_REST_MS - 1000);
  out.pausedTop = top();
  pauseDeck();
  out.played = {slot: matchView.slot, fill: fillOf()};
  tick(SHUFFLE_REST_MS - 1);
  out.beforeStep = top();
  tick(SHUFFLE_GLIDE_MS + 1);
  out.afterStep = top();
  out.nextFill = fillOf();

  reset(idleCards());
  drawMatch();
  pauseDeck();
  deck = [...deck, card("a1", 9, "")];
  drawMatch();
  out.action = {slot: matchView.slot, paused: matchView.paused, top: top()};

  reset(idleCards());
  calm.matches = true;
  drawMatch();
  out.calm = {slot: matchView.slot, armed: Boolean(matchView.shuffle)};
  pauseDeck();
  out.calmQ = matchView.slot;

  reset([card("q1", 1, "running")]);
  drawMatch();
  out.lone = matchView.slot;
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""
UNIT = r"""
const IdleDeck = require(process.argv[1]);
const LiveLog = require(process.argv[2]);
const Ansi = require(process.argv[3]);
const output = ["\x1b[1;32mstart\x1b[0m", ...Array.from({length: 45}, (_, index) => `line ${index}`), "progress 10%\rprogress 100%"].join("\n");
console.log(JSON.stringify({
  slots: [[true, false, false], [true, true, false], [false, false, false], [false, true, false], [true, false, true], [true, true, true]].map((args) => IdleDeck.slot(...args)),
  fill: [IdleDeck.fill(1000, 1000, 3000), IdleDeck.fill(1000, 2500, 3000), IdleDeck.fill(1000, 4000, 3000), IdleDeck.fill(1000, 9000, 3000), IdleDeck.fill(1000, 500, 3000), IdleDeck.fill(1000, 2000, 0)],
  frozen: [IdleDeck.fill(1000, 5000, 3000, 1600), IdleDeck.fill(1000, 6000, 3000, 1600)],
  glyphs: Object.fromEntries(Object.entries(IdleDeck.SLOTS).map(([name, found]) => [name, found.glyph])),
  lines: LiveLog.lines(output, Ansi.parse),
  short: LiveLog.lines("\x1b[31mred\x1b[0m\tcell\n", Ansi.parse),
  none: LiveLog.lines(null, Ansi.parse),
}));
"""


def extracted(source: str) -> str:
    parts = []
    for name in LINES:
        found = re.search(rf"^  const {name} = .*;$", source, re.MULTILINE)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0).replace("const ", "var ", 1))
    for name in BLOCKS:
        found = re.search(rf"^  (?:function {name}\(|const {name} = ).*?^  }};?$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {MATCH}")
        parts.append(found.group(0).replace(f"const {name} = ", f"var {name} = "))
    return "\n".join(parts)


def probe(source: str) -> dict:
    done = subprocess.run(["node", "-e", PROBE, extracted(source), str(TEMPLATES / "idledeck.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestIdleDeckSlot(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = MATCH.read_text(encoding="utf-8")
        cls.data = probe(cls.source)
        done = subprocess.run(["node", "-e", UNIT, str(TEMPLATES / "idledeck.js"), str(TEMPLATES / "livelog.js"), str(TEMPLATES / "ansi.js")], capture_output=True, text=True, timeout=60, check=True)
        cls.unit = json.loads(done.stdout)

    def test_the_slot_per_deck_idle_paused_action_and_reduced_motion(self):
        self.assertEqual(self.unit["slots"], ["pause", "play", "later", "later", "later", "later"])
        self.assertEqual(self.unit["glyphs"], {"pause": "⏸", "play": "▶"})

    def test_an_idle_deck_shows_pause_where_later_was(self):
        self.assertEqual((self.data["idle"]["slot"], self.data["idle"]["top"]), ("pause", "q1"))

    def test_pause_keeps_the_front_card_for_three_rests_and_shows_play(self):
        self.assertEqual(self.data["paused"], {"slot": "play", "armed": False})
        self.assertEqual(self.data["pausedTop"], "q1")

    def test_play_moves_the_deck_on_after_the_rest_and_its_glide(self):
        self.assertEqual(self.data["played"]["slot"], "pause")
        self.assertEqual((self.data["beforeStep"], self.data["afterStep"]), ("q1", "q2"))

    def test_a_card_that_needs_action_brings_later_back_and_clears_the_pause(self):
        self.assertEqual(self.data["action"], {"slot": "later", "paused": None, "top": "a1"})

    def test_reduced_motion_and_a_lone_card_keep_later(self):
        self.assertEqual(self.data["calm"], {"slot": "later", "armed": False})
        self.assertEqual((self.data["calmQ"], self.data["lone"]), ("later", "later"))

    def test_the_fill_runs_from_empty_to_full_over_the_wait_to_the_next_card(self):
        self.assertEqual(self.unit["fill"], [0, 0.5, 1, 1, 0, 0])
        self.assertEqual(self.data["idle"]["fill"], 0)
        self.assertAlmostEqual(self.data["halfway"], 1 / 3, places=3)
        self.assertEqual((self.data["played"]["fill"], self.data["nextFill"]), (0, 0))

    def test_the_fill_stays_frozen_while_paused(self):
        self.assertEqual(self.unit["frozen"], [0.2, 0.2])
        first, second = self.data["frozen"]
        self.assertEqual(first, second)
        self.assertAlmostEqual(first, 1 / 3, places=3)

    def test_negative_control_without_the_pause_check_the_deck_moves_on(self):
        guard = "const runs = idle && !calm.matches && !matchView.paused;"
        self.assertIn(guard, self.source)
        moved = probe(self.source.replace(guard, "const runs = idle && !calm.matches;", 1).replace("&& !matchView.paused && !matchView.flying", "&& !matchView.flying", 1))
        self.assertNotEqual(moved["pausedTop"], "q1")

    def test_negative_control_the_later_slot_before_280_stays_later_in_an_idle_deck(self):
        before = "matchView.slot = IdleDeck.slot(idle, Boolean(matchView.paused), calm.matches);"
        self.assertIn(before, self.source)
        found = probe(self.source.replace(before, 'matchView.slot = "later";', 1))
        self.assertEqual((found["idle"]["slot"], found["paused"]["slot"]), ("later", "later"))


ACCEPT = r"""
const vm = require("vm");
const IdleDeck = require(process.argv[2]);
const ReleaseStates = require(process.argv[3]);
const h = (tag, attrs, ...kids) => ({tag, attrs: attrs || {}, kids: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false)});
const sandbox = {IdleDeck, h, icon: (name, cls) => h("svg", {class: cls ? `bi ${cls}` : "bi", "data-icon": name}), Shortcuts: {hint: (key, hint) => `${hint} · D`}};
vm.runInNewContext(process.argv[1], sandbox);
const cases = [["", null], ["", {status: "running"}], ["runs", null], ["runs", {status: "queued"}], ["needs", null], ["done", {status: "done"}], ["signed", null], ["", {status: "failed"}]];
const button = (running) => vm.runInNewContext(`matchAct("match-accept", IdleDeck.acceptGlyphs(${running}), "Accept", "Accept (swipe right)", false, () => null, "match-accept")`, sandbox);
const look = (node) => ({cls: node.attrs.class, aria: node.attrs["aria-label"], tip: node.attrs["data-tip"], title: node.attrs.title || null,
  icons: node.kids[0].kids.map((kid) => [kid.attrs["data-icon"], kid.attrs.class]), words: node.kids.length});
console.log(JSON.stringify({
  runs: cases.map(([name, job]) => IdleDeck.runs(name, job)),
  glyphs: [IdleDeck.acceptGlyphs(false), IdleDeck.acceptGlyphs(true)],
  period: IdleDeck.RUNNER.period,
  idle: look(button(false)),
  running: look(button(true)),
  table: [[false, false], [true, false], [false, true], [true, true]].map(([running, pending]) => {
    const rows = [...(running ? ["runs"] : []), ...(pending ? ["key"] : [])];
    const release = ReleaseStates.buttonState(rows, 1);
    const accept = look(button(IdleDeck.runs(pending ? "key" : "", running ? {status: "running"} : null)));
    return {running, pending, accept: [accept.aria, accept.icons.map(([name]) => name)], release: [release.name, release.disabled]};
  }),
}));
"""


def accept_probe(idle: Path) -> dict:
    source = MATCH.read_text(encoding="utf-8")
    found = re.search(r"^  function matchAct\(.*?^  }$", source, re.MULTILINE | re.DOTALL)
    if found is None:
        raise AssertionError(f"matchAct not found in {MATCH}")
    done = subprocess.run(["node", "-e", ACCEPT, found.group(0), str(idle), str(TEMPLATES / "releasestates.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAcceptWhileRunning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = accept_probe(TEMPLATES / "idledeck.js")

    def test_a_job_runs_while_its_row_runs_or_needs_you_or_its_job_is_queued_or_running(self):
        self.assertEqual(self.data["runs"], [False, True, True, True, True, False, False, False])

    def test_without_a_running_job_accept_shows_the_check_only(self):
        self.assertEqual(self.data["glyphs"][0], ["bi-check-lg"])
        self.assertEqual(self.data["idle"]["icons"], [["bi-check-lg", "bi"]])

    def test_a_running_job_keeps_accept_and_walks_standing_and_walking_without_the_check(self):
        running = self.data["running"]
        self.assertEqual((running["cls"], running["aria"]), ("match-act match-accept", "Accept"))
        self.assertEqual(running["icons"], [["bi-person-walking", "bi"], ["bi-person-standing", "bi match-act-alt"]])
        self.assertNotIn("bi-check-lg", self.data["glyphs"][1])

    def test_each_pose_lasts_between_six_and_eight_tenths_of_a_second(self):
        self.assertTrue(1200 <= self.data["period"] <= 1600, self.data["period"])

    def test_running_job_and_pending_passkey_keep_accept_and_only_the_passkey_holds_release(self):
        check, both = ["bi-check-lg"], ["bi-person-walking", "bi-person-standing"]
        self.assertEqual([(one["running"], one["pending"], one["accept"], one["release"]) for one in self.data["table"]], [
            (False, False, ["Accept", check], ["release", False]),
            (True, False, ["Accept", both], ["release", False]),
            (False, True, ["Accept", check], ["key", True]),
            (True, True, ["Accept", both], ["key", True]),
        ])

    def test_every_button_is_icon_only_with_its_words_in_the_quiet_tooltip(self):
        for found in (self.data["idle"], self.data["running"]):
            self.assertEqual((found["words"], found["title"], found["tip"]), (1, None, "Accept (swipe right) · D"))

    def test_negative_control_the_check_and_runner_before_393_fail_the_running_glyphs(self):
        source = (TEMPLATES / "idledeck.js").read_text(encoding="utf-8")
        glyphs = "const acceptGlyphs = (running) => (running ? [RUNNER.glyph, RUNNER.pose] : [\"bi-check-lg\"]);"
        self.assertIn(glyphs, source)
        with tempfile.TemporaryDirectory() as scratch:
            mutated = Path(scratch) / "idledeck.js"
            mutated.write_text(source.replace(glyphs, 'const acceptGlyphs = (running) => (running ? ["bi-check-lg", RUNNER.glyph] : ["bi-check-lg"]);', 1), encoding="utf-8")
            found = accept_probe(mutated)
        self.assertIn("bi-check-lg", found["glyphs"][1])
        self.assertNotEqual(found["running"]["icons"][0], ["bi-person-walking", "bi"])

    def test_negative_control_a_pending_passkey_counted_as_running_shows_the_runner_on_accept(self):
        source = (TEMPLATES / "idledeck.js").read_text(encoding="utf-8")
        rows = 'const RUNNING_ROWS = new Set(["runs", "needs"]);'
        self.assertIn(rows, source)
        with tempfile.TemporaryDirectory() as scratch:
            mutated = Path(scratch) / "idledeck.js"
            mutated.write_text(source.replace(rows, 'const RUNNING_ROWS = new Set(["runs", "needs", "key"]);', 1), encoding="utf-8")
            found = accept_probe(mutated)
        self.assertEqual(found["table"][2]["accept"], ["Accept", ["bi-person-walking", "bi-person-standing"]])

    def test_negative_control_ignoring_the_job_misses_a_running_job_without_a_released_row(self):
        source = (TEMPLATES / "idledeck.js").read_text(encoding="utf-8")
        runs = "const runs = (released, job) => RUNNING_ROWS.has(released) || Boolean(job && RUNNING_JOBS.has(job.status));"
        self.assertIn(runs, source)
        with tempfile.TemporaryDirectory() as scratch:
            mutated = Path(scratch) / "idledeck.js"
            mutated.write_text(source.replace(runs, "const runs = (released, job) => RUNNING_ROWS.has(released);", 1), encoding="utf-8")
            found = accept_probe(mutated)
        self.assertFalse(found["runs"][1])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLiveLogLines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", UNIT, str(TEMPLATES / "idledeck.js"), str(TEMPLATES / "livelog.js"), str(TEMPLATES / "ansi.js")], capture_output=True, text=True, timeout=60, check=True)
        cls.unit = json.loads(done.stdout)

    def test_the_back_shows_the_last_forty_lines_as_plain_text(self):
        lines = self.unit["lines"]
        self.assertEqual(len(lines), 40)
        self.assertEqual((lines[0], lines[-2], lines[-1]), ("line 7", "progress 10%", "progress 100%"))
        self.assertFalse(any("\x1b" in line for line in lines))
        self.assertEqual(self.unit["short"], ["red\tcell"])
        self.assertEqual(self.unit["none"], [])


if __name__ == "__main__":
    unittest.main()
