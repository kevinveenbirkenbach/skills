from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

MATCH = HUB / "templates" / "page-match.js"
BLOCKS = ("toBack", "releaseLast", "deckOrder", "idleDeck", "shuffleCycle", "shuffleFree", "shuffleGlide", "shuffleStep", "shuffleLand", "matchOrder", "decisionOf")
LINES = ("RELEASE", "SHUFFLE_GLIDE_MS", "SHUFFLE_REST_MS", "lapsedCard", "DROP_KINDS", "droppable", "needsAction", "parkedLast")
PROBE = r"""
const vm = require("vm");
const sandbox = {out: {}};
vm.runInNewContext(`
  var timers = new Map();
  var clock = {now: 0, seq: 0, draws: 0};
  var window = {
    setTimeout: (fn, ms) => {
      clock.seq += 1;
      timers.set(clock.seq, {fn, at: clock.now + ms});
      return clock.seq;
    },
    clearTimeout: (id) => timers.delete(id),
  };
  var calm = {matches: false};
  var shown = {on: true};
  var matchShown = () => shown.on;
  var matchView = {order: [], decisions: new Map(), front: null, shuffle: null, flying: false, drag: null, press: null, parked: new Set()};
  var deck = [];
  var drawMatch = () => {
    clock.draws += 1;
    const cards = matchOrder(deck);
    matchView.order = parkedLast(deckOrder(matchView.order, cards, matchView.decisions.size > 0), matchView.parked);
    const byOpen = new Map(cards.filter((card) => !decisionOf(card)).map((card) => [card.id, card]));
    const rotation = matchView.order.filter((id) => id === RELEASE || byOpen.has(id));
    shuffleCycle(idleDeck(rotation, byOpen), rotation[0] || "");
    matchView.front = rotation[0] === RELEASE ? null : byOpen.get(rotation[0]) || null;
    return rotation.join(",");
  };
  var tick = (ms) => {
    const end = clock.now + ms;
    for (let due = next(end); due; due = next(end)) {
      timers.delete(due[0]);
      clock.now = due[1].at;
      due[1].fn();
    }
    clock.now = end;
  };
  var next = (end) => [...timers].filter(([, timer]) => timer.at <= end).sort((one, other) => one[1].at - other[1].at)[0];
  var reset = (cards) => {
    timers.clear();
    clock.now = 0;
    calm.matches = false;
    shown.on = true;
    Object.assign(matchView, {order: [], decisions: new Map(), front: null, shuffle: null, flying: false, drag: null, press: null, parked: new Set()});
    deck = cards;
  };
  var top = () => (matchView.front ? matchView.front.id : "release");
`, sandbox);
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext("var SHUFFLE_MS = SHUFFLE_REST_MS + SHUFFLE_GLIDE_MS;", sandbox);
vm.runInNewContext(`
  const card = (id, ts, kind) => ({id, hash: id, created_ts: ts, stale: false, blocked: kind ? "not now" : "", blocked_kind: kind === "held" ? "" : kind});
  out.needs = [card("a", 1, ""), card("r", 1, "running"), card("q", 1, "queued"), card("u", 1, "unrunnable"), card("h", 1, "held"), card("e", 1, "expired"), card("c", 1, "claude"), {...card("s", 1, ""), stale: true}].map(needsAction);
  out.within = SHUFFLE_MS;

  reset([card("q1", 1, "queued"), card("a", 2, ""), card("q2", 3, "running"), card("d", 0, "")]);
  matchView.decisions.set("d", {verdict: "accept", hash: "d"});
  out.order = drawMatch();
  out.orderArmed = timers.size;
  matchView.order = matchView.order.filter((id) => id !== "a");
  matchView.order.push("a");
  out.later = drawMatch();
  tick(3 * SHUFFLE_MS);
  out.releaseStill = drawMatch();

  reset([card("q1", 1, "queued"), card("q2", 2, "running")]);
  out.idle = drawMatch();
  deck = [...deck, card("a2", 9, "")];
  out.arrived = drawMatch();

  reset([card("q1", 1, "queued"), card("q2", 2, "running"), card("q3", 3, "queued")]);
  drawMatch();
  tick(SHUFFLE_MS - 1);
  out.before = top();
  tick(1);
  out.first = top();
  out.firstOrder = matchView.order.join(",");
  tick(SHUFFLE_MS);
  out.second = top();
  tick(SHUFFLE_MS);
  out.third = top();
  deck = [...deck, card("a3", 9, "")];
  out.stopped = drawMatch();
  out.stoppedArmed = timers.size;
  tick(3 * SHUFFLE_MS);
  out.stoppedTop = top();

  reset([card("q1", 1, "queued"), card("q2", 2, "running")]);
  calm.matches = true;
  drawMatch();
  out.calmArmed = timers.size;
  tick(3 * SHUFFLE_MS);
  out.calmTop = top();

  reset([card("q1", 1, "queued"), card("q2", 2, "running")]);
  drawMatch();
  matchView.drag = {end: () => null};
  tick(SHUFFLE_MS);
  out.dragTop = top();

  reset([card("q1", 1, "queued")]);
  drawMatch();
  out.loneArmed = timers.size;

  reset([card("q1", 1, "queued"), card("q2", 2, "running")]);
  drawMatch();
  shown.on = false;
  const draws = clock.draws;
  tick(SHUFFLE_MS);
  out.hiddenTop = top();
  out.hiddenDraws = clock.draws - draws;

  reset([card("t", 0, "terminal"), card("q1", 1, "queued"), card("q2", 2, "running")]);
  matchView.parked.add("t");
  out.parkedOrder = drawMatch();
  tick(SHUFFLE_MS);
  out.parkedTop = top();
  out.parkedLastStill = matchView.order[matchView.order.length - 1];

  reset([card("t", 0, "terminal"), card("q1", 1, "queued")]);
  matchView.parked.add("t");
  drawMatch();
  out.parkedLoneArmed = timers.size;
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def extracted() -> str:
    source = MATCH.read_text(encoding="utf-8")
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


class TestNoActionCards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, extracted()], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout)

    def test_only_a_card_blocked_on_the_runner_needs_no_action(self):
        self.assertEqual(self.data["needs"], [True, False, False, False, False, True, True, True])

    def test_action_cards_then_release_then_the_queued_cards(self):
        self.assertEqual(self.data["order"], "a,release,q1,q2")
        self.assertEqual(self.data["orderArmed"], 0)

    def test_an_action_card_sent_back_stays_before_the_queued_cards(self):
        self.assertEqual(self.data["later"], "release,a,q1,q2")

    def test_no_shuffle_while_the_release_card_waits(self):
        self.assertEqual(self.data["releaseStill"], "release,a,q1,q2")

    def test_an_arriving_action_card_goes_on_top_of_the_queued_cards(self):
        self.assertEqual((self.data["idle"], self.data["arrived"]), ("q1,q2", "a2,q1,q2"))

    def test_an_idle_deck_moves_its_top_card_to_the_bottom_every_few_seconds(self):
        self.assertLessEqual(self.data["within"], 10000)
        self.assertEqual((self.data["before"], self.data["first"], self.data["second"], self.data["third"]), ("q1", "q2", "q3", "q1"))
        self.assertEqual(self.data["firstOrder"], "q2,q3,q1")

    def test_an_arriving_action_card_stops_the_shuffle(self):
        self.assertEqual((self.data["stopped"], self.data["stoppedArmed"], self.data["stoppedTop"]), ("a3,q1,q2,q3", 0, "a3"))

    def test_reduced_motion_keeps_the_order_still(self):
        self.assertEqual((self.data["calmArmed"], self.data["calmTop"]), (0, "q1"))

    def test_a_dragged_card_is_not_shuffled_away(self):
        self.assertEqual(self.data["dragTop"], "q1")

    def test_a_lone_card_does_not_shuffle(self):
        self.assertEqual(self.data["loneArmed"], 0)

    def test_parked_cli_cards_stay_last_and_do_not_stop_the_shuffle(self):
        self.assertEqual(self.data["parkedOrder"], "q1,q2,t")
        self.assertEqual((self.data["parkedTop"], self.data["parkedLastStill"]), ("q2", "t"))

    def test_one_card_beside_a_parked_card_does_not_shuffle(self):
        self.assertEqual(self.data["parkedLoneArmed"], 0)

    def test_a_deck_out_of_sight_does_not_shuffle(self):
        self.assertEqual((self.data["hiddenTop"], self.data["hiddenDraws"]), ("q1", 0))


if __name__ == "__main__":
    unittest.main()
