"""Exercise requirement 139: an idle Match deck glides its front card back for 1 s, then rests for 2 s."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
STYLE = HUB / "templates" / "style-match.css"
BLOCKS = ("toBack", "releaseLast", "deckOrder", "idleDeck", "shuffleCycle", "shuffleFree", "shuffleGlide", "shuffleStep", "shuffleLand", "matchOrder", "decisionOf")
LINES = ("RELEASE", "SHUFFLE_GLIDE_MS", "SHUFFLE_REST_MS", "lapsedCard", "DROP_KINDS", "droppable", "needsAction")
GLIDE_RULE = re.compile(r"^\.match-deck\[data-shuffle\] > \.match-card\.front, \.match-deck\[data-shuffle\] > \.match-layer\[data-depth=\"1\"\] \{ transition: ([^}]*); \}$", re.MULTILINE)
PROBE = r"""
const vm = require("vm");
const sandbox = {out: {}};
vm.runInNewContext(`
  var timers = new Map();
  var clock = {now: 0, seq: 0};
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
  var log = [];
  var marked = (store) => new Proxy(store, {
    set: (target, key, value) => {
      log.push([clock.now, key, value]);
      target[key] = value;
      return true;
    },
    deleteProperty: (target, key) => {
      log.push([clock.now, key, null]);
      delete target[key];
      return true;
    },
  });
  var deck = {dataset: marked({}), getBoundingClientRect: () => log.push([clock.now, "layout", deck.dataset.shuffle])};
  var front = {dataset: marked({})};
  var matchView = {order: [], decisions: new Map(), front: null, shuffle: null, flying: false, drag: null, press: null, parked: new Set(),
    dom: {stack: {querySelector: (selector) => (selector === ".match-deck" ? deck : selector === ".match-card.front" ? front : null)}}};
  var cards = [];
  var fronts = [];
  var drawMatch = () => {
    deck.dataset = marked({});
    front.dataset = marked({});
    const ordered = matchOrder(cards);
    matchView.order = deckOrder(matchView.order, ordered, false);
    const byOpen = new Map(ordered.map((card) => [card.id, card]));
    const rotation = matchView.order.filter((id) => byOpen.has(id));
    shuffleCycle(idleDeck(rotation, byOpen), rotation[0] || "");
    matchView.front = byOpen.get(rotation[0]) || null;
    if (!fronts.length || fronts[fronts.length - 1][1] !== rotation[0]) {
      fronts.push([clock.now, rotation[0]]);
    }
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
  var reset = (deckCards, reduced) => {
    timers.clear();
    clock.now = 0;
    calm.matches = reduced;
    log = [];
    fronts = [];
    Object.assign(matchView, {order: [], decisions: new Map(), front: null, shuffle: null, flying: false, drag: null, press: null, parked: new Set()});
    cards = deckCards;
    drawMatch();
  };
  var card = (id, ts, kind) => ({id, hash: id, created_ts: ts, stale: false, blocked: kind ? "not now" : "", blocked_kind: kind});
  var top = () => (matchView.front ? matchView.front.id : "");
`, sandbox);
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  out.cycle = [SHUFFLE_GLIDE_MS, SHUFFLE_REST_MS];
  reset([card("q1", 1, "queued"), card("q2", 2, "running"), card("q3", 3, "queued")], false);
  tick(1999);
  out.restStill = top();
  tick(1);
  out.gliding = {top: top(), shuffle: deck.dataset.shuffle, steps: log.filter(([, key]) => key === "shuffle" || key === "layout").map(([at, key, value]) => [at, key, value])};
  tick(999);
  out.beforeLand = top();
  tick(1);
  out.landed = {top: top(), sinking: log.filter(([, key]) => key === "fly").map(([at, , value]) => [at, value])};
  tick(9000);
  out.fronts = fronts;

  reset([card("q1", 1, "queued"), card("q2", 2, "running"), card("q3", 3, "queued")], true);
  tick(9000);
  out.calm = {top: top(), armed: timers.size, glides: log.filter(([, key]) => key === "shuffle").length, fronts};

  reset([card("a", 9, ""), card("q1", 1, "queued"), card("q2", 2, "running")], false);
  tick(9000);
  out.action = {top: top(), armed: timers.size, fronts};

  reset([card("q1", 1, "queued"), card("q2", 2, "running")], false);
  tick(2000);
  matchView.drag = {end: () => null};
  tick(1000);
  out.dragged = {top: top(), shuffle: deck.dataset.shuffle === undefined ? null : deck.dataset.shuffle};
`, sandbox);
console.log(JSON.stringify(sandbox.out));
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


def probed(old: str = "", new: str = "") -> dict:
    """Args:
        old: a snippet of page-match.js to replace once, for a negative control; empty for the template as it is.
        new: its replacement.

    Returns:
        What PROBE found over the shuffle of page-match.js on a fake clock.
    """
    source = MATCH.read_text(encoding="utf-8")
    if old:
        if old not in source:
            raise AssertionError(f"page-match.js lost {old!r}")
        source = source.replace(old, new, 1)
    done = subprocess.run(["node", "-e", PROBE, extracted(source)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def front_changes(data: dict) -> list[int]:
    return [at for at, _ in data["fronts"][1:]]


class TestMatchDeckMotion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_cycle_is_a_one_second_glide_after_a_two_second_rest(self):
        self.assertEqual(self.data["cycle"], [1000, 2000])

    def test_an_idle_deck_moves_its_front_card_every_three_seconds(self):
        changes = front_changes(self.data)
        self.assertGreaterEqual(len(changes), 3, self.data["fronts"])
        for index, at in enumerate(changes, start=1):
            self.assertAlmostEqual(at, 3000 * index, delta=200, msg=self.data["fronts"])
        self.assertEqual([card for _, card in self.data["fronts"][:4]], ["q1", "q2", "q3", "q1"])

    def test_the_front_card_rests_two_seconds_then_glides_one_second_before_it_leaves(self):
        self.assertEqual(self.data["restStill"], "q1")
        self.assertEqual(self.data["gliding"]["top"], "q1")
        self.assertEqual(self.data["gliding"]["shuffle"], "glide")
        self.assertEqual(self.data["gliding"]["steps"], [[2000, "shuffle", "arm"], [2000, "layout", "arm"], [2000, "shuffle", "glide"]])
        self.assertEqual(self.data["beforeLand"], "q1")
        self.assertEqual(self.data["landed"], {"top": "q2", "sinking": [[3000, "shuffle"]]})

    def test_the_glide_is_one_smooth_ease_in_out_transition_of_both_cards(self):
        found = GLIDE_RULE.search(STYLE.read_text(encoding="utf-8"))
        self.assertIsNotNone(found)
        self.assertEqual(found.group(1), "transform 1s ease-in-out, opacity 1s ease-in-out, filter 1s ease-in-out")

    def test_reduced_motion_keeps_the_deck_still(self):
        self.assertEqual(self.data["calm"], {"top": "q1", "armed": 0, "glides": 0, "fronts": [[0, "q1"]]})

    def test_a_card_needing_action_stays_in_front(self):
        self.assertEqual(self.data["action"], {"top": "a", "armed": 0, "fronts": [[0, "a"]]})

    def test_a_drag_during_the_glide_keeps_the_card_and_ends_the_glide(self):
        self.assertEqual(self.data["dragged"], {"top": "q1", "shuffle": None})

    def test_negative_control_the_old_six_second_rest_misses_the_three_second_cycle(self):
        found = probed("const SHUFFLE_REST_MS = 2000;", "const SHUFFLE_REST_MS = 6000;")
        self.assertNotAlmostEqual(front_changes(found)[0], 3000, delta=200)


if __name__ == "__main__":
    unittest.main()
