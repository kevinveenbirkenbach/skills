from __future__ import annotations

import json
import shutil
import unittest

from hub_case import HubCase
from hub_support import HUB, signing
from hub_support import key as passkey
from kvb_orchestrator import queue_order
from kvb_orchestrator.queuelist.rows import queue_job
from test_hub_queue_controls import LEARNED
from test_hub_queue_priority import node
from test_hub_tab_flyout import DOM_STUB

QUEUE_CONTROLS = HUB / "templates" / "queuecontrols.js"
PROFILE_SET = ["priority", "profile", "set", "Background", "--order", "keeps_rank", "--admit", "queue", "--others", "beside",
               "--colour", "#888888", "--style", "dotted", "--width", "1"]
CONTROLS_PROBE = r"""
const C = require(process.argv[1]);
const learned = JSON.parse(process.argv[2]);
const rows = C.ladder(learned);
const dragged = C.moved(rows, "agent", "hotfix");
const off = C.switched(dragged, "hotfix");
const jobs = [{id: "a", status: "waiting", agent: "Low", class: "hotfix", prio: 1}, {id: "b", status: "waiting", agent: "High", class: "feature", prio: 1}];
const draft = {name: "Background", order: "keeps_rank", admit: "queue", others: "beside", ring: {colour: "#888888", style: "dotted", width: 1}};
console.log(JSON.stringify({
  strategies: C.strategies(learned, {strategy: "fair"}).map((card) => [card.id, card.active, card.staged]),
  line: C.strategyLine(learned),
  unknown: C.strategyLine(null),
  origins: ["load_limits.band_high", "strategy.order", "policy.idle_minutes", "budget_percent.ram"].map((key) => C.origin(learned, key)),
  sentence: C.sentence(draft),
  stroke: [C.stroke(draft.ring), C.stroke({colour: "red", style: "solid", width: 9})],
  profiles: C.profiles(learned).map((p) => [p.name, p.preset, p.sentence]),
  problems: [C.draftProblem(draft, null, ["absolute"]), C.draftProblem({...draft, name: "normal"}, null, []), C.draftProblem({...draft, name: "absolute"}, null, ["absolute"]),
    C.draftProblem({...draft, name: "Other"}, "absolute", ["absolute"]), C.draftProblem({...draft, ring: {...draft.ring, width: 6}}, null, [])],
  argv: [C.profileArgv(draft, null), C.profileArgv({...draft, name: "Quiet"}, "Background")],
  steps: rows.map((row) => [row.step, row.locked]),
  dragged: C.ladderText(dragged),
  off: C.ladderText(off),
  locked: C.moved(rows, "guards", "agent") === rows,
  reset: C.resetText(),
  preview: [C.preview(jobs, rows, ["High", "Low"]), C.preview(jobs, dragged, ["High", "Low"])],
  pause: [C.pauseMark({paused: {since: 0, by: "Operator"}}, 600).text, C.pauseMark({paused: {since: 0, by: "Operator", until: 7200}}, 600).text.includes("until"),
    C.pauseMark({paused: null}, 600), C.pauseMark({paused: {malformed: true}}, 600).text],
  settings: [C.pauseSettings(null), C.pauseSettings({pause: {who: 3, light: 1, start_now: 2}})],
  argvs: [C.pauseArgv(false, null), C.pauseArgv(false, "2"), C.pauseArgv(true, "2")],
  clashes: [C.draftProblem({...draft, name: "Quiet"}, null, ["Background"], C.profiles(learned)), C.draftProblem(draft, "Background", ["Background"], C.profiles(learned)),
    C.draftProblem({...draft, name: "Quiet", ring: {...draft.ring, style: "dashed"}}, null, ["Background"], C.profiles(learned))],
}));
"""
WHY_PROBE = DOM_STUB + r"""
const fs = require("fs");
const vm = require("vm");
const [dir, raw] = process.argv.slice(1);
const learned = JSON.parse(raw);
const jobs = [{id: "q-1", status: "waiting", ladder_step: "hotfix", trace: ["hotfix first", "then fifo"]}, {id: "q-2", status: "waiting", trace: ["fifo"]},
  {id: "q-3", status: "waiting", ladder_step: "guards", trace: ["guards hold it"]}];
const context = vm.createContext({console, JSON, Object, Array, String, Number, Boolean, Set, Map, h, icon, named, document: doc,
  QueueControls: require(`${dir}/queuecontrols.js`), queueTab: {data: learned}, state: {queue_jobs: jobs, agent_order: []}, drawQueue: () => {}, signQueue: async () => false});
vm.runInContext(fs.readFileSync(`${dir}/queue/controls.js`, "utf8"), context);
const pick = (id) => {
  vm.runInContext(`queueControls.why = ${JSON.stringify(id)}`, context);
  const section = context.ladderSection();
  const rungs = section.all().filter((one) => one.tag === "li");
  const trace = section.all().find((one) => Object.hasOwn(one.attrs, "data-why-trace"));
  return {marked: rungs.filter((one) => String(one.attrs.class).split(" ").includes("why")).map((one) => [one.attrs["data-step"], one.attrs["aria-current"]]),
    current: rungs.filter((one) => one.attrs["aria-current"]).length, trace: trace ? trace.textContent : null};
};
console.log(JSON.stringify({hotfix: pick("q-1"), guards: pick("q-3"), untraced: pick("q-2"), none: pick("")}));
"""
CONTROLS = {
    **LEARNED,
    "strategy": {"name": "throughput", "label": "Custom (from Throughput)", "changed": ["load_limits.band_high"], "order": "shortest", "backfill": 1,
                 "presets": {"throughput": {"load_limits.band_high": 95, "strategy.order": "shortest"}}},
    "policy": {"idle_minutes": 30}, "policy_bounds": {"idle_minutes": [1, 1440]},
    "priority_profiles": [{"name": "absolute", "order": "leads", "admit": "past_band", "others": "beside", "ring": {"colour": "#d4a017", "style": "solid", "width": 2}},
                          {"name": "Background", "order": "keeps_rank", "admit": "queue", "others": "beside", "ring": {"colour": "#888888", "style": "dotted", "width": 1}}],
    "pause": {"who": 1, "start_now": 0, "light": 0, "card_rows": 0}, "paused": None,
}


class TestStrategyArgv(unittest.TestCase):
    def test_the_signed_contract_takes_strategy_ladder_profile_and_pause_changes(self):
        for argv in (["config", "set", "strategy", "throughput"], ["config", "set", "strategy.order", "lifo"], ["config", "set", "strategy.backfill", "0"],
                     ["config", "set", "policy.idle_minutes", "20"], ["config", "set", "load_limits.cpu_overbook_percent", "120"],
                     ["config", "set", "priority_ladder", "agent,hotfix:off,jump,move,profile,rank,order"],
                     PROFILE_SET, [*PROFILE_SET, "--rename", "Quiet"], ["priority", "profile", "rm", "Background"], ["priority", "profile", "reset"],
                     ["priority", "set", "--agent", "Skills", "--mode", "Background"], ["override", "test-1", "--mode", "Machine alone"],
                     ["pause"], ["pause", "--for", "2"], ["resume"], ["config", "set", "pause.who", "2"], ["config", "set", "pause.start_now", "1"],
                     ["config", "set", "pause.light", "1"], ["config", "set", "pause.card_rows", "1"]):
            with self.subTest(argv=argv):
                self.assertEqual(signing.queue_argv(argv), argv)

    def test_a_malformed_strategy_ladder_profile_or_pause_change_is_refused(self):
        cases = {
            "strategy": ["config", "set", "strategy", "serial"], "order": ["config", "set", "strategy.order", "random"],
            "ladder": ["config", "set", "priority_ladder", "jump"], "policy": ["config", "set", "policy.window", "5"],
            "profile knob": [*PROFILE_SET[:-2]], "profile colour": [*PROFILE_SET[:11], "grey", *PROFILE_SET[12:]],
            "profile extra": [*PROFILE_SET, "--slots", "2"], "profile rm twice": ["priority", "profile", "rm", "a", "b"],
            "pause word": ["pause", "x"], "pause for word": ["pause", "--for", "x"], "resume lift": ["resume", "--lift"], "pause other": ["config", "set", "pause.other", "1"],
            "normal start": ["override", "test-1", "--mode", "normal"],
        }
        for name, argv in cases.items():
            with self.subTest(name=name):
                self.assertRaises(signing.Refused, signing.queue_argv, argv)


class TestProfileSave(HubCase):
    def test_a_profile_is_saved_by_one_signature_and_an_unsigned_or_foreign_save_writes_nothing(self):
        items, other = [{"kind": "queue", "argv": PROFILE_SET}], [{"kind": "queue", "argv": ["priority", "profile", "reset"]}]
        signer = self.pin()
        for name, proof, reason in (("unsigned", None, "needs the passkey signature"), ("signed for another change", self.signed(other, signer), "list every approved item"),
                                    ("signed by an unknown passkey", self.signed(items, passkey(-7, "stranger")), "not signed")):
            with self.subTest(name=name):
                status, _, body = self.post_json("/api/queue", {"items": items, "proof": proof}, self.guard(self.host))
                self.assertEqual(status, 400, body)
                self.assertIn(reason, body.decode())
                self.assertEqual(self.runner_jobs(), [])
        status, _, body = self.post_json("/api/queue", {"items": items, "proof": self.signed(items, signer)}, self.guard(self.host))
        self.assertEqual(status, 202, body)
        self.assertEqual([job["argv"] for job in self.runner_jobs()], [PROFILE_SET])


class TestControlsLearned(unittest.TestCase):
    def test_learned_carries_the_control_keys_and_drops_a_malformed_one(self):
        read = queue_order.learned_of(json.dumps(CONTROLS))
        for key in ("strategy", "policy", "policy_bounds", "priority_profiles", "pause"):
            with self.subTest(key=key):
                self.assertEqual(read[key], CONTROLS[key])
        self.assertIsNone(read["paused"])
        self.assertNotIn("strategy", queue_order.learned_of(json.dumps({**LEARNED, "strategy": "fair"})))

    def test_a_row_carries_its_ladder_step_and_its_pause(self):
        job = queue_job({"id": "q-1", "ladder_step": "hotfix", "pause": {"since": 1, "by": "Operator"}})
        self.assertEqual((job["ladder_step"], job["paused"]), ("hotfix", True))
        self.assertNotIn("ladder_step", queue_job({"id": "q-1", "ladder_step": "<b>"}))


class TestQueueControlsModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(CONTROLS_PROBE, str(QUEUE_CONTROLS), json.dumps(CONTROLS))

    def test_the_strategy_cards_mark_the_active_and_the_staged_one_and_the_line_names_custom(self):
        self.assertEqual(self.data["strategies"][:3], [["balanced", False, False], ["throughput", True, False], ["fair", False, True]])
        self.assertEqual(self.data["line"], "Strategy Custom (from Throughput) · own: load_limits.band_high")
        self.assertTrue(self.data["unknown"].startswith("Strategy unknown"))

    def test_each_value_names_its_source_and_a_policy_value_its_bounds(self):
        self.assertEqual(self.data["origins"], ["own", "strategy throughput", "1 to 1440", None])

    def test_a_profile_shows_its_sentence_ring_and_a_draft_names_its_problem(self):
        self.assertEqual(self.data["sentence"], "Keeps its rank, reserves nothing and starts within the band; others start beside it within the band.")
        self.assertEqual(self.data["stroke"][0], {"stroke": "#888888", "stroke-width": "1", "stroke-dasharray": "1 4"})
        self.assertEqual(self.data["stroke"][1], {"stroke": "#888888", "stroke-width": "4"})
        self.assertEqual([row[:2] for row in self.data["profiles"]], [["absolute", True], ["Background", False]])
        problems = self.data["problems"]
        self.assertIsNone(problems[0])
        self.assertTrue(all(problems[1:]), problems)
        self.assertEqual(self.data["argv"][1][-2:], ["--rename", "Quiet"])
        self.assertEqual(self.data["argv"][1][3], "Background")

    def test_a_draft_wearing_another_profiles_colour_and_line_style_is_refused_and_its_own_look_is_kept(self):
        clash, own, other_style = self.data["clashes"]
        self.assertIn("Background already wears a dotted #888888 ring", clash)
        self.assertEqual((own, other_style), (None, None))

    def test_the_ladder_has_twelve_steps_locks_the_guards_and_drags_only_soft_steps(self):
        self.assertEqual(len(self.data["steps"]), 12)
        self.assertEqual([locked for _, locked in self.data["steps"]], [True, True, True, *[False] * 7, True, True])
        self.assertEqual(self.data["dragged"], "jump,move,agent,hotfix,profile,rank,order")
        self.assertEqual(self.data["off"], "jump,move,agent,hotfix:off,profile,rank,order")
        self.assertTrue(self.data["locked"])
        self.assertEqual(self.data["reset"], "jump,move,hotfix,profile,rank,agent,order")

    def test_the_preview_follows_the_dragged_ladder_before_the_save(self):
        self.assertEqual(self.data["preview"], [["a", "b"], ["b", "a"]])

    def test_the_pause_mark_names_the_minutes_and_an_end_and_the_menu_defaults_are_off(self):
        self.assertEqual(self.data["pause"][0], "⏸ 10 min")
        self.assertTrue(self.data["pause"][1])
        self.assertIsNone(self.data["pause"][2])
        self.assertEqual(self.data["pause"][3], "⏸ ?")
        self.assertEqual(self.data["settings"], [{"who": 1, "start_now": 0, "light": 0, "card_rows": 0}, {"who": 3, "start_now": 0, "light": 1, "card_rows": 0}])
        self.assertEqual(self.data["argvs"], [["pause"], ["pause", "--for", "2"], ["resume"]])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestWhyPicker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(WHY_PROBE, str(HUB / "templates"), json.dumps(CONTROLS))

    def test_picking_a_job_marks_exactly_its_deciding_step_as_the_current_rung_and_shows_its_trace(self):
        self.assertEqual(self.data["hotfix"], {"marked": [["hotfix", "step"]], "current": 1, "trace": "hotfix first · then fifo"})

    def test_picking_a_job_a_guard_holds_marks_the_locked_guards_rung(self):
        self.assertEqual(self.data["guards"]["marked"], [["guards", "step"]])

    def test_negative_control_a_job_without_a_ladder_step_or_no_pick_marks_no_rung(self):
        self.assertEqual((self.data["untraced"]["marked"], self.data["untraced"]["current"], self.data["untraced"]["trace"]), ([], 0, "fifo"))
        self.assertEqual((self.data["none"]["marked"], self.data["none"]["trace"]), ([], None))
