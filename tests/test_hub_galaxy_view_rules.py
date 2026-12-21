from __future__ import annotations

import functools
import math
import shutil
import unittest

from test_hub_galaxy_view import GALAXY, SKILLS, node_probe

ORDER = {"planet": SKILLS, "title": "Galaxy view", "intent": "Draw the galaxy."}
PROBE = r"""
const [readsPath, tiersPath, keysPath, surfacePath, orderPath, shortcutsPath] = process.argv.slice(1);
const R = require(readsPath);
const T = require(tiersPath);
const K = require(keysPath);
const H = require(shortcutsPath);
const S = require(surfacePath);
const D = require(orderPath);
const SKILLS = "github.com/kevinveenbirkenbach/skills";
const out = {};

const run = ({hidden = () => false, level = "z0", body = null, answerMs = 400, until = 60000}) => {
  const schedule = R.create(15000);
  const cycles = [];
  let pending = null;
  for (let now = 0; now < until; now += 250) {
    if (pending !== null && now >= pending) {
      R.end(schedule);
      pending = null;
    }
    if (R.due(schedule, now, hidden(now))) {
      R.begin(schedule, now);
      cycles.push({at: now, urls: R.plan(level, body).map((request) => request.url)});
      pending = now + answerMs;
    }
  }
  return cycles;
};
out.reads = {
  visible: run({}),
  hidden: run({hidden: () => true}),
  away: run({hidden: (now) => now >= 20000 && now < 40000}),
  slow: run({answerMs: 20000}),
  z1: run({level: "z1", body: SKILLS}),
  z2: run({level: "z2", body: SKILLS}),
  z3: run({level: "z3", body: `${SKILLS}@main`}),
  bodiless: run({level: "z2", body: null}),
};

const names = {nvidia: "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Laptop GPU Direct3D11 vs_5_0 ps_5_0)", gtx: "NVIDIA GeForce GTX 1650/PCIe/SSE2",
  iris: "Mesa Intel(R) Iris(R) Xe Graphics (TGL GT2)", uhd: "Mesa Intel(R) UHD Graphics 620 (KBL GT2)", amd: "AMD Radeon RX 7600 (radeonsi, navi33)",
  swiftshader: "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (Subzero)), SwiftShader driver)", llvmpipe: "llvmpipe (LLVM 17.0.6, 256 bits)", none: null};
out.detect = Object.fromEntries(Object.entries(names).map(([key, name]) => [key, T.detect(name)]));
out.ranks = T.ORDER;
out.dials = T.ORDER.map((tier) => ({...T.TIERS[tier], pixelRatio: Number.isFinite(T.TIERS[tier].pixelRatio) ? T.TIERS[tier].pixelRatio : 1e9, shadow: T.SHADOWS.indexOf(T.TIERS[tier].shadows)}));
out.budgets = T.BUDGETS;
out.probe = {slow: T.probe("high", [19, 20, 21, 22, 18]), fast: T.probe("high", [9, 10, 11]), floor: T.probe("low", [80, 90, 99]), empty: T.probe("medium", [])};
const stepping = (tier, frameMs, seconds) => {
  const span = T.watcher();
  const seen = [];
  let now = 0;
  let current = tier;
  while (now < seconds * 1000) {
    const next = T.watch(span, current, now, frameMs(now));
    if (next.tier !== current || next.notice) {
      seen.push({at: now, tier: next.tier, notice: next.notice});
    }
    current = next.tier;
    now += 30;
  }
  return {seen, last: current};
};
out.watch = {slow: stepping("high", () => 30, 30), recover: stepping("high", (now) => (now < 6000 ? 30 : 4), 60), near: stepping("high", () => 18, 30)};
out.heat = {held: T.heated({held: true}), close: T.heated({held: false, temp: 92, cap: 95}), cool: T.heated({held: false, temp: 80, cap: 95}), none: T.heated(null),
  hot: T.effective("high", {held: true}), calm: T.effective("high", null), floor: T.effective("low", {held: true})};
out.draws = {idle: T.draws("low", 20000, 5000, false, false), changed: T.draws("low", 20000, 5000, true, false), moving: T.draws("medium", 20000, 5000, false, true),
  recent: T.draws("medium", 20000, 15000, false, false), high: T.draws("high", 20000, 5000, false, false), ultra: T.draws("ultra", 20000, 5000, false, false)};
out.resolve = [["auto", "high"], ["low", "high"], ["auto", "map"], ["ultra", "medium"], ["bogus", "medium"]].map(([stored, detected]) => T.resolve(stored, detected));
out.prime = {offer: T.primeOffer(names.iris, ["Intel Iris Xe", "NVIDIA GeForce RTX 4070"]), intelOnly: T.primeOffer(names.iris, ["Intel Iris Xe"]),
  nvidiaDraws: T.primeOffer(names.nvidia, ["Intel Iris Xe", "NVIDIA GeForce RTX 4070"]), unread: T.primeOffer(names.iris, null)};
out.release = {standing: T.releaseDue(null, 1e9), early: T.releaseDue(0, 59999), due: T.releaseDue(0, 60000)};

const chord = (event) => event.key;
const entries = K.effective(H.TABLE);
const field = {closest: (selector) => (selector.includes("textarea") ? {} : null)};
const free = {closest: () => null};
const harbour = (table) => H.problems(table).filter((line) => line.startsWith("harbour:") || line.includes("mode"));
const swapped = (id, change) => H.TABLE.map((item) => (item.id === id ? {...item, ...change} : item));
out.keys = {
  clashes: harbour(H.TABLE),
  planted: harbour(swapped("galaxy-home", {keys: ["w"]})),
  outside: harbour(H.TABLE.map(({mode, ...item}) => (item.id === "galaxy-home" || mode === undefined ? item : {...item, mode}))),
  orbit: harbour(swapped("galaxy-home", {mode: "orbit"})),
  sky: H.find("harbour", "h").id,
  defaults: Object.fromEntries(["q", "e", "+", "=", "-", "h", "Home", "v"].map((key) => [key, K.moveOf({key, target: free}, entries, "strategy", chord)])),
  rebound: (() => {
    const own = K.effective(swapped("galaxy-rotate-left", {keys: ["z"]}));
    return {q: K.moveOf({key: "q"}, own, "strategy", chord), z: K.moveOf({key: "z"}, own, "strategy", chord), e: K.moveOf({key: "e"}, own, "strategy", chord), x: K.moveOf({key: "x"}, own, "strategy", chord)};
  })(),
  typing: K.moveOf({key: "w", target: field}, entries, "strategy", chord),
  ctrl: K.moveOf({key: "w", ctrlKey: true}, entries, "strategy", chord),
  alt: K.moveOf({key: "h", altKey: true}, entries, "strategy", chord),
  unknown: K.moveOf({key: "x"}, entries, "strategy", chord),
  ids: entries.map((item) => item.id),
};

const planet = (id, extra) => ({id, kind: "planet", ring: null, sites: 0, ...extra});
const skills = planet(SKILLS, {ring: "green", sites: 2});
const byId = (placed) => Object.fromEntries(placed.map((one) => [one.id, one]));
const thirty = Array.from({length: 30}, (_, index) => ({title: `requirement ${index}`, open: 1 + index, total: 9 + index}));
const tags = Array.from({length: 10}, (_, index) => ({name: `v1.${9 - index}.0`}));
const surface = {readme: {length: 3000}, ci: "green", requirements: thirty, issues: [{id: 1}, {id: 2}], tags, release: "green", checkout: true,
  workshop: [{branch: "feature/a", ci: "green", pr: true}, {branch: "feature/b", ci: "red", pr: false}, {branch: "feature/c", ci: "pending", pr: true}],
  sites: [{id: "site:galaxy", title: "Galaxy view", stage: "scaffold", ticked: 3, total: 8, ci: "green"}, {id: "site:inspect", title: "Inspect", stage: "inspection", ci: "red"},
    {id: "site:odd", title: "Odd", stage: "bogus"}, {id: "site:done", title: "Done", stage: "finished"}, {id: "site:shipped", title: "Shipped", stage: "launched"}]};
const library = Array.from({length: 376}, (_, index) => ({id: `site:${index}`, title: `requirement ${index}`, stage: index < 40 ? ["staked", "blueprint", "scaffold", "inspection"][index % 4] : "finished"}));
const crowd = S.sites({sites: library}, skills);
const apart = (one, two) => Math.hypot(one.pos[0] - two.pos[0], one.pos[1] - two.pos[1]);
out.surface = {
  unread: byId(S.buildings(null, skills)),
  read: byId(S.buildings(surface, skills)),
  bare: byId(S.buildings({readme: null, ci: null, requirements: null, issues: null, tags: [], workshop: []}, planet("x/y/z"))),
  red: byId(S.buildings({...surface, ci: "red", release: "red", workshop: [{branch: "fix/x", ci: "red", pr: true}]}, skills)),
  shut: byId(S.buildings({...surface, checkout: false}, skills)),
  other: byId(S.buildings(surface, planet("github.com/kevinveenbirkenbach/cosmos"))),
  sites: S.sites(surface, skills),
  fallback: S.sites(null, skills),
  feedCrowd: S.sites(null, planet(SKILLS, {sites: 376})).length,
  crowd,
  crowdLibrary: byId(S.buildings({sites: library}, skills))["requirement-library"],
  siteGap: Math.min(...crowd.flatMap((one, index) => crowd.slice(index + 1).map((two) => apart(one, two)))),
  buildingGap: Math.min(...crowd.flatMap((one) => S.buildings(surface, skills).map((building) => apart(one, building)))),
  lookouts: S.lookouts(),
  town: S.town(surface, skills),
  shutTown: S.town({...surface, checkout: false}, skills),
  moon: S.moonTown({id: `${SKILLS}@feature/x`}, 4, 2),
  far: S.moonTown({id: `${SKILLS}@feature/y`}, 80, 0),
  unknownMoon: S.moonTown({id: `${SKILLS}@feature/z`}, null, null),
  storeys: [null, 0, 400, 501, 2001, 6001, 15001].map(S.storeys),
  plate: S.PLATE,
};
out.surface.onPlate = [...S.buildings(surface, skills), ...out.surface.crowd, ...out.surface.sites].every((one) => S.onPlate(one.pos[0], one.pos[1]));

const order = D.request(SKILLS, "  Galaxy view  ", "  Draw the galaxy.  ");
const proof = {payload: "payload", assertion: "assertion"};
const submitted = async (signed, answer) => {
  const calls = [];
  const hub = {
    signedProof: async (...args) => {
      calls.push(["sign", ...args]);
      return signed;
    },
    items: {order: (...args) => ({kind: "galaxy-order", args})},
    sendJson: async (path, payload) => {
      calls.push(["send", path, payload]);
      return answer;
    },
  };
  return {answer: await D.submit(order, hub), calls};
};
out.order = {
  empty: D.blocked("", "intent"), blank: D.blocked("   ", "intent"), mute: D.blocked("Galaxy view", "  "), fine: D.blocked("Galaxy view", "Draw it."),
  long: D.blocked("x".repeat(D.MAX.title + 1), "intent"), wordy: D.blocked("Galaxy", "x".repeat(D.MAX.intent + 1)), wide: D.blocked("🚀".repeat(D.MAX.title), "intent"),
  request: order,
  done: await submitted({proof}, {ok: true, status: 200, text: "", data: {task: "T-7"}}),
  unsigned: await submitted(null, null),
  conflict: await submitted({proof}, {ok: false, status: 409, text: "", data: {error: "An order of that title is open."}}),
  bare: await submitted({proof}, {ok: false, status: 502, text: "Bad Gateway", data: null}),
};
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    return node_probe(PROBE, *(str(GALAXY / name) for name in ("reads.js", "tiers.js", "keys.js", "world/surface.js", "world/order.js")), str(GALAXY.parent.parent / "shortcuts.js"))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestReadScheduler(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reads = probed()["reads"]

    def test_a_visible_page_reads_once_per_fifteen_seconds(self):
        self.assertEqual([cycle["at"] for cycle in self.reads["visible"]], [0, 15000, 30000, 45000])

    def test_negative_control_a_hidden_page_reads_nothing(self):
        self.assertEqual(self.reads["hidden"], [])

    def test_hiding_the_page_pauses_the_cycle_and_showing_it_resumes_at_once(self):
        self.assertEqual([cycle["at"] for cycle in self.reads["away"]], [0, 15000, 40000, 55000])

    def test_a_slow_answer_never_overlaps_the_next_cycle(self):
        self.assertEqual([cycle["at"] for cycle in self.reads["slow"]], [0, 20000, 40000])

    def test_the_galaxy_and_sun_levels_send_one_request_per_cycle(self):
        for level in ("visible", "z1"):
            with self.subTest(level=level):
                self.assertEqual({tuple(cycle["urls"]) for cycle in self.reads[level]}, {("/api/galaxy",)})

    def test_standing_on_a_planet_or_moon_sends_the_feed_and_its_surface(self):
        self.assertEqual(self.reads["z2"][0]["urls"], ["/api/galaxy", "/api/galaxy/surface?planet=github.com%2Fkevinveenbirkenbach%2Fskills"])
        self.assertEqual(self.reads["z3"][0]["urls"], ["/api/galaxy", "/api/galaxy/surface?planet=github.com%2Fkevinveenbirkenbach%2Fskills%40main"])
        self.assertEqual(self.reads["bodiless"][0]["urls"], ["/api/galaxy"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestQualityTiers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_detection_maps_the_four_renderer_classes_and_never_starts_on_ultra(self):
        detect = self.data["detect"]
        self.assertEqual((detect["nvidia"], detect["gtx"], detect["iris"], detect["uhd"], detect["amd"], detect["none"]), ("high", "high", "low", "low", "medium", "medium"))
        self.assertEqual((detect["swiftshader"], detect["llvmpipe"]), ("map", "map"))
        self.assertNotIn("ultra", detect.values())

    def test_every_dial_grows_from_low_to_ultra(self):
        dials = self.data["dials"]
        self.assertEqual(self.data["ranks"], ["low", "medium", "high", "ultra"])
        for key in ("pixelRatio", "figures", "near", "triangles", "texture", "shadow"):
            with self.subTest(dial=key):
                values = [tier[key] for tier in dials]
                self.assertEqual(values, sorted(values))
        budgets = [tier["budget"] for tier in dials]
        self.assertEqual(budgets, sorted(budgets, reverse=True))
        self.assertEqual([tier["edges"] for tier in dials], [False, False, True, True])

    def test_every_model_class_has_a_triangle_budget_below_the_lowest_scene_budget(self):
        budgets = self.data["budgets"]
        self.assertEqual(set(budgets), {"building", "interior", "station", "figure", "ship", "machine", "kit"})
        self.assertLess(max(budgets.values()), self.data["dials"][0]["triangles"])

    def test_the_probe_starts_one_tier_lower_when_its_median_misses_the_budget(self):
        probe = self.data["probe"]
        self.assertEqual((probe["slow"], probe["fast"], probe["floor"], probe["empty"]), ("medium", "high", "low", "medium"))

    def test_five_slow_seconds_step_down_once_each_with_a_notice_and_never_back_up(self):
        slow = self.data["watch"]["slow"]
        self.assertEqual([(step["tier"], step["notice"]) for step in slow["seen"]], [("medium", True), ("low", True)])
        self.assertEqual(slow["last"], "low")
        recover = self.data["watch"]["recover"]
        self.assertEqual(recover["last"], "medium")
        self.assertEqual(len(recover["seen"]), 1)

    def test_negative_control_frames_above_budget_but_within_the_margin_keep_the_tier(self):
        near = self.data["watch"]["near"]
        self.assertEqual((near["seen"], near["last"]), ([], "high"))

    def test_heat_drops_one_tier_and_caps_the_frame_rate(self):
        heat = self.data["heat"]
        self.assertEqual((heat["held"], heat["close"], heat["cool"], heat["none"]), (True, True, False, False))
        self.assertEqual((heat["hot"]["tier"], heat["hot"]["heat"]), ("medium", True))
        self.assertTrue(math.isclose(heat["hot"]["interval"], 1000 / 30))
        self.assertEqual(heat["calm"], {"tier": "high", "interval": 0, "heat": False})
        self.assertEqual(heat["floor"]["tier"], "low")

    def test_low_and_medium_stop_drawing_after_ten_idle_seconds_high_and_ultra_never(self):
        draws = self.data["draws"]
        self.assertFalse(draws["idle"])
        self.assertTrue(all(draws[key] for key in ("changed", "moving", "recent", "high", "ultra")))

    def test_a_manual_choice_wins_and_auto_takes_the_detected_tier(self):
        self.assertEqual(self.data["resolve"], ["high", "low", "low", "ultra", "medium"])

    def test_the_prime_row_is_offered_only_for_intel_drawing_beside_an_nvidia_chip(self):
        prime = self.data["prime"]
        self.assertEqual((prime["offer"], prime["intelOnly"], prime["nvidiaDraws"], prime["unread"]), (True, False, False, False))

    def test_a_left_surface_is_released_after_a_minute(self):
        release = self.data["release"]
        self.assertEqual((release["standing"], release["early"], release["due"]), (False, False, True))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestGalaxyKeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys = probed()["keys"]

    def test_no_two_entries_of_the_harbour_scope_answer_one_chord_in_one_mode(self):
        self.assertEqual(self.keys["clashes"], [])

    def test_negative_control_two_entries_sharing_a_chord_in_one_mode_clash(self):
        self.assertEqual(self.keys["planted"], ["harbour: w taken by galaxy-forward, galaxy-home"])

    def test_negative_control_an_override_of_a_general_key_outside_a_mode_clashes(self):
        self.assertEqual(self.keys["outside"], ["harbour: h taken by sky, galaxy-home"])
        self.assertEqual(self.keys["orbit"], ["galaxy-home: unknown mode orbit", "harbour: h taken by sky, galaxy-home"])

    def test_outside_the_galaxy_stage_h_still_looks_at_the_sky(self):
        self.assertEqual(self.keys["sky"], "sky")

    def test_rotate_zoom_home_and_toggle_keys_act(self):
        self.assertEqual(self.keys["defaults"], {"q": "rotate-left", "e": "rotate-right", "+": "in", "=": "in", "-": "out", "h": "home", "Home": "home", "v": "toggle"})

    def test_a_rebinding_moves_the_action_off_its_default_key(self):
        self.assertEqual(self.keys["rebound"], {"q": None, "z": "rotate-left", "e": "rotate-right", "x": None})

    def test_keys_typed_into_a_field_or_with_a_modifier_move_nothing(self):
        self.assertEqual((self.keys["typing"], self.keys["ctrl"], self.keys["alt"], self.keys["unknown"]), (None, None, None, None))

    def test_every_action_has_a_galaxy_id(self):
        self.assertTrue(all(key.startswith("galaxy-") for key in self.keys["ids"]))
        self.assertEqual(len(set(self.keys["ids"])), len(self.keys["ids"]))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSurfaceTown(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.surface = probed()["surface"]

    def test_every_planet_places_its_six_buildings_at_the_same_offsets(self):
        read, other = self.surface["read"], self.surface["other"]
        self.assertEqual(set(read), {"release-harbour", "readme-tower", "ci-lighthouse", "requirement-library", "issue-market", "workshop"})
        self.assertEqual({key: one["pos"] for key, one in read.items()}, {key: one["pos"] for key, one in other.items()})

    def test_an_unread_surface_draws_its_buildings_as_not_read_yet(self):
        unread = self.surface["unread"]
        self.assertEqual({one["state"] for key, one in unread.items() if key not in ("ci-lighthouse",)}, {"unknown"})
        self.assertTrue(unread["readme-tower"]["name"].endswith("not read yet"))
        self.assertEqual(unread["ci-lighthouse"]["state"], "finished")

    def test_a_missing_thing_is_a_construction_site_and_a_present_one_finished(self):
        bare, read = self.surface["bare"], self.surface["read"]
        for key in ("readme-tower", "requirement-library", "issue-market", "release-harbour", "ci-lighthouse"):
            with self.subTest(building=key):
                self.assertEqual((bare[key]["state"], bare[key]["model"]), ("site", f"town-{key}-site"))
                self.assertEqual((read[key]["state"], read[key]["model"]), ("finished", f"town-{key}"))
        self.assertEqual(read["readme-tower"]["storeys"], 3)

    def test_red_ci_damages_the_lighthouse_with_a_red_beam_and_green_lights_it_green(self):
        red, read = self.surface["red"], self.surface["read"]
        self.assertEqual((red["ci-lighthouse"]["state"], red["ci-lighthouse"]["model"], red["ci-lighthouse"]["beam"]), ("damaged", "town-ci-lighthouse-damaged", "red"))
        self.assertEqual((read["ci-lighthouse"]["beam"], red["release-harbour"]["state"], red["workshop"]["state"]), ("green", "damaged", "damaged"))

    def test_thirty_open_requirements_light_twenty_four_windows_and_carry_the_number(self):
        library = self.surface["read"]["requirement-library"]
        self.assertEqual((library["windows"], library["number"]), (24, 30))
        self.assertIn("30 open", library["name"])

    def test_ten_tags_fly_the_newest_and_moor_eight_hulls(self):
        harbour = self.surface["read"]["release-harbour"]
        self.assertEqual((harbour["flag"], harbour["hulls"]), ("v1.9.0", 8))

    def test_workshop_bridges_carry_their_ci_colours_and_only_a_red_pull_request_damages(self):
        workshop = self.surface["read"]["workshop"]
        self.assertEqual([bridge["signal"] for bridge in workshop["bridges"]], ["green", "red", "amber"])
        self.assertEqual(workshop["state"], "finished")

    def test_a_planet_without_checkout_shutters_tower_and_library(self):
        shut = self.surface["shut"]
        for key in ("readme-tower", "requirement-library"):
            with self.subTest(building=key):
                self.assertEqual((shut[key]["state"], shut[key]["model"]), ("shuttered", f"town-{key}-site"))
                self.assertIn("no checkout", shut[key]["name"])
        self.assertEqual((self.surface["town"]["checkout"], self.surface["shutTown"]["checkout"]), (True, False))

    def test_sites_come_from_the_answer_with_their_stage_model_and_progress(self):
        sites = self.surface["sites"]
        self.assertEqual([site["model"] for site in sites], ["kit-scaffold", "kit-scaffold", "kit-pegs-sign"])
        self.assertEqual(sites[0]["name"], "Building site Galaxy view · scaffold · 3 of 8")
        self.assertEqual((sites[0]["beam"], sites[1]["beam"], sites[2]["stage"]), (None, "red", "staked"))

    def test_finished_and_launched_documents_get_no_site(self):
        self.assertEqual([site["id"] for site in self.surface["sites"]], ["site:galaxy", "site:inspect", "site:odd"])

    def test_an_unread_surface_stakes_one_plot_per_site_the_feed_counts(self):
        fallback = self.surface["fallback"]
        self.assertEqual([(site["model"], site["stage"]) for site in fallback], [("kit-pegs-sign", "staked")] * 2)

    def test_at_most_twenty_four_sites_stand_a_plot_apart_on_the_plate_beside_the_buildings(self):
        self.assertEqual((len(self.surface["crowd"]), self.surface["feedCrowd"]), (24, 24))
        self.assertTrue(self.surface["onPlate"])
        self.assertGreaterEqual(self.surface["siteGap"], 5)
        self.assertGreaterEqual(self.surface["buildingGap"], 10)

    def test_the_library_label_carries_the_true_count_of_open_sites(self):
        library = self.surface["crowdLibrary"]
        self.assertEqual(library["sites"], 40)
        self.assertIn("40 building sites", library["name"])

    def test_the_town_lands_on_the_quay_facing_the_middle_of_its_buildings(self):
        town = self.surface["town"]
        self.assertEqual(town["landing"], [0, 40])
        self.assertLess(town["town"][1], town["landing"][1])
        self.assertEqual([one["id"] for one in self.surface["lookouts"]], ["quay", "lighthouse-gallery", "tower-top"])

    def test_a_moon_town_builds_one_house_per_commit_ahead_up_to_fifty(self):
        self.assertEqual({key: self.surface["moon"][key] for key in ("houses", "number", "plots")}, {"houses": 4, "number": None, "plots": 2})
        self.assertEqual({key: self.surface["far"][key] for key in ("houses", "number", "plots")}, {"houses": 50, "number": 80, "plots": 0})
        self.assertEqual(self.surface["unknownMoon"]["houses"], 0)

    def test_the_readme_tower_grows_a_storey_per_length_step(self):
        self.assertEqual(self.surface["storeys"], [0, 0, 1, 2, 3, 4, 5])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestBuildOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.order = probed()["order"]

    def test_an_empty_title_or_intent_keeps_accept_off(self):
        self.assertEqual((self.order["empty"], self.order["blank"]), ("A build order needs a title.", "A build order needs a title."))
        self.assertEqual(self.order["mute"], "A build order needs its intent.")
        self.assertEqual(self.order["fine"], "")

    def test_negative_control_an_overlong_title_or_intent_is_refused(self):
        self.assertIn("120", self.order["long"])
        self.assertIn("2000", self.order["wordy"])

    def test_a_title_counts_characters_as_the_hub_does(self):
        self.assertEqual(self.order["wide"], "")

    def test_the_request_carries_the_planet_and_the_trimmed_fields(self):
        self.assertEqual(self.order["request"], ORDER)

    def test_the_passkey_signs_the_order_item_the_page_computed(self):
        item = {"kind": "galaxy-order", "args": [SKILLS, "Galaxy view", "Draw the galaxy."]}
        self.assertEqual(self.order["done"]["calls"][0], ["sign", "/api/galaxy/order/sign", ORDER, "Build order", None, [item]])

    def test_a_signed_order_goes_out_with_its_proof_and_names_its_task(self):
        done = self.order["done"]
        self.assertEqual(done["calls"][1], ["send", "/api/galaxy/order", {"proof": {"payload": "payload", "assertion": "assertion"}, **ORDER}])
        self.assertEqual(done["answer"], {"ok": True, "task": "T-7", "error": None})

    def test_negative_control_an_order_without_a_signature_sends_nothing(self):
        unsigned = self.order["unsigned"]
        self.assertEqual([call[0] for call in unsigned["calls"]], ["sign"])
        self.assertEqual(unsigned["answer"], {"ok": False, "task": None, "error": None})

    def test_a_refusal_shows_the_hubs_error_text(self):
        self.assertEqual(self.order["conflict"]["answer"]["error"], "An order of that title is open.")
        self.assertEqual(self.order["bare"]["answer"]["error"], "502 Bad Gateway")


if __name__ == "__main__":
    unittest.main()
