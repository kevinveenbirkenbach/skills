from __future__ import annotations

import functools
import unittest

from test_hub_harbour_motion import PRELUDE, probe

PROBE = PRELUDE + r"""
const shipped = (repo, tags, ci = null) => ({[repo]: {merged: [], changelog: [], gates: [], ci, tags}});
const harbourOf = (...entries) => ({releases: Object.assign({}, ...entries)});
const feedAt = (one, t, harbour) => E.feed(one, {state: {...base, until: t, now: t}, harbour}, t);
const old = [[500, "0.9.0"]];
const tagged = [...old, [990, "1.2.3"]];
const later = [...tagged, [1035, "1.3.0"]];

const heard = [];
const sound = engine({}, heard);
feedAt(sound, 1000, harbourOf(shipped("alpha", old, {state: "green", ts: 400})));
feedAt(sound, 1010, harbourOf(shipped("alpha", tagged)));
feedAt(sound, 1015, {releases: {alpha: null}});
feedAt(sound, 1020, harbourOf(shipped("alpha", tagged, {state: "red", ts: 1015})));
feedAt(sound, 1030, harbourOf(shipped("alpha", tagged, {state: "red", ts: 1015})));
E.seek(sound, 1000, 1040);
feedAt(sound, 1040, harbourOf(shipped("alpha", later, {state: "green", ts: 1036})));
E.live(sound);
feedAt(sound, 1050, harbourOf(shipped("alpha", later, {state: "green", ts: 1036})));
out.heard = heard;
out.mute = (() => {
  try {
    const mute = Object.assign(E.create({classes, table: {sprites: []}}), {anchors: spot});
    feedAt(mute, 1000, harbourOf(shipped("alpha", old, {state: "green", ts: 400})));
    feedAt(mute, 1010, harbourOf(shipped("alpha", tagged, {state: "red", ts: 1005})));
    return E.view(mute, 1012, look).ships.get("alpha").departure;
  } catch (error) {
    return String(error);
  }
})();

const pierOf = (repo, x) => ({id: `repo:${repo}`, kind: "pier", repo, box: box(x, 10, 10, 2)});
const pairHeard = [];
const pair = engine({anchors: {...spot, piers: [pierOf("alpha", 40), pierOf("beta", 55), pierOf("gamma", 70)]}}, pairHeard);
feedAt(pair, 1000, harbourOf(shipped("alpha", old), shipped("beta", [[600, "2.0.0"]])));
feedAt(pair, 1010, {releases: {...shipped("alpha", tagged), beta: null, ...shipped("gamma", [[1005, "3.0.0"]])}});
out.pair = Object.fromEntries([...E.view(pair, 1012, look).ships].map(([repo, ship]) => [repo, {unknown: ship.unknown, version: ship.stage.tag && ship.stage.tag.version, sails: Boolean(ship.departure)}]));
out.pairHeard = pairHeard;

const reopenHeard = [];
const again = engine({}, reopenHeard);
feedAt(again, 1000, harbourOf(shipped("alpha", old)));
E.reopen(again);
feedAt(again, 1010, harbourOf(shipped("alpha", tagged)));
out.reopened = {departure: E.view(again, 1012, look).ships.get("alpha").departure, heard: reopenHeard};

const ahead = engine();
E.feed(ahead, {state: {...base, until: 1000, now: 1000}, harbour: null}, 1000);
E.feed(ahead, {state: {...base, radio: [row("post", 1100)], until: 1100, now: 1100}, harbour: null}, 1010);
out.ahead = [1010, 1013].map((t) => E.view(ahead, t, look).items.map(({id, p}) => ({id, p})));

const spanOf = (since) => {
  const one = engine();
  E.feed(one, {state: {...base, since, until: 2000, now: 2000}, harbour: null}, 2000);
  return E.span(one, 2000);
};
out.span = {inverted: spanOf(3000), normal: spanOf(1500)};
const clockOf = (one) => ({mode: one.clock.mode, playing: one.clock.playing, speed: one.clock.speed});
const played = (speed) => {
  const one = engine();
  E.play(one, true, 2000, speed);
  return clockOf(one);
};
out.play = {untouched: clockOf(engine()), ...Object.fromEntries([["infinity", Infinity], ["nan", NaN], ["zero", 0], ["negative", -5], ["tour", 1600]].map(([name, speed]) => [name, played(speed)]))};
const replayed = engine();
E.seek(replayed, 1000, 2000);
E.play(replayed, true, 2000);
const seconds = [2000, 2001, 2016].map((wall) => E.time(replayed, wall));
const stepped = (from, steps, wall) => {
  const one = engine();
  if (from !== null) {
    E.seek(one, from, wall);
  }
  E.step(one, steps, wall);
  return [one.clock.mode, E.time(one, wall)];
};
out.clock = {
  seconds, before: E.time(replayed, 2016.5), running: replayed.clock.mode, end: E.time(replayed, 2017), after: clockOf(replayed), later: E.time(replayed, 2100),
  back: stepped(1500, -1, 2000), on: stepped(1500, 1, 2000), last: stepped(1970, 1, 2000), fromLive: stepped(null, -1, 2000), stays: stepped(null, 1, 2000),
};
const marked = (harbour, radio) => {
  const one = engine();
  E.feed(one, {state: {...base, radio, until: 2000, now: 2000}, harbour}, 2000);
  E.seek(one, 1001, 2000);
  return [...E.view(one, 2000, look).marks.keys()];
};
out.marks = {all: E.MARKS, both: marked({releases: null}, [row("mayday", 1000)]), neither: marked(harbourOf(shipped("alpha", old)), [row("post", 1000)])};
out.keys = F.tags({alpha: {tags: [[990, "1.2.3"], [990, "1.2.4"], [990, "1.2.3"]]}}).map((event) => event.key);
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    return probe(PROBE)


class TestHarbourEngine(unittest.TestCase):
    def test_live_the_engine_emits_sailed_once_per_departure_and_ci_once_per_known_change_and_nothing_while_replaying(self):
        self.assertEqual(probed()["heard"], [["sailed", {"repository": "alpha", "version": "1.2.3"}], ["ci", {"repository": "alpha", "state": "red", "before": "green"}]])

    def test_an_engine_made_without_emit_sails_and_changes_weather_without_throwing(self):
        self.assertEqual(probed()["mute"], {"version": "1.2.3", "p": 0.25})

    def test_an_unknown_repository_keeps_its_last_ship_marked_unknown_beside_known_ones_and_a_first_seen_one_does_not_sail(self):
        found = probed()
        self.assertEqual(found["pair"], {
            "alpha": {"unknown": False, "version": "1.2.3", "sails": True},
            "beta": {"unknown": True, "version": "2.0.0", "sails": False},
            "gamma": {"unknown": False, "version": "3.0.0", "sails": False},
        })
        self.assertEqual(found["pairHeard"], [["sailed", {"repository": "alpha", "version": "1.2.3"}]])

    def test_a_reopened_harbour_forgets_the_tags_it_listed_so_no_old_tag_sails(self):
        self.assertEqual(probed()["reopened"], {"departure": None, "heard": []})

    def test_a_live_event_stamped_ahead_of_the_browser_clock_moves_from_the_browsers_now(self):
        self.assertEqual(probed()["ahead"], [[{"id": "radio:1100 Ann 0>s-bob", "p": 0}], []])

    def test_a_second_at_sixty_times_replays_a_minute_and_the_replay_is_live_once_it_reaches_now(self):
        found = probed()["clock"]
        self.assertEqual(found["seconds"], [1000, 1060, 1960])
        self.assertEqual((found["before"], found["running"]), (1990, "replay"))
        self.assertEqual((found["end"], found["after"]["mode"], found["after"]["playing"], found["later"]), (2017, "live", False, 2100))

    def test_a_step_goes_one_minute_back_or_on_and_a_step_to_now_is_live(self):
        found = probed()["clock"]
        self.assertEqual((found["back"], found["on"]), (["replay", 1440], ["replay", 1560]))
        self.assertEqual((found["last"], found["stays"]), (["live", 2000], ["live", 2000]))
        self.assertEqual(found["fromLive"], ["replay", 1940])

    def test_the_replay_span_never_starts_after_now(self):
        self.assertEqual(probed()["span"], {"inverted": [2000, 2000], "normal": [1500, 2000]})

    def test_play_takes_only_a_finite_speed_above_zero_and_leaves_the_clock_otherwise(self):
        found = probed()["play"]
        for name in ("infinity", "nan", "zero", "negative"):
            with self.subTest(speed=name):
                self.assertEqual(found[name], found["untouched"])
        self.assertEqual(found["tour"], {"mode": "replay", "playing": True, "speed": 1600})

    def test_every_mark_the_view_sets_is_listed_in_marks_and_a_quiet_yard_sets_none(self):
        found = probed()["marks"]
        self.assertEqual(len(set(found["both"])), 2, found)
        self.assertLessEqual(set(found["both"]), set(found["all"]))
        self.assertEqual(found["neither"], [])

    def test_two_tags_of_one_second_have_their_own_keys_and_one_tag_listed_twice_shares_one(self):
        keys = probed()["keys"]
        self.assertEqual((len(keys), len(set(keys)), keys[0] == keys[2]), (3, 2, True))


if __name__ == "__main__":
    unittest.main()
