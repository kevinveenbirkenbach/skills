from __future__ import annotations

import functools
import itertools
import json
import subprocess
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from harbour_support import LAYOUT
from hub_support import HUB
from kvb_orchestrator import harbour_steer
from kvb_orchestrator.errors import Conflict, Missing, ToolError
from kvb_orchestrator.register import REGISTER

TEMPLATES = HUB / "templates"
SOURCES = [TEMPLATES / "queuetab.js", TEMPLATES / "queuecontrols.js", TEMPLATES / "ancestry.js", TEMPLATES / "harbour" / "scene" / "model.js", TEMPLATES / "harbour" / "scene" / "layout.js",
           TEMPLATES / "harbour" / "steer" / "plan.js", TEMPLATES / "harbour" / "scene" / "sprites.json"]
NAMES = {"BETA": "github.com/me/beta", "DELTA": "github.com/me/delta", "TASKED": "github.com/me/tasked", "NEW": "github.com/me/aardvark", "SITE": "github.com/me/omega"}
BETA, DELTA, TASKED, NEW, SITE = NAMES.values()
FRESH = "github.com/me/fresh-pier"
UNREADABLE = {"repos": [], "scanned": None, "error": "pkgmgr tree file unreadable"}
PROBE = LAYOUT + r"""
const fs = require("fs");
const [tabPath, controlsPath, ancestryPath, modelPath, layoutPath, planPath, spritesPath, names] = process.argv.slice(1);
global.QueueTab = require(tabPath);
global.QueueControls = require(controlsPath);
global.Ancestry = require(ancestryPath);
global.HarbourLayout = harbourLayout(layoutPath);
const M = require(modelPath);
const S = require(planPath);
const L = global.HarbourLayout;
const table = JSON.parse(fs.readFileSync(spritesPath, "utf8"));
const {BETA, DELTA, TASKED, NEW, SITE} = JSON.parse(names);
const SHIFT = 12;
const job = (id, status, position, extra = {}) => ({id, kind: "gate", agent: "Ann", session: "s-ann", task: "work/a", status, position, reason: "", eta_s: null, override: false, class: "feature", ...extra});
const jobs = [job("gate-1", "active", null), job("gate-2", "waiting", 1), job("gate-3", "waiting", 2, {barrier: true}), job("gate-4", "waiting", 3), job("hot-5", "waiting", 4, {class: "hotfix"})];
const state = {
  graph: {everyone: [{id: "op", kind: "operator", label: "Operator"}, {id: "s-ann", kind: "session", label: "Ann"}, {id: "ext-1", kind: "session", label: "Visitor", scope: "external"}]},
  humans: {people: []},
  presence: {"s-ann": "working"},
  tasks: [{task: "t1", worker: "Ann", repo: TASKED}],
  queue_jobs: jobs,
};
const order = [DELTA, null, BETA, TASKED];
const read = (repos, kept, extra = {}) => ({repos, memory: "ok", building: [], piers: {order: kept, moved: {}, shift: SHIFT}, ...extra});
const lay = (view) => L.place(M.build({state, harbour: view}), table, S.stored(view));
const xs = (scene, kind) => Object.fromEntries(scene.entities.filter((one) => one.kind === kind).map((one) => [kind === "pier" ? one.repo : one.id, one.box.x]));
const yard = lay(read([BETA, DELTA], order));
const shifted = lay({...read([BETA, DELTA], order), piers: {order, moved: {piers: {[BETA]: 5}, halls: {forge: -3}}, shift: SHIFT}});
const spans = (scene) => Object.fromEntries([...scene.entities.filter((one) => one.kind === "station" && one.hall).map((one) => [one.id, [one.box.x, one.box.x + one.box.w]]),
  ...scene.piers.map((pier) => [`repo:${pier.repo}`, [Math.min(pier.x, pier.slipway.x), Math.max(pier.shed.x + pier.shed.w, pier.slipway.x + pier.slipway.w)]])]);
const out = {
  before: xs(yard, "pier"),
  appended: xs(lay(read([BETA, DELTA, NEW], [...order, NEW])), "pier"),
  unsaved: xs(lay(read([BETA, DELTA, NEW], order)), "pier"),
  control: {before: xs(lay(read([BETA, DELTA], [])), "pier"), after: xs(lay(read([BETA, DELTA, NEW], [])), "pier")},
  slots: [[BETA, "github.com/x/zz", TASKED, DELTA, BETA, "github.com/x/aa", "github.com/x/aa"], [DELTA, "github.com/x/aa", "github.com/x/zz", BETA, TASKED]]
    .map((repos) => Object.fromEntries([...L.slots(repos, order)].sort())),
  site: lay(read([BETA, DELTA], [...order, SITE], {building: [SITE]})).entities.filter((one) => one.repo === SITE && one.kind === "pier").map((one) => ({id: one.id, building: Boolean(one.building), x: one.box.x})),
  built: xs(lay(read([BETA, DELTA, SITE], [...order, SITE])), "pier")[SITE],
  stations: xs(yard, "station"),
  shiftedPiers: xs(shifted, "pier"),
  shiftedStations: xs(shifted, "station"),
  spans: spans(yard),
  shiftedSpans: spans(shifted),
  halls: yard.entities.filter((one) => one.kind === "station" && one.hall).map((one) => one.hall),
};
const byId = new Map(yard.entities.map((one) => [one.id, one]));
const crate = (id) => byId.get(`job:${id}`);
const worker = yard.entities.find((one) => one.kind === "worker");
const guest = yard.entities.find((one) => one.kind === "guest");
const pier = yard.entities.find((one) => one.kind === "pier" && one.repo === BETA);
const hall = {id: "station:forge", kind: "station", hall: "forge", actions: ["open"], principals: []};
const plan = (dragged, target, rows = jobs) => {
  const found = S.drop(dragged, target, rows);
  return found && {verb: found.verb, argv: found.argv || null, job: found.job || null, worker: found.worker || null, change: found.change || null, refusal: found.refusal || null};
};
const commandJobs = jobs.map((one) => (one.id === "gate-2" ? {...one, task: "operator/push"} : one.id === "gate-4" ? {...one, task: ""} : one));
out.drops = {inBand: plan(crate("gate-4"), crate("gate-2")), otherBand: plan(crate("gate-4"), crate("hot-5")), self: plan(crate("gate-4"), crate("gate-4")),
  running: plan(crate("gate-1"), crate("gate-2")), worker: plan(crate("gate-2"), worker), guest: plan(crate("gate-2"), guest), ann: worker.label,
  commandTask: plan(crate("gate-2"), worker, commandJobs), noTask: plan(crate("gate-4"), worker, commandJobs)};
const sheetCard = QueueTab.cards(jobs).find((one) => one.id === "gate-2");
out.assignTwin = QueueControls.assignChange(sheetCard.task, worker.label);
const paused = (flag) => S.items(byId.get("queue:railway"), {jobs, tree: null, stored: {}, paused: flag}).map((item) => ({key: item.key, label: item.label, run: item.run, argv: item.argv}));
out.lever = {running: paused(false), paused: paused(true), rowRunning: QueueControls.pauseArgv(false, null), rowPaused: QueueControls.pauseArgv(true, null),
  tilt: [S.leverTilt({sprite: "lever"}, true), S.leverTilt({sprite: "lever"}, false), S.leverTilt({sprite: "crane"}, true)], seams: [...S.build(null, {jobs, tree: null, stored: {}}), ...S.items(pier, {jobs, tree: null, stored: {}})].filter((item) => item.run === "seam").length,
  benches: [...S.build(null, {jobs, tree: null, stored: {}}), ...S.items(pier, {jobs, tree: null, stored: {}})].filter((item) => item.key === "workbench").map((item) => ({run: item.run, repo: item.repo}))};
out.draggable = Object.fromEntries(Object.entries({running: crate("gate-1"), waiting: crate("gate-2"), boom: byId.get("hold:gate-3"), pier, building: {kind: "pier", repo: SITE, building: true},
  hall, plain: {kind: "station", id: "station:lighthouse"}, railway: byId.get("queue:railway"), worker, guest}).map(([name, one]) => [name, S.draggable(one, jobs)]));
const context = (stored) => ({jobs, tree: null, stored});
const params = (entity, stored = {}) => Object.fromEntries(S.items(entity, context(stored)).map((item) => [item.key, {run: item.run, verb: item.verb || null, ids: item.ids || null,
  lift: item.lift === undefined ? null : item.lift, mode: item.mode || null, pair: item.card ? [item.card.id, item.target.id] : null, body: item.body || null}]));
out.items = {free: params(crate("gate-2")), held: params(crate("gate-3")), last: params(crate("gate-4")), boom: params(byId.get("hold:gate-3")), railway: params(byId.get("queue:railway")),
  guest: params(guest), worker: params(worker), running: params(crate("gate-1")), pier: params(pier, {piers: {}, halls: {}, shift: SHIFT}), movedPier: params(pier, {piers: {[BETA]: 4}, halls: {}, shift: SHIFT}),
  hall: params(hall, {piers: {}, halls: {}, shift: SHIFT})};
const kept = (dx) => ({order, piers: dx === null ? {} : {[BETA]: dx}, halls: {}, shift: SHIFT});
out.shift = {step: S.STEP, limit: SHIFT, right: S.shift(pier, kept(1), S.STEP), left: S.shift(pier, kept(1), -S.STEP), capped: S.shift(pier, kept(SHIFT), S.STEP),
  floored: S.shift(pier, kept(-SHIFT), -S.STEP), fresh: S.shift(pier, kept(null), S.STEP), hall: S.shift(hall, {...kept(null), halls: {forge: 2}}, S.STEP)};
const tree = {
  repos: [{name: BETA, path: "/home/op/Repositories/beta", default: "main"}, {name: DELTA, path: "/home/op/Repositories/delta", default: ""}],
  gates: {"/home/op/Repositories/beta": {main: {resolved: {commit: {level: "test", source: "main"}, merge: {level: "e2e", source: "main"}, pr: {level: "quick", source: "main"}}}}},
};
out.upgrades = [S.upgrades(BETA, tree), S.upgrades(DELTA, tree), S.upgrades("github.com/x/y", tree), S.upgrades(BETA, null)];
const menu = (focus) => S.build(focus, {jobs, tree, stored: kept(null)}).map(({key, run, label}) => ({key, run, label}));
out.build = {none: menu(null), pier: menu(pier), guest: menu(guest), crate: menu(crate("gate-2"))};
out.stored = [S.stored({piers: {order: [BETA, null, DELTA], moved: {piers: {[BETA]: 4}, halls: {forge: -2}}, shift: SHIFT}}), S.stored(null)];
const drawn = (view) => lay(view);
out.quay = [S.quay(yard, S.stored(read([BETA, DELTA], order))), S.quay(yard, S.stored(read([BETA, DELTA], [DELTA, BETA]))),
  S.quay(drawn(read([BETA, DELTA], order, {building: [SITE]})), S.stored(read([BETA, DELTA], order)))];
out.prefix = [S.prefix(["github.com/me/a", "github.com/me/b", "gitlab.com/x/c", "local"]), S.prefix([])];
const added = {task: "operator/harbour-pier-1", sha256: "a".repeat(64), directory: "/"};
const listed = {kind: "operator", id: "operator/harbour-pier-1", sha256: "a".repeat(64), directory: "/"};
out.approvable = [listed, {...listed, sha256: "b".repeat(64)}, {...listed, directory: "/tmp"}, {...listed, id: "operator/other"}, {...listed, kind: "review"}, null, {...listed, need_gb: 0}, {...listed, need_gb: null}]
  .map((row) => S.approvable(row, added));
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES), json.dumps(NAMES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class TestHarbourQuay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_new_repository_leaves_the_existing_piers_in_place(self):
        before = self.data["before"]
        self.assertEqual(set(before), {BETA, DELTA, TASKED})
        for after in (self.data["appended"], self.data["unsaved"]):
            self.assertEqual({repo: after[repo] for repo in before}, before)
            self.assertGreater(after[NEW], max(before.values()))

    def test_negative_control_without_a_stored_order_a_new_repository_moves_an_existing_pier(self):
        control = self.data["control"]
        self.assertNotEqual({repo: control["after"][repo] for repo in control["before"]}, control["before"])

    def test_slots_follow_the_stored_order_whatever_the_listing_its_duplicates_and_unknown_names(self):
        first, second = self.data["slots"]
        self.assertEqual(first, second)
        self.assertEqual(first, {DELTA: 0, BETA: 2, TASKED: 3, "github.com/x/aa": 4, "github.com/x/zz": 5})

    def test_a_pier_being_built_is_a_construction_site_on_the_slot_its_finished_pier_takes(self):
        self.assertEqual(self.data["site"], [{"id": f"repo:{SITE}", "building": True, "x": self.data["built"]}])
        self.assertGreater(self.data["built"], max(self.data["before"].values()))

    def test_an_operators_offsets_move_that_pier_and_that_hall_only(self):
        piers, stations = self.data["shiftedPiers"], self.data["shiftedStations"]
        self.assertAlmostEqual(piers[BETA] - self.data["before"][BETA], 5)
        self.assertAlmostEqual(stations["station:forge"] - self.data["stations"]["station:forge"], -3)
        home, after = self.data["spans"], self.data["shiftedSpans"]
        moved = [after[f"repo:{BETA}"], after["station:forge"]]
        covered = {one for one, span in home.items() if any(span[0] < other[1] and other[0] < span[1] for other in moved)} - {f"repo:{BETA}", "station:forge"}
        self.assertTrue(covered)
        self.assertEqual({one: span for one, span in after.items() if one not in covered | {f"repo:{BETA}", "station:forge"}},
                         {one: span for one, span in home.items() if one not in covered | {f"repo:{BETA}", "station:forge"}})
        ordered = sorted(after.values())
        self.assertFalse([pair for pair in itertools.pairwise(ordered) if pair[0][1] > pair[1][0] + 1e-9])
        self.assertIn("forge", self.data["halls"])

    def test_the_page_asks_for_a_settle_when_its_drawn_piers_differ_from_the_stored_quay(self):
        same, stale, building = self.data["quay"]
        self.assertEqual(same, {"repos": sorted([BETA, DELTA, TASKED]), "changed": False})
        self.assertTrue(stale["changed"])
        self.assertEqual(building["repos"], sorted([BETA, DELTA, TASKED, SITE]))
        self.assertTrue(building["changed"])


class TestHarbourSteerPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_crate_dropped_in_its_band_moves_before_the_target_and_nowhere_else(self):
        drops = self.data["drops"]
        self.assertEqual(drops["inBand"], {"verb": "move", "argv": ["move", "gate-4", "--before", "gate-2"], "job": None, "worker": None, "change": None, "refusal": None})
        self.assertEqual([drops[key] for key in ("otherBand", "self", "running", "guest")], [None, None, None, None])
        self.assertEqual((drops["worker"]["verb"], drops["worker"]["job"], drops["worker"]["worker"], drops["worker"]["argv"]), ("assign", "gate-2", drops["ann"], None))

    def test_a_crate_on_a_worker_sends_the_job_sheets_assign_item_for_its_task_and_the_job_stays(self):
        worker = self.data["drops"]["worker"]
        self.assertEqual(worker["change"], self.data["assignTwin"])
        self.assertEqual(worker["change"], {"task": "work/a", "argv": ["set", "work/a", "--worker", "Ann"]})
        self.assertIsNone(worker["refusal"])

    def test_a_crate_of_a_command_task_or_without_a_task_names_why_and_carries_no_change(self):
        for key, words in (("commandTask", "operator/push"), ("noTask", "no register task")):
            with self.subTest(key=key):
                found = self.data["drops"][key]
                self.assertEqual((found["verb"], found["change"]), ("assign", None))
                self.assertIn(words, found["refusal"])

    def test_the_lever_signs_exactly_the_row_mode_pause_argv_and_resume_while_paused(self):
        lever = self.data["lever"]
        self.assertEqual(lever["running"], [{"key": "pause", "label": "Pull the lever: pause the queue", "run": "queue", "argv": lever["rowRunning"]}])
        self.assertEqual(lever["paused"], [{"key": "resume", "label": "Release the lever: resume the queue", "run": "queue", "argv": lever["rowPaused"]}])
        self.assertEqual((lever["rowRunning"], lever["rowPaused"]), (["pause"], ["resume"]))

    def test_the_lever_leans_only_while_paused_and_no_seam_is_left(self):
        pulled, upright, crane = self.data["lever"]["tilt"]
        self.assertEqual((pulled["still"], pulled["skew"] > 0), (True, True))
        self.assertEqual((upright, crane), (None, None))
        self.assertEqual(self.data["lever"]["seams"], 0)

    def test_new_workbench_opens_the_agent_start_dialog_for_the_piers_repository_or_every_task(self):
        self.assertEqual(self.data["lever"]["benches"], [{"run": "start", "repo": None}, {"run": "start", "repo": BETA}])

    def test_a_waiting_crate_a_standing_pier_a_hall_and_the_lever_drag_and_nothing_else(self):
        self.assertEqual(self.data["draggable"], {"running": False, "waiting": True, "boom": False, "pier": True, "building": False, "hall": True, "plain": False,
                                                  "railway": True, "worker": False, "guest": False})

    def test_crate_entries_hand_queueact_and_queuedrop_what_row_modes_buttons_and_drag_hand_them(self):
        free, held, last = (self.data["items"][key] for key in ("free", "held", "last"))
        self.assertEqual(free["hold"], act("barrier", ["gate-2"], False, "flexible"))
        self.assertEqual(free["start-absolute"], act("override", ["gate-2"], False, "absolute"))
        self.assertEqual(held["lift"], act("barrier", ["gate-3"], True, "flexible"))
        self.assertEqual(self.data["items"]["boom"], {"lift": act("barrier", ["gate-3"], True, "flexible")})
        self.assertNotIn("hold", held)
        self.assertEqual((free["later"]["pair"], held["earlier"]["pair"], held["later"]["pair"]), (["gate-3", "gate-2"], ["gate-3", "gate-2"], ["gate-4", "gate-3"]))
        self.assertNotIn("earlier", free)
        self.assertNotIn("later", last)
        self.assertEqual(self.data["items"]["running"], {})

    def test_assign_opens_the_job_sheet_the_lever_signs_the_workbench_starts_and_a_guest_or_worker_gets_no_entry(self):
        self.assertEqual(self.data["items"]["free"]["assign"]["run"], "sheet")
        self.assertEqual({key: one["run"] for key, one in self.data["items"]["railway"].items()}, {"pause": "queue"})
        self.assertEqual([one["run"] for one in self.data["build"]["none"] if one["key"] == "workbench"], ["start"])
        self.assertEqual((self.data["items"]["guest"], self.data["items"]["worker"]), ({}, {}))
        self.assertFalse(any("Assign" in one["label"] for one in self.data["build"]["guest"]))

    def test_a_pier_or_hall_offset_steps_from_the_stored_one_and_stays_inside_the_served_limit(self):
        shift = self.data["shift"]
        step, limit = shift["step"], shift["limit"]
        self.assertEqual((shift["right"]["dx"], shift["right"]["expect"], shift["right"]["kind"], shift["right"]["name"]), (min(limit, 1 + step), 1, "piers", BETA))
        self.assertEqual(shift["left"]["dx"], max(-limit, 1 - step))
        self.assertEqual((shift["capped"]["dx"], shift["floored"]["dx"]), (limit, -limit))
        self.assertEqual((shift["fresh"]["dx"], shift["fresh"]["expect"]), (min(limit, step), None))
        self.assertEqual((shift["hall"]["kind"], shift["hall"]["name"], shift["hall"]["expect"]), ("halls", "forge", 2))
        self.assertNotIn("home", self.data["items"]["pier"])
        self.assertEqual(self.data["items"]["movedPier"]["home"]["body"], {"kind": "piers", "name": BETA, "dx": None, "expect": 4})
        self.assertEqual(set(self.data["items"]["hall"]), {"left", "right"})

    def test_an_upgrade_raises_each_gate_of_the_default_branch_one_level(self):
        upgrades, no_default, unknown, no_tree = self.data["upgrades"]
        self.assertEqual([(one["action"], one["from"], one["to"], one["argv"]) for one in upgrades],
                         [("commit", "test", "quality-high", rule("commit", "quality-high")), ("push", "none", "quick", rule("push", "quick")), ("pr", "quick", "test", rule("pr", "test"))])
        self.assertEqual((no_default, unknown, no_tree), ([], [], []))

    def test_the_build_menu_holds_a_new_pier_the_focused_objects_entries_and_one_workbench(self):
        build = self.data["build"]
        self.assertEqual([one["key"] for one in build["none"]], ["new-pier", "workbench"])
        for focus in ("pier", "crate"):
            keys = [one["key"] for one in build[focus]]
            self.assertEqual((keys[0], keys.count("workbench")), ("new-pier", 1), keys)
        self.assertTrue({"left", "right", "upgrade-commit"} <= {one["key"] for one in build["pier"]})
        self.assertIn("hold", [one["key"] for one in build["crate"]])

    def test_the_hub_answer_becomes_the_stored_order_offsets_and_limit(self):
        kept, empty = self.data["stored"]
        self.assertEqual(kept, {"order": [BETA, None, DELTA], "piers": {BETA: 4}, "halls": {"forge": -2}, "shift": 12})
        self.assertEqual(empty, {"order": [], "piers": {}, "halls": {}, "shift": 0})
        self.assertEqual(self.data["prefix"], ["github.com/me/", ""])

    def test_the_new_piers_gesture_approves_only_the_listed_row_holding_the_added_command_and_directory(self):
        self.assertEqual(self.data["approvable"], [True, False, False, False, False, False, False, True])


def body(payload: dict) -> bytes:
    return json.dumps(payload).encode()


def act(verb: str, ids: list[str], lift: bool, mode: str) -> dict:
    return {"run": "act", "verb": verb, "ids": ids, "lift": lift, "mode": mode, "pair": None, "body": None}


def rule(action: str, level: str) -> list[str]:
    return ["rule", "set", "--repo", "/home/op/Repositories/beta", "--branch", "main", "--action", action, "--level", level]


def scan(*names: str, scanned: float | None = 1.0) -> dict:
    return {"repos": [{"name": name} for name in names], "scanned": scanned}


class TestHarbourStore(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.council = Path(scratch.name)
        self.halls = {"forge", "lighthouse"}
        self.held: list[bool] = []

    def settle(self, tree: dict, who: str = "ann") -> list:
        def read() -> dict:
            self.held.append(harbour_steer.lock.locked())
            return tree

        return harbour_steer.settle(self.council, types.SimpleNamespace(get=read), who, b"{}")["order"]

    def move(self, who: str, kind: str, name: str, dx: object, expect: object) -> dict:
        return harbour_steer.move(self.council, who, self.halls, body({"kind": kind, "name": name, "dx": dx, "expect": expect}))

    def build(self, *repos: str, ended: str | None = None) -> None:
        rows = {f"operator/build-{at}": {"title": harbour_steer.command_of(repo), "status": "queued"} for at, repo in enumerate(repos)}
        done = {f"operator/built-{at}": {"title": harbour_steer.command_of(repo), "status": "done", "end": ended} for at, repo in enumerate(repos) if ended}
        (self.council / REGISTER).write_text(json.dumps(done or rows), encoding="utf-8")

    def test_the_quay_takes_the_hubs_own_piers_under_the_lock_and_a_new_name_takes_the_first_freed_slot(self):
        self.assertEqual(self.settle(scan(DELTA, BETA)), [BETA, DELTA])
        self.build(NEW)
        self.assertEqual(self.settle(scan(BETA, DELTA, TASKED)), [BETA, DELTA, NEW, TASKED])
        self.assertEqual(self.settle(scan(DELTA, TASKED)), [None, DELTA, NEW, TASKED])
        self.assertEqual(self.settle(scan(DELTA, TASKED, SITE)), [SITE, DELTA, NEW, TASKED])
        self.build()
        self.assertEqual(self.settle(scan(DELTA, TASKED, SITE)), [SITE, DELTA, None, TASKED])
        self.assertEqual(set(self.held), {True})

    def test_a_finished_creation_keeps_its_slot_until_a_scan_newer_than_its_end(self):
        self.build(NEW)
        self.assertEqual(self.settle(scan(BETA)), [NEW, BETA])
        self.build(NEW, ended="1970-01-01T00:00:05+00:00")
        self.assertEqual(self.settle(scan(BETA, SITE, scanned=1.0)), [NEW, BETA, SITE])
        self.assertEqual(self.settle(scan(NEW, BETA, SITE, scanned=10.0)), [NEW, BETA, SITE])
        self.assertEqual(self.settle(scan(BETA, SITE, scanned=10.0)), [None, BETA, SITE])

    def test_a_scan_dated_in_the_future_frees_no_slot_and_one_inside_the_window_does(self):
        self.settle(scan(BETA, DELTA))
        self.assertEqual(self.settle(scan(DELTA, scanned=time.time() + 3600)), [BETA, DELTA])
        self.assertEqual(self.settle(scan(DELTA, scanned=time.time() - 60)), [None, DELTA])

    def test_an_unreadable_or_never_scanned_tree_frees_no_slot(self):
        self.settle(scan(BETA, DELTA))
        self.build(NEW)
        for tree in (UNREADABLE, scan(scanned=None)):
            with self.subTest(tree=tree):
                self.assertEqual(self.settle(tree), [BETA, DELTA, NEW])
        self.assertEqual(self.settle(scan()), [None, None, NEW])

    def test_a_name_too_long_or_not_printable_is_skipped_and_the_others_settle(self):
        named = [BETA, "github.com/me/" + "n" * harbour_steer.NAME_LIMIT, f"github.com/me/bad{chr(0x202E)}name", "github.com/me/tab\tname", DELTA]
        self.assertEqual(self.settle(scan(*named)), [BETA, DELTA])

    def test_freed_slots_are_reused_up_to_the_cap_and_a_name_past_it_waits_without_a_refusal(self):
        names = [f"github.com/me/r{at}" for at in range(5)]
        with mock.patch.object(harbour_steer, "ORDER_LIMIT", 3):
            self.assertEqual(self.settle(scan(*names[:4])), names[:3])
            self.assertEqual(self.settle(scan(*names[1:4])), [names[3], names[1], names[2]])
            self.assertEqual(self.settle(scan(*names[1:])), [names[3], names[1], names[2]])
        self.assertEqual(self.settle(scan(*names[1:])), [names[3], names[1], names[2], names[4]])

    def test_any_settle_drops_every_principals_offsets_of_gone_piers_and_keeps_the_rest(self):
        self.settle(scan(BETA, DELTA))
        self.move("ann", "piers", BETA, 3, None)
        self.move("bob", "piers", BETA, -3, None)
        self.move("bob", "piers", DELTA, 2, None)
        self.move("carol", "halls", "forge", -1, None)
        self.settle(scan(DELTA), "dave")
        self.assertEqual(harbour_steer.stored(self.council)["moved"], {"bob": {"piers": {DELTA: 2}, "halls": {}}, "carol": {"piers": {}, "halls": {"forge": -1}}})

    def test_a_settle_takes_no_list_and_a_refused_write_leaves_the_store_as_it_was(self):
        self.settle(scan(BETA))
        before = (self.council / harbour_steer.PIERS_FILE).read_bytes()
        for payload in (b'{"repos": ["github.com/x/y"]}', b"[]", b"{"):
            with self.subTest(payload=payload), self.assertRaises(ToolError):
                harbour_steer.settle(self.council, types.SimpleNamespace(get=lambda: scan(BETA, "github.com/x/y")), "ann", payload)
        with mock.patch.object(harbour_steer, "FILE_LIMIT", 10), self.assertRaises(ToolError):
            self.move("ann", "piers", BETA, 1, None)
        self.assertEqual((self.council / harbour_steer.PIERS_FILE).read_bytes(), before)

    def test_offsets_are_kept_per_operator_and_a_stale_write_is_refused(self):
        self.settle(scan(BETA))
        self.assertEqual(self.move("ann", "piers", BETA, 5, None)["moved"], {"piers": {BETA: 5}, "halls": {}})
        self.assertEqual(self.move("bob", "halls", "forge", -2, None)["moved"], {"piers": {}, "halls": {"forge": -2}})
        with self.assertRaises(Conflict):
            self.move("ann", "piers", BETA, 6, None)
        self.assertEqual(self.move("ann", "piers", BETA, None, 5)["moved"], {"piers": {}, "halls": {}})
        self.assertEqual(harbour_steer.shown(harbour_steer.stored(self.council), "bob")["moved"]["halls"], {"forge": -2})

    def test_a_bad_offset_name_or_kind_is_refused_without_an_overflow(self):
        self.settle(scan(BETA))
        for dx in (10**400, -(10**400), float("inf"), float("nan"), True, "5", harbour_steer.SHIFT + 1, [1]):
            with self.subTest(dx=repr(dx)[:16]), self.assertRaises(ToolError):
                self.move("ann", "piers", BETA, dx, None)
        with self.assertRaises(ToolError):
            self.move("ann", "docks", BETA, 1, None)
        for kind, name in (("piers", "github.com/me/nowhere"), ("halls", "castle"), ("piers", None)):
            with self.subTest(name=name), self.assertRaises(Missing):
                self.move("ann", kind, name, 1, None)

    def test_a_damaged_file_reads_as_an_empty_store(self):
        (self.council / harbour_steer.PIERS_FILE).write_text(json.dumps({"order": [BETA, BETA, 7, ""], "moved": {"ann": {"piers": {BETA: 10**400, DELTA: 2}, "halls": "x"}, "bob": 3}}), encoding="utf-8")
        self.assertEqual(harbour_steer.stored(self.council), {"order": [BETA, None, None, None], "moved": {"ann": {"piers": {DELTA: 2}, "halls": {}}}})
        (self.council / harbour_steer.PIERS_FILE).write_text("[", encoding="utf-8")
        self.assertEqual(harbour_steer.stored(self.council), {"order": [], "moved": {}})

    def test_any_open_operator_row_running_the_create_command_builds_its_pier(self):
        rows = {"operator/agent-row": {"title": harbour_steer.command_of(FRESH), "status": "queued"}, "operator/done": {"title": harbour_steer.command_of(SITE), "status": "done"},
                "operator/odd": {"title": f"pkgmgr create {NEW}", "status": "queued"}, "work/x": {"title": harbour_steer.command_of(NEW), "status": "running"}}
        (self.council / REGISTER).write_text(json.dumps(rows), encoding="utf-8")
        self.assertEqual(harbour_steer.building(self.council), {FRESH: "operator/agent-row"})


if __name__ == "__main__":
    unittest.main()
