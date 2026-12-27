from __future__ import annotations

import functools
import json
import subprocess
import unittest

from harbour_support import LAYOUT
from hub_support import HUB

TEMPLATES = HUB / "templates"
HARBOUR = TEMPLATES / "harbour"
SOURCES = [TEMPLATES / "queuetab.js", HARBOUR / "scene" / "model.js", HARBOUR / "scene" / "layout.js", HARBOUR / "scene" / "sprites.json", HARBOUR / "tour" / "legend.js"]
PROBE = LAYOUT + r"""
const fs = require("fs");
const [tabPath, modelPath, layoutPath, spritesPath, legendPath] = process.argv.slice(1);
global.QueueTab = require(tabPath);
const M = require(modelPath);
global.HarbourModel = M;
const L = harbourLayout(layoutPath);
const G = require(legendPath);
const table = JSON.parse(fs.readFileSync(spritesPath, "utf8"));
const nodes = [{id: "op", kind: "operator", label: "Operator"}, {id: "s-ann", kind: "session", label: "Ann"}, {id: "s-bob", kind: "session", label: "Bob"},
  {id: "s-cid", kind: "session", label: "Cid"}];
const base = {
  graph: {everyone: nodes},
  presence: {"s-ann": "working", "s-bob": "working", "s-cid": "alive"},
  tasks: [
    {task: "t2", worker: "Ann", repo: "alpha", kind: "task", title: "Second", met: 1, total: 3},
    {task: "t1", worker: "Ann", repo: "alpha", kind: "task", title: "Ship \u001b[31mthe\u001b[0m pier\u0007", met: 2, total: 3},
    {task: "op-1", worker: "Bob", repo: "alpha", kind: "command", title: "Operator row"},
    {task: "hf-1", worker: "Bob", repo: "alpha", kind: "hotfix", title: "Fix CI"},
    {task: "hf-2", kind: "hotfix", title: "Far away"},
    {task: "hf-0", repo: "alpha", kind: "hotfix", title: "Done", ended: true},
    {task: "t9", worker: "Cid", repo: "beta", kind: "task", title: "Idle order", ended: true},
  ],
  jobs: [
    {id: "j1", session: "s-ann", status: "done", created_ts: 100, output: "old\n", task: "op-0"},
    {id: "j2", session: "s-ann", status: "running", created_ts: 200, output: "step 1\n\u001b[32mstep 2\u001b[0m\r\n\n", task: "op-1"},
    {id: "j3", session: "s-bob", status: "failed", created_ts: 50, output: "boom", task: "op-2"},
    {id: "j4", session: "s-cid", status: "running", created_ts: 10, output: "idle row", task: "op-3"},
  ],
  radio: [{ts: 1000, class: "mayday", source: "s-bob"}, {ts: 500, class: "mayday", source: "s-ann"}, {ts: 1000, class: "post", source: "s-ann"}],
  alarm_since: 900,
  leaks: {rows: [], open: 2},
  reviews: [{id: "r1"}, {id: "r2"}, {id: "r3"}],
  queue_jobs: [],
  badges: {tasks: 1},
};
const harbour = {repos: ["alpha", "beta", "gamma"], memory: "warn", cpu: {cpu: 91.4, upper: 80},
  releases: {alpha: {ci: {state: "red", ts: 1}}, beta: {ci: {state: "green", ts: 1}}, gamma: {ci: {state: "purple", ts: 1}}}};
const yard = (state, port) => L.place(M.build({state, harbour: port}), table);
const look = (scene) => ({
  entities: Object.fromEntries(scene.entities.map(({id, kind, label, box, problem, task, tag}) => [id, {kind, label, box, problem, task: task === undefined ? null : task,
    tag: tag === undefined ? null : tag}])),
  sprites: scene.sprites.map(({id, sprite, paint, state, entity, x, y, w, h}) => ({id, sprite: sprite || null, paint: paint || null, state, entity, box: {x, y, w, h}})),
  piers: scene.piers.map(({repo, x, shed}) => ({repo, x, shed})),
});
const pose = (scene, id) => scene.sprites.find((one) => one.state === id && one.entity === id && one.sprite && one.sprite.startsWith("robot-")).sprite;
const out = {names: {pennant: L.PENNANT, query: L.QUERY, tones: L.CI_TONES, guard: L.GUARD}};
const full = yard(base, harbour);
out.full = look(full);
out.unknown = look(yard({graph: {everyone: nodes}, presence: base.presence, tasks: [], queue_jobs: []}, {repos: ["alpha"], memory: null}));
out.stages = ["ok", "warn", "stop", "critical", null, "bogus"].map((memory) => yard(base, {...harbour, memory}).sprites.filter((one) => one.sprite === "crate-stack").length);
out.fires = [{cpu: 91.4, upper: 80}, {cpu: 40, upper: 80}, {cpu: 40, upper: null}, {cpu: "hot", upper: 80}, null].map((cpu) => {
  const scene = yard(base, {...harbour, cpu});
  const forge = scene.entities.find((one) => one.id === "station:forge");
  return {fires: scene.sprites.filter((one) => one.state === forge.id && one.sprite && one.sprite.startsWith("fire-")).map((one) => one.sprite),
    query: scene.sprites.some((one) => one.paint === L.QUERY && one.state === forge.id), problem: forge.problem, label: forge.label};
});
const modelAt = (cpu) => JSON.stringify(M.build({state: base, harbour: {...harbour, cpu: {cpu, upper: 80}}}));
out.readings = {sameHeat: modelAt(40) === modelAt(55), otherHeat: modelAt(40) === modelAt(95)};
out.poses = {
  bob: pose(full, "agent:s-bob"), ann: pose(full, "agent:s-ann"),
  bobWithoutWindow: pose(yard({...base, alarm_since: undefined}, harbour), "agent:s-bob"),
};
const tickers = (state) => Object.fromEntries(yard(state, harbour).entities.filter((one) => one.id.startsWith("ticker:")).map((one) => [one.id, one.label]));
out.tickers = {
  doneLast: tickers({...base, jobs: [...base.jobs, {id: "j5", session: "s-ann", status: "done", created_ts: 300, output: "finished", task: "op-4"}]}),
  long: tickers({...base, jobs: [{id: "j6", session: "s-ann", status: "running", created_ts: 1, output: "y".repeat(5000), task: "op-5"}]}),
};
const many = Array.from({length: 40}, (unused, at) => ({task: `hf-${at}`, kind: "hotfix"}));
out.capped = {made: many.length, cutters: yard({...base, tasks: many}, harbour).entities.filter((one) => one.id.startsWith("cutter:")).length};
const attempt = (call) => {
  try {
    call();
    return "ok";
  } catch (error) {
    return String(error.message);
  }
};
const offered = (sprite, state) => attempt(() => L.place(M.build({state: base, harbour}), table, {}, [{id: "offer", sprites: () => [{id: `offer/${sprite}`, sprite, state, entity: null,
  x: 0, y: 0, w: 1, h: 1, depth: 4, face: null}]}]));
out.binding = {pilot: offered("pilot-boat", "pilot:alpha"), nowhere: offered("pilot-boat", "pilot:nowhere"), wrongKind: offered("notebook", "pilot:alpha"),
  bench: offered("telephone", "bench:s-ann"), stranger: offered("telephone", "bench:s-nobody")};
const bay = {...harbour, releases: {alpha: {...harbour.releases.alpha, deploys: [[50, true], [300, false]], dependabot: 2}, beta: {...harbour.releases.beta, deploys: [[200, true]], dependabot: 0},
  gamma: {ci: null, deploys: [[100, true]], dependabot: 1}, delta: {deploys: [[400, true]], dependabot: null}}};
const bayScene = yard(base, bay);
out.bay = {
  islands: bayScene.entities.filter((one) => one.kind === "island").map(({id, label, problem}) => ({id, label, problem})),
  art: bayScene.sprites.filter((one) => one.state.startsWith("island:")).map((one) => one.sprite),
  barges: bayScene.entities.filter((one) => one.id.startsWith("barge:")).map(({id, kind, label}) => ({id, kind, label})),
  lever: bayScene.sprites.filter((one) => one.sprite === "lever").map((one) => one.state),
  none: yard(base, harbour).entities.filter((one) => one.kind === "island" || one.id.startsWith("barge:")).length,
};
const queued = {id: "w9", kind: "gate", agent: "Ann", session: "s-ann", task: "t1", status: "waiting", position: 1, reason: "", eta_s: null, override: false, class: "feature"};
const call = (ts, readers) => ({ts, class: "call", from: "Ann", source: "s-ann", to: ["Cid"], targets: ["s-cid"], readers});
const busy = (radio) => yard({...base, now: 2000, radio: [...base.radio, ...radio], queue_jobs: [queued]}, harbour);
out.activity = {
  read: pose(full, "agent:s-ann"), carry: pose(busy([]), "agent:s-ann"), phone: pose(busy([call(1900, [])]), "agent:s-cid"),
  answered: pose(busy([call(1900, [{session: "s-cid", name: "Cid", read: 1950}])]), "agent:s-cid"), old: pose(busy([call(1500, [])]), "agent:s-cid"),
  unknownReaders: pose(busy([call(1900, null)]), "agent:s-cid"), mayday: pose(busy([call(1900, [])].map((one) => ({...one, targets: ["s-bob"]}))), "agent:s-bob"),
};
out.legend = G.rows({kinds: [...Object.keys(L.TAGS), "ghost"], shifts: {}, ship: [], classes: {}, carriers: [], marks: Object.keys(G.MARKS)})
  .map(({section, key, text}) => ({section, key, text}));
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def inside(inner: dict, outer: dict) -> bool:
    return outer["x"] <= inner["x"] and inner["x"] + inner["w"] <= outer["x"] + outer["w"] and outer["y"] <= inner["y"] and inner["y"] + inner["h"] <= outer["y"] + outer["h"]


class TestHarbourRest(unittest.TestCase):
    def setUp(self):
        self.data = probed()
        self.names = self.data["names"]

    def entity(self, key: str, id_: str) -> dict:
        return self.data[key]["entities"][id_]

    def sprites(self, key: str, **match: str) -> list[dict]:
        return [one for one in self.data[key]["sprites"] if all(one[name] == value for name, value in match.items())]

    def test_the_forge_burns_a_large_fire_above_the_cpu_band_a_small_one_within_and_a_question_mark_while_unknown(self):
        above, within, unbanded, bogus, missing = self.data["fires"]
        self.assertEqual((above["fires"], above["problem"], above["query"]), (["fire-large"], True, False))
        self.assertTrue(above["label"].endswith("above its band of 80 %"))
        self.assertEqual((within["fires"], within["problem"]), (["fire-small"], False))
        self.assertTrue(within["label"].endswith("within its band of 80 %"))
        self.assertEqual(unbanded["fires"], ["fire-small"])
        self.assertTrue(unbanded["label"].endswith("band unknown"))
        for unknown in (bogus, missing):
            with self.subTest(label=unknown["label"]):
                self.assertEqual((unknown["fires"], unknown["query"], unknown["problem"]), ([], True, False))
                self.assertTrue(unknown["label"].endswith("· unknown"))

    def test_a_cpu_reading_moving_inside_one_heat_leaves_the_model_alone_and_a_new_heat_changes_it(self):
        self.assertEqual((self.data["readings"]["sameHeat"], self.data["readings"]["otherHeat"]), (True, False))

    def test_the_warehouse_stacks_one_more_crate_for_each_memory_stage_and_none_for_an_unknown_one(self):
        self.assertEqual(self.data["stages"], [1, 2, 3, 4, 0, 0])
        self.assertTrue(self.entity("full", "station:warehouse")["label"].endswith("memory stage warn"))
        self.assertTrue(self.sprites("unknown", paint=self.names["query"], state="station:warehouse"))
        self.assertFalse(self.sprites("full", paint=self.names["query"], state="station:warehouse"))

    def test_every_pier_has_a_pilot_boat_flying_its_ci_flag_and_an_unknown_ci_shows_a_question_mark(self):
        tones, pennant = self.names["tones"], self.names["pennant"]
        alpha, beta, gamma = (self.entity("full", f"pilot:{repo}") for repo in ("alpha", "beta", "gamma"))
        self.assertEqual((alpha["kind"], alpha["label"], alpha["problem"]), ("boat", "alpha: CI red", True))
        self.assertTrue(self.sprites("full", paint=f"{pennant}-{tones['red']}", state="pilot:alpha"))
        self.assertTrue(self.sprites("full", paint=f"{pennant}-{tones['green']}", state="pilot:beta"))
        self.assertFalse(beta["problem"])
        self.assertEqual(gamma["label"], "gamma: CI unknown")
        self.assertTrue(self.sprites("full", paint=self.names["query"], state="pilot:gamma"))
        self.assertFalse([one for one in self.sprites("full", state="pilot:gamma") if (one["paint"] or "").startswith(pennant)])
        self.assertTrue(self.sprites("unknown", paint=self.names["query"], state="pilot:alpha"))

    def test_an_open_hotfix_is_a_pilot_cutter_at_its_pier_or_in_the_bay_and_an_ended_one_is_gone(self):
        piers = {pier["repo"]: pier["x"] for pier in self.data["full"]["piers"]}
        docked, far = self.entity("full", "cutter:hf-1"), self.entity("full", "cutter:hf-2")
        self.assertEqual((docked["kind"], docked["task"], docked["problem"]), ("boat", "hf-1", True))
        self.assertTrue(piers["alpha"] <= docked["box"]["x"] and docked["box"]["x"] + docked["box"]["w"] <= piers["beta"])
        self.assertLess(far["box"]["x"] + far["box"]["w"], min(piers.values()))
        self.assertNotIn("cutter:hf-0", self.data["full"]["entities"])
        pilot = self.entity("full", "pilot:alpha")["box"]
        self.assertAlmostEqual(docked["box"]["y"] + docked["box"]["h"], pilot["y"] + pilot["h"])

    def test_cutters_stop_at_a_cap_well_below_a_flood_of_hotfixes(self):
        capped = self.data["capped"]
        self.assertGreater(capped["cutters"], 0)
        self.assertLess(capped["cutters"], capped["made"] // 2)

    def test_the_coast_guard_sails_while_credential_leaks_stay_open(self):
        guard = self.entity("full", self.names["guard"])
        self.assertEqual((guard["kind"], guard["problem"]), ("boat", True))
        self.assertIn("2 credential leaks open", guard["label"])
        self.assertNotIn(self.names["guard"], self.data["unknown"]["entities"])

    def test_a_worker_whose_mayday_is_under_way_sounds_the_alarm_and_an_older_one_does_not(self):
        poses = self.data["poses"]
        self.assertEqual(poses["bob"], "robot-alarm")
        self.assertNotEqual(poses["ann"], "robot-alarm")
        self.assertNotEqual(poses["bobWithoutWindow"], "robot-alarm")
        self.assertTrue(self.entity("full", "agent:s-bob")["problem"])
        self.assertTrue(self.entity("full", "repo:alpha")["problem"])

    def test_the_notebook_shows_the_first_open_order_with_its_key_results_and_skips_operator_rows(self):
        shed = next(pier["shed"] for pier in self.data["full"]["piers"] if pier["repo"] == "alpha")
        ann, bob = self.entity("full", "notebook:s-ann"), self.entity("full", "notebook:s-bob")
        self.assertEqual((ann["kind"], ann["task"], ann["label"]), ("bench", "t1", "t1: Ship the pier · 2 of 3 key results met"))
        self.assertEqual((bob["task"], bob["label"]), ("hf-1", "hf-1: Fix CI · key results unknown"))
        self.assertTrue(inside(ann["box"], shed))
        self.assertNotIn("notebook:s-cid", self.data["full"]["entities"])

    def test_the_ticker_shows_the_last_line_of_a_running_row_red_once_it_failed_and_nothing_once_the_newest_is_done(self):
        ann, bob = self.entity("full", "ticker:s-ann"), self.entity("full", "ticker:s-bob")
        self.assertEqual((ann["label"], ann["problem"], ann["task"]), ("Row running: step 2", False, "op-1"))
        self.assertEqual((bob["label"], bob["problem"]), ("Row failed: boom", True))
        self.assertNotIn("ticker:s-cid", self.data["full"]["entities"])
        self.assertNotIn("ticker:s-ann", self.data["tickers"]["doneLast"])
        long = self.data["tickers"]["long"]["ticker:s-ann"]
        self.assertTrue(long.startswith("Row running: yyy"))
        self.assertLess(len(long), 1000)

    def test_every_bench_holds_a_radio_and_a_telephone_and_the_desk_the_seal_while_commits_wait(self):
        for key in ("s-ann", "s-bob"):
            with self.subTest(key=key):
                gear = {one["sprite"] for one in self.sprites("full", state=f"bench:{key}")}
                self.assertEqual(gear, {"radio-set", "telephone"})
        self.assertFalse(self.sprites("full", state="bench:s-cid"))
        self.assertTrue(self.sprites("full", sprite="seal-stamp", entity="operator:op"))
        self.assertTrue(self.entity("full", "operator:op")["label"].endswith("3 commits wait for the seal"))
        self.assertFalse(self.sprites("unknown", sprite="seal-stamp"))

    def test_every_pier_has_its_barrel_and_rope(self):
        for repo in ("alpha", "beta", "gamma"):
            with self.subTest(repo=repo):
                decor = {one["sprite"] for one in self.sprites("full", state=f"repo:{repo}")}
                self.assertTrue({"barrel", "rope-coil"} <= decor)

    def test_a_sprite_is_bound_only_to_a_real_state_of_a_kind_its_binds_allow(self):
        binding = self.data["binding"]
        self.assertEqual((binding["pilot"], binding["bench"]), ("ok", "ok"))
        for refused in ("nowhere", "wrongKind", "stranger"):
            with self.subTest(refused=refused):
                self.assertIn("unbound harbour sprites", binding[refused])

    def test_the_three_repositories_deployed_last_are_server_islands_newest_first_and_a_failed_deploy_is_a_problem(self):
        bay = self.data["bay"]
        self.assertEqual(bay["islands"], [
            {"id": "island:delta", "label": "delta: last deploy passed", "problem": False},
            {"id": "island:alpha", "label": "alpha: last deploy failed", "problem": True},
            {"id": "island:beta", "label": "beta: last deploy passed", "problem": False},
        ])
        self.assertEqual(bay["art"], ["island-a", "island-b", "island-c"])
        self.assertEqual(bay["none"], 0)

    def test_a_pier_with_open_dependabot_updates_has_a_supply_barge_and_none_without(self):
        self.assertEqual(self.data["bay"]["barges"], [
            {"id": "barge:alpha", "kind": "boat", "label": "alpha: 2 Dependabot updates wait"},
            {"id": "barge:gamma", "kind": "boat", "label": "gamma: 1 Dependabot update waits"},
        ])

    def test_the_lever_stands_at_the_crane_queue(self):
        self.assertEqual(self.data["bay"]["lever"], ["queue:railway"])

    def test_a_worker_phones_for_an_unread_call_carries_a_waiting_job_reads_a_running_row_and_a_mayday_outranks_all(self):
        self.assertEqual(self.data["activity"], {"read": "robot-read", "carry": "robot-carry", "phone": "robot-phone", "answered": "robot-read", "old": "robot-read",
                                                 "unknownReaders": "robot-read", "mayday": "robot-alarm"})

    def test_every_new_kind_has_a_tag_and_legend_words_and_an_unknown_kind_has_none(self):
        self.assertTrue(all(one["tag"] is not None for one in self.data["full"]["entities"].values()))
        rows = {(row["section"], row["key"]): row["text"] for row in self.data["legend"]}
        for key in (("yard", "boat"), ("yard", "bench"), ("yard", "island"), ("marks", "query")):
            with self.subTest(key=key):
                self.assertTrue(rows[key])
        self.assertEqual(rows[("yard", "ghost")], "")


if __name__ == "__main__":
    unittest.main()
