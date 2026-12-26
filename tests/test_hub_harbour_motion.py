from __future__ import annotations

import functools
import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
MOTION = TEMPLATES / "harbour" / "motion"
SOURCES = [TEMPLATES / "radioset.js", TEMPLATES / "page-constants.js", MOTION / "pace.js", MOTION / "feed.js", MOTION / "ship.js", MOTION / "carriers.js", MOTION / "engine.js"]
PRELUDE = r"""
const fs = require("fs");
const vm = require("vm");
const [radioPath, constantsPath, pacePath, feedPath, shipPath, carriersPath, enginePath] = process.argv.slice(1);
global.RadioSet = require(radioPath);
const P = require(pacePath);
global.HarbourFeed = require(feedPath);
global.HarbourShip = require(shipPath);
global.HarbourCarriers = require(carriersPath);
const E = require(enginePath);
const F = global.HarbourFeed;
const S = global.HarbourShip;
const C = global.HarbourCarriers;

const context = {console, JSON, Math, Date, Intl, Promise, Set, Map, Number, String, Array, Object, RegExp, Boolean, Error,
  document: {currentScript: null}, window: {location: {hash: ""}, setTimeout: () => 0, matchMedia: () => ({matches: false})}, state: {}, ui: {}, settings: {}};
const constants = fs.readFileSync(constantsPath, "utf8");
const pages = (source) => JSON.parse(vm.runInNewContext(`${source}\nJSON.stringify({table: RADIO_CLASSES, labels: CLASSES, pills: PILLS});`, {...context}));
const shared = pages(constants);
const edited = pages(constants.replace(/\bpost: \{[^}]*\}/, 'post: {label: "Letter", tone: "violet", icon: "bi-swapped", carrier: "letter"}'));
const classes = shared.table;

const box = (x, y, w, h) => ({x, y, w, h});
const person = (key, label, place, kind = "worker", figure = "agent") => ({id: `agent:${key}`, kind, principals: [key], label, box: place, figure});
const ann = person("s-ann", "Ann", box(0, 0, 1, 3));
const bob = person("s-bob", "Bob", box(21.05, 0, 1, 3));
const boss = person("op", "Kevin", box(70, 0, 1, 3), "operator", "human");
const spot = {
  people: new Map([["s-ann", ann], ["s-bob", bob], ["op", boss]]),
  workers: [ann, bob].map((one) => ({key: one.principals[0], id: one.id, names: [one.label], box: one.box})),
  piers: [{id: "repo:alpha", kind: "pier", repo: "alpha", box: box(40, 10, 10, 2)}],
  lighthouse: {x: 30, y: -10}, desk: {x: 5, y: 5}, noticeboard: {x: 50, y: 5}, railway: box(60, 0, 4, 6),
  sizes: {mailbox: [1, 1], newspaper: [1, 1]},
};
const look = {calm: false, detail: 2};
const row = (cls, ts, extra = {}) => ({ts, class: cls, from: "Ann", source: "s-ann", to: ["Bob"], targets: ["s-bob"], text: `${cls} text\nsecond line`, readers: [], ...extra});
const flat = (items) => items.map(({id, carrier, x, y, p}) => ({id, carrier, x, y, p}));
const engine = (extra = {}, heard = []) => Object.assign(E.create({classes, table: {sprites: []}, emit: (name, payload) => heard.push([name, payload])}), {anchors: spot}, extra);
const base = {radio: [], grants: [], jobs: [], tasks: [], badges: {tasks: 0}, mail: [], since: 0};
const out = {};
"""
PROBE = PRELUDE + r"""
out.radio = RadioSet.CLASSES;

const carried = (table) => Object.fromEntries(F.radio(RadioSet.CLASSES.map((cls, index) => row(cls, 1000 + index * 100)), table).map((event) => {
  const items = C.at({events: [event], startOf: (one) => one.ts, hold: 0, anchors: spot, t: event.ts + 0.5, calm: false}, table);
  return [event.cls, items.map(({carrier, icon, tone}) => ({carrier, icon, tone}))];
}));
out.table = classes;
out.carried = carried(classes);
out.radioPage = {labels: shared.labels, pills: shared.pills, edited: {label: edited.labels.post, pill: edited.pills.post}};
out.swapped = carried(edited.table);
out.silenced = carried({...classes, post: {...classes.post, carrier: null}});
const toBoss = F.radio([row("post", 1000, {to: ["Kevin"], targets: ["op"]}), row("post", 1001, {to: ["Kevin", "Gone"], targets: ["op", "s-gone"]})], classes);
out.toBoss = C.at({events: toBoss, startOf: (one) => one.ts, hold: 0, anchors: spot, t: 1001.5, calm: false}, classes).map(({id, to, pin}) => ({id, to, pin}));
const sprites = {sprites: [{name: "mailbox", world: [1, 1]}, {name: "newspaper", world: [1, 1]}]};
const crowd = [ann, boss, person("a-1", "Apprentice", box(80, 0, 1, 3), "apprentice"), person("p-1", "Guest", box(85, 0, 1, 3), "person", "human"),
  person("s-zed", "Board", box(90, 0, 1, 3), "station", null)];
out.people = [...C.anchors({entities: crowd}, sprites).people.keys()];

const replay = engine();
E.feed(replay, {state: {...base, radio: [row("post", 1000), row("post", 1000.5, {to: ["Gone"], targets: ["s-gone"]})], until: 2000, now: 2000}, harbour: null}, 2000);
out.liveOld = E.view(replay, 2000, look).items.length;
const pinned = (items) => items.map(({id, x, y, pin}) => ({id, x, y, pin}));
out.replay = [1015, 1030, 1045, 1059, 1061].map((t) => {
  E.seek(replay, t, 2000);
  return pinned(E.view(replay, 2000, look).items);
});
E.play(replay, false, 2000, 1600);
out.tourFlight = [1400, 1061].map((t) => {
  E.seek(replay, t, 2000);
  return pinned(E.view(replay, 2000, look).items);
});

const live = engine();
const post = (ts) => row("post", ts);
E.feed(live, {state: {...base, radio: [post(995)], until: 1000, now: 1000}, harbour: null}, 1000);
out.baseline = flat(E.view(live, 1001, look).items);
E.feed(live, {state: {...base, radio: [post(995), post(1005)], until: 1010, now: 1010}, harbour: null}, 1010);
out.fresh = flat(E.view(live, 1011.5, look).items);
E.feed(live, {state: {...base, since: -604800, radio: [post(300), post(995), post(1005)], until: 1012, now: 1012}, harbour: null}, 1012);
out.widened = flat(E.view(live, 1012, look).items).map((item) => item.id);
E.feed(live, {state: {...base, radio: [], until: 1100, now: 1100}, harbour: null}, 1100);
out.pruned = live.starts.size;
E.feed(live, {state: {...base, radio: [post(1005)], until: 1101, now: 1101}, harbour: null}, 1101);
out.relisted = flat(E.view(live, 1101.5, look).items);
const same = {state: {...base, radio: [post(1005)], until: 1102, now: 1102}, harbour: null};
E.feed(live, same, 1102);
const kept = live.history;
out.memo = {again: E.feed(live, same, 1103), kept: live.history === kept};
const quiet = engine();
const listing = (radio, until) => ({state: {...base, radio: radio.map(post), until, now: until}, harbour: null});
E.feed(quiet, listing([995], 1000), 1000);
out.quiet = {copy: E.feed(quiet, listing([995], 1000), 1010), older: E.feed(quiet, listing([990, 995], 1000), 1020)};
E.seek(quiet, 995, 1030);
out.quiet.replayed = E.feed(quiet, listing([980, 990, 995], 1000), 1030);
E.live(quiet);
E.feed(quiet, listing([980, 990, 995], 1000), 1035);
out.quiet.flushed = E.feed(quiet, listing([980, 990, 995], 1000), 1036);
out.quiet.fresh = E.feed(quiet, listing([980, 990, 995, 1039], 1040), 1040);
const back = engine();
E.feed(back, {state: {...base, radio: [post(1005)], until: 1010, now: 1010}, harbour: null}, 1010);
E.feed(back, {state: {...base, radio: [], until: 990, now: 990}, harbour: null}, 1011);
E.feed(back, {state: {...base, radio: [post(995), post(1005)], until: 1012, now: 1012}, harbour: null}, 1012);
out.backwards = flat(E.view(back, 1012.5, look).items);

const job = (id, finished) => ({id, task: "operator/x", code: 0, finished});
const jobs = engine();
E.feed(jobs, {state: {...base, jobs: [job("b", 900)], until: 1000, now: 1000}, harbour: null}, 1000);
E.feed(jobs, {state: {...base, jobs: [job("c", 1015), job("b", 900)], until: 1020, now: 1020}, harbour: null}, 1020);
out.sheet = flat(E.view(jobs, 1020.3, look).items).map((item) => item.id);
E.feed(jobs, {state: {...base, jobs: [job("b", 900), job("d", 950)], until: 1030, now: 1030}, harbour: null}, 1030);
E.feed(jobs, {state: {...base, jobs: [job("c", 1015), job("b", 900), job("d", 950)], until: 1040, now: 1040}, harbour: null}, 1040);
out.dismissed = flat(E.view(jobs, 1040.3, look).items).map((item) => item.id);

const release = (list) => ({releases: {alpha: {merged: [], changelog: [], gates: [], ci: null, tags: list}}});
const shipAt = (one, t) => E.view(one, t, look).ships.get("alpha");
const tags = engine();
E.feed(tags, {state: {...base, until: 1000, now: 1000}, harbour: release([[500, "0.9.0"]])}, 1000);
out.oldTag = shipAt(tags, 1001).departure;
E.feed(tags, {state: {...base, until: 1010, now: 1010}, harbour: release([[500, "0.9.0"], [990, "1.2.3"]])}, 1010);
out.newTag = shipAt(tags, 1012).departure;
out.calmTag = E.view(tags, 1012, {calm: true, detail: 2}).ships.get("alpha").departure;
E.feed(tags, {state: {...base, until: 1020, now: 1020}, harbour: {releases: null}}, 1020);
const gap = shipAt(tags, 1021);
out.unknownShip = {unknown: gap.unknown, version: gap.stage.tag && gap.stage.tag.version};
E.feed(tags, {state: {...base, until: 1030, now: 1030}, harbour: release([[500, "0.9.0"], [990, "1.2.3"]])}, 1030);
out.relistedTag = {unknown: shipAt(tags, 1031).unknown, departure: shipAt(tags, 1031).departure};
E.feed(tags, {state: {...base, until: 1040, now: 1040}, harbour: {releases: null}}, 1040);
E.feed(tags, {state: {...base, until: 1050, now: 1050}, harbour: release([[500, "0.9.0"], [990, "1.2.3"], [1035, "1.3.0"]])}, 1050);
out.afterGap = shipAt(tags, 1051).departure;
const blank = engine();
E.feed(blank, {state: {...base, until: 1000, now: 1000}, harbour: {releases: null}}, 1000);
out.neverKnown = {unknown: shipAt(blank, 1001).unknown, milestone: shipAt(blank, 1001).stage.milestone};

const W = 100000;
const sail = engine();
E.feed(sail, {state: {...base, until: W, now: W}, harbour: release([[50000, "2.0.0"]])}, W);
const sailing = (speed) => {
  E.seek(sail, 50000, W);
  E.play(sail, true, W, speed);
  return [0.5, 0.99, 1.01].map((dt) => {
    const departure = shipAt(sail, W + dt).departure;
    return departure && Math.round(departure.p * 100) / 100;
  });
};
out.sailing = {tour: sailing(1600), replay: sailing(E.SPEED), slow: sailing(1)};

const mailOf = (mail) => {
  const reader = engine();
  E.feed(reader, {state: {...base, radio: [], mail, until: 5000, now: 5000}, harbour: null}, 5000);
  return [1050, 1150].map((t) => {
    E.seek(reader, t, 5000);
    const shown = E.view(reader, 5000, look).mail;
    return shown === null ? null : shown.get("s-bob");
  });
};
out.mail = mailOf([row("post", 1000, {readers: [{session: "s-bob", name: "Bob", read: 1100}]})]);
out.unknownMail = mailOf(null);
out.unknownRow = mailOf([row("post", 1000, {readers: null})]);
const posts = [row("post", 1000, {readers: [{session: "s-bob", name: "Bob", read: 1100}]}), row("post", 1200, {to: ["Cid"], targets: ["s-cid"]}),
  row("post", 1300, {from: "Bob", source: "s-bob", to: ["Ann"], targets: ["s-ann"]}), row("newsletter", 1400, {to: [], targets: []})];
const events = F.radio(posts, classes);
const reader = {key: "s-bob", names: ["Bob"]};
out.flag = Object.fromEntries([999, 1000, 1099, 1100, 1250, 1350].map((t) => [t, F.unread(events, reader, "post", t)]));
out.news = Object.fromEntries([1399, 1400].map((t) => [t, F.unread(events, reader, "newsletter", t)]));

const call = F.radio([row("call", 1000)], classes);
const ringing = (calmly) => C.at({events: call, startOf: (one) => one.ts, hold: 0, anchors: spot, t: 1000.3, calm: calmly}, classes)[0];
out.call = {calm: ringing(true), moving: ringing(false), ear: C.hand(bob.box)};

const green = (ts) => ({state: "green", ts});
const full = {merged: [10, 11, 12], changelog: [13], gates: [[14, true]], ci: green(15), tags: []};
const milestones = {
  empty: S.stage({}, 20),
  keel: S.stage({merged: [10]}, 20),
  ribs: S.stage({merged: [10, 11]}, 20),
  hull: S.stage({merged: [10, 11, 12]}, 20),
  masts: S.stage({...full, gates: [], ci: null}, 20),
  noMasts: S.stage({merged: [10], gates: [[14, true]], ci: green(15)}, 20),
  noHull: S.stage({merged: [10], changelog: [13]}, 20),
  sails: S.stage(full, 20),
  ciLater: S.stage({...full, ci: green(25)}, 20),
  ciUnknown: S.stage({...full, ci: null}, 20),
  ciRed: S.stage({...full, ci: {state: "red", ts: 15}}, 20),
  redGate: S.stage({...full, gates: [[14, true], [15, false]]}, 20),
  beforeTag: S.stage({...full, tags: [[16, "1.2.3"]]}, 15),
  tagged: S.stage({...full, tags: [[16, "1.2.3"]]}, 17),
  rebuilt: S.stage({...full, merged: [...full.merged, 18], tags: [[16, "1.2.3"]]}, 18),
};
out.milestones = Object.fromEntries(Object.entries(milestones).map(([name, found]) => [name, {milestone: found.milestone, sprite: found.sprite, tag: found.tag}]));
out.departure = [15.9, 16, 20, 16 + S.SAIL_S].map((t) => S.departure(milestones.tagged.tag, 16, t, 0));
out.looks = Object.fromEntries([[false, null], [true, null], [true, {p: 0.5}]].map(([unknown, departure]) => [`${unknown}/${Boolean(departure)}`,
  ["ship-ribs", S.SAILING, "ship-keel"].map((sprite) => S.look({sprite}, {stage: {sprite: "ship-ribs"}, departure, unknown}))]));
out.course = [0.1, 0.5, 0.9].map((p) => S.course(p));

const drawn = (hz, seconds, hidden, band) => {
  const pacer = P.create();
  if (band) {
    P.throttle(pacer, band[0], band[1]);
  }
  let count = 0;
  for (let frame = 0; frame < hz * seconds; frame += 1) {
    count += P.due(pacer, 1000 + (frame * 1000) / hz, hidden) ? 1 : 0;
  }
  return count;
};
out.rates = Object.fromEntries([30, 60, 100, 120, 144, 165].map((hz) => [hz, drawn(hz, 2, false, null)]));
out.hidden = drawn(60, 2, true, null);
out.bands = Object.fromEntries(Object.entries({unknown: [null, 80], noBand: [95, null], below: [50, 80], edge: [80, 80], above: [95, 80]}).map(([name, band]) => [name, drawn(60, 2, false, band)]));
const budget = P.create();
const slow = (start) => P.took(budget, start, start + P.BUDGET_MS * 2);
const quick = (start) => P.took(budget, start, start + P.BUDGET_MS / 4);
out.budget = [slow(0), slow(100), slow(200), slow(300), slow(400), slow(500)];
P.reset(budget);
out.mixed = [slow(0), quick(50), slow(100), quick(150)];
P.reset(budget);
slow(0);
const dropped = slow(100);
out.rise = [dropped, P.detail(budget, budget.since + P.RISE_MS - 1), P.detail(budget, budget.since + P.RISE_MS + 1)];
process.stdout.write(JSON.stringify(out));
"""


def probe(source: str) -> dict:
    """Args:
        source: PRELUDE and the node script after it, which writes its out as JSON.

    Returns:
        That out.
    """
    done = subprocess.run(["node", "-e", source, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@functools.cache
def probed() -> dict:
    return probe(PROBE)


class TestHarbourMotion(unittest.TestCase):
    def assert_at(self, item: dict, x: float, y: float) -> None:
        self.assertAlmostEqual(item["x"], x, places=9, msg=item)
        self.assertAlmostEqual(item["y"], y, places=9, msg=item)

    def test_every_radio_carrier_takes_its_icon_tone_and_carrier_from_the_radio_pages_table(self):
        found = probed()
        table = found["table"]
        self.assertEqual(set(found["carried"]), set(found["radio"]))
        for cls in found["radio"]:
            with self.subTest(cls=cls):
                items = found["carried"][cls]
                self.assertTrue(any(item["carrier"] == table[cls]["carrier"] for item in items), items)
                self.assertEqual({(item["icon"], item["tone"]) for item in items}, {(table[cls]["icon"], table[cls]["tone"])})

    def test_the_radio_page_and_the_harbour_read_one_table_and_an_edited_row_changes_both(self):
        found = probed()
        table, page = found["table"], found["radioPage"]
        self.assertEqual(page["labels"], {cls: row["label"] for cls, row in table.items()})
        self.assertEqual(page["pills"], {cls: row["tone"] for cls, row in table.items()})
        self.assertEqual(page["edited"], {"label": "Letter", "pill": "violet"})
        self.assertEqual({(item["icon"], item["tone"]) for item in found["swapped"]["post"]}, {("bi-swapped", "violet")})
        self.assertEqual(found["swapped"]["call"], found["carried"]["call"])
        self.assertNotIn("post", found["silenced"])

    def test_a_post_to_the_operator_flies_to_the_operator_and_only_a_recipient_no_longer_drawn_goes_to_the_noticeboard(self):
        hand = {"x": 70.5, "y": 1}
        self.assertEqual(probed()["toBoss"], [
            {"id": "radio:1000 Ann 0>op", "to": "op", "pin": hand},
            {"id": "radio:1001 Ann 0>op", "to": "op", "pin": hand},
            {"id": "radio:1001 Ann 0>gone", "to": "gone", "pin": {"x": 50, "y": 5}},
        ])

    def test_every_entity_the_layout_gives_a_figure_is_a_person_a_carrier_can_reach_and_no_other(self):
        self.assertEqual(probed()["people"], ["s-ann", "op", "a-1", "p-1"])

    def test_a_replayed_flight_lasts_the_departures_wall_second_draws_the_letter_at_hand_computed_spots_and_lands_at_the_mailbox(self):
        found = probed()
        self.assertEqual(found["liveOld"], 0)
        quarter, half, three, landing, over = found["replay"]
        tour, tour_late = found["tourFlight"]
        letter = "radio:1000 Ann 0>s-bob"
        expected = {"quarter": (quarter, 3.625, -3.265625), "half": (half, 10.5, -4.25), "three": (three, 17.375, -2.234375), "tour": (tour, 3.625, -3.265625)}
        for name, (items, x, y) in expected.items():
            with self.subTest(instant=name):
                item = next(item for item in items if item["id"] == letter)
                self.assert_at(item, x, y)
                self.assert_at(item["pin"], 20.5, 2.5)
        self.assert_at(next(item for item in landing if item["id"] == letter)["pin"], 20.5, 2.5)
        self.assertEqual(over, [])
        self.assertIn(letter, [item["id"] for item in tour_late])

    def test_a_post_to_an_agent_no_longer_drawn_lands_on_the_noticeboard(self):
        landing = probed()["replay"][3]
        gone = [item for item in landing if item["id"] == "radio:1000.5 Ann 0>gone"]
        self.assertEqual(len(gone), 1, landing)
        self.assert_at(gone[0]["pin"], 50, 5)
        self.assertFalse(any(item["id"] == "radio:1000 Ann 0>gone" for item in landing))

    def test_only_events_newer_than_what_the_page_had_move_live(self):
        found = probed()
        self.assertEqual(found["baseline"], [])
        self.assertEqual([item["id"] for item in found["fresh"]], ["radio:1005 Ann 0>s-bob"])
        self.assert_at(found["fresh"][0], 10.5, -4.25)
        self.assertEqual(found["widened"], ["radio:1005 Ann 0>s-bob"])
        self.assertEqual(found["pruned"], 0)
        self.assertEqual(found["relisted"], [])
        self.assertEqual(found["memo"], {"again": False, "kept": True})

    def test_live_only_an_event_that_starts_motion_asks_for_a_frame_and_a_replay_any_change_of_the_history(self):
        self.assertEqual(probed()["quiet"], {"copy": False, "older": False, "replayed": True, "flushed": False, "fresh": True})

    def test_a_state_window_that_moves_back_sets_off_no_event_the_page_already_had(self):
        self.assertEqual(probed()["backwards"], [])

    def test_a_job_that_comes_back_after_a_dismiss_sends_no_sheet(self):
        found = probed()
        self.assertEqual(found["sheet"], ["row:c>stamp", "row:c"])
        self.assertEqual(found["dismissed"], [])

    def test_a_tag_the_last_known_release_state_did_not_list_sails_off_even_when_older_than_the_last_read(self):
        found = probed()
        self.assertIsNone(found["oldTag"])
        self.assertEqual(found["newTag"], {"version": "1.2.3", "p": 0.25})
        self.assertIsNone(found["calmTag"])
        self.assertEqual(found["relistedTag"], {"unknown": False, "departure": None})
        self.assertEqual(found["afterGap"], {"version": "1.3.0", "p": 0.125})

    def test_while_the_release_state_is_unknown_the_last_known_ship_stays_and_is_marked_unknown(self):
        found = probed()
        self.assertEqual(found["unknownShip"], {"unknown": True, "version": "1.2.3"})
        self.assertEqual(found["neverKnown"], {"unknown": True, "milestone": None})
        looks, hidden = found["looks"], {"alpha": 0, "still": True}
        self.assertEqual(looks["false/false"], [None, hidden, hidden])
        faded = looks["true/false"][0]
        self.assertTrue(faded["still"] and 0 < faded["alpha"] < 1, faded)
        self.assertEqual(looks["true/false"][1:], [hidden, hidden])
        self.assertEqual(looks["true/true"][1:], [found["course"][1], hidden])

    def test_a_replayed_departure_lasts_a_wall_second_at_any_speed_and_sail_s_replayed_seconds_at_least(self):
        sailing = probed()["sailing"]
        self.assertEqual((sailing["tour"], sailing["replay"]), ([0.5, 0.99, None], [0.5, 0.99, None]))
        self.assertEqual(sailing["slow"], [0.06, 0.12, 0.13])

    def test_the_mailbox_flag_reads_the_hubs_mail_rows_and_stays_down_while_readers_are_unknown(self):
        found = probed()
        self.assertEqual(found["mail"], [1, 0])
        self.assertEqual(found["unknownMail"], [None, None])
        self.assertEqual(found["unknownRow"], [0, 0])
        self.assertEqual(found["flag"], {"999": 0, "1000": 1, "1099": 1, "1100": 0, "1250": 0, "1350": 0})
        self.assertEqual(found["news"], {"1399": 0, "1400": 1})

    def test_reduced_motion_pins_the_ringing_phone_to_its_recipient(self):
        call = probed()["call"]
        ear = call["ear"]
        self.assert_at(call["calm"], ear["x"], ear["y"])
        self.assertEqual(call["calm"]["pin"], ear)
        self.assertNotAlmostEqual(call["moving"]["x"], ear["x"], places=6)

    def test_each_milestone_needs_the_one_before_it_and_ci_counts_only_as_known_at_the_moment(self):
        milestones = probed()["milestones"]
        expected = {
            "empty": (None, None), "keel": ("keel", "ship-keel"), "ribs": ("hull", "ship-ribs"), "hull": ("hull", "ship-hull"), "masts": ("masts", "ship-masts"),
            "noMasts": ("keel", "ship-keel"), "noHull": ("keel", "ship-keel"), "sails": ("sails", "ship-sails"), "ciLater": ("masts", "ship-masts"),
            "ciUnknown": ("masts", "ship-masts"), "ciRed": ("masts", "ship-masts"), "redGate": ("masts", "ship-masts"), "beforeTag": ("sails", "ship-sails"),
            "tagged": (None, None), "rebuilt": ("keel", "ship-keel"),
        }
        for name, (milestone, sprite) in expected.items():
            with self.subTest(milestone=name):
                self.assertEqual((milestones[name]["milestone"], milestones[name]["sprite"]), (milestone, sprite), milestones[name])
        self.assertEqual(milestones["tagged"]["tag"], {"ts": 16, "version": "1.2.3"})

    def test_a_tag_sails_the_ship_off_for_its_time_and_the_course_drifts_out_and_fades(self):
        found = probed()
        self.assertEqual(found["departure"], [None, {"version": "1.2.3", "p": 0}, {"version": "1.2.3", "p": 0.5}, None])
        early, middle, late = found["course"]
        self.assertEqual(early["dx"], 0)
        self.assertLess(middle["dx"], late["dx"])
        self.assertEqual((early["alpha"], middle["alpha"]), (1, 1))
        self.assertAlmostEqual(late["alpha"], 1 / 3)

    def test_the_pacer_draws_thirty_frames_a_second_at_every_display_rate_and_none_while_hidden(self):
        found = probed()
        self.assertEqual(found["rates"]["30"], 60)
        for hz in ("60", "100", "120", "144", "165"):
            with self.subTest(hz=hz):
                self.assertIn(found["rates"][hz], (59, 60, 61))
        self.assertEqual(found["hidden"], 0)

    def test_the_pacer_throttles_to_ten_frames_a_second_only_above_the_cpu_bands_upper_edge(self):
        bands = probed()["bands"]
        self.assertEqual({name: bands[name] in (59, 60, 61) for name in ("unknown", "noBand", "below", "edge")}, dict.fromkeys(("unknown", "noBand", "below", "edge"), True))
        self.assertIn(bands["above"], (19, 20, 21))

    def test_frames_over_budget_drop_the_detail_one_step_at_a_time_and_it_climbs_back(self):
        found = probed()
        self.assertEqual(found["budget"], [2, 1, 1, 0, 0, 0])
        self.assertEqual(found["mixed"], [2, 2, 2, 2])
        self.assertEqual(found["rise"], [1, 1, 2])


if __name__ == "__main__":
    unittest.main()
