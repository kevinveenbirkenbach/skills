from __future__ import annotations

import json
import os
import time
import unittest

from kvb_org_queue import support as fixtures

PRIORITY = fixtures.REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "priority.py"
BACKGROUND = {"name": "Background", "order": "keeps_rank", "admit": "queue", "others": "beside",
              "ring": {"colour": "#888888", "style": "dotted", "width": 1}}
ALONE = {"name": "Machine alone", "order": "leads", "admit": "past_band", "others": "alone",
         "ring": {"colour": "#cc0000", "style": "solid", "width": 3}}
PROFILE_BAND = {"low": {"ram": 70, "cpu": 100}, "high": {"ram": 90, "cpu": 100}}


def named(*extra: dict) -> dict[str, dict]:
    priority = fixtures._load(PRIORITY)
    return priority.by_name({"priority_profiles": list(extra)})


class TestProfiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.priority = fixtures._load(PRIORITY)

    def test_the_presets_are_present_after_a_reset_with_the_values_of_decision_11(self):
        edited = [{**self.priority.PRESETS[0], "ring": {"colour": "#000000", "style": "dotted", "width": 4}}, BACKGROUND]
        reset = self.priority.profiles_reset(edited)
        self.assertEqual([p["name"] for p in reset], ["absolute", "flexible", "Background"])
        absolute, flexible = reset[:2]
        self.assertEqual((absolute["order"], absolute["admit"], absolute["others"], absolute["ring"]["style"], absolute["ring"]["width"]),
                         ("leads", "past_band", "beside", "solid", 2))
        self.assertEqual((flexible["order"], flexible["admit"], flexible["others"], flexible["ring"]["style"]), ("leads", "reserve", "beside", "dashed"))
        self.assertEqual([p["name"] for p in self.priority.profiles({})], ["absolute", "flexible"])

    def test_a_profile_list_with_a_bad_knob_a_duplicate_or_the_name_normal_is_refused(self):
        self.assertIsNone(self.priority.profile_problem([BACKGROUND, ALONE]))
        cases = {
            "admit": [{**BACKGROUND, "admit": "override"}],
            "others": [{**BACKGROUND, "others": "wait"}],
            "twice": [BACKGROUND, BACKGROUND],
            "normal": [{**BACKGROUND, "name": "normal"}],
            "width": [{**BACKGROUND, "ring": {**BACKGROUND["ring"], "width": 5}}],
            "colour": [{**BACKGROUND, "ring": {**BACKGROUND["ring"], "colour": "grey"}}],
            "extra knob": [{**BACKGROUND, "slots": 2}],
        }
        for name, raw in cases.items():
            with self.subTest(case=name):
                self.assertIsNotNone(self.priority.profile_problem(raw))

    def test_the_sentence_follows_every_knob(self):
        self.assertEqual(self.priority.sentence(self.priority.PRESETS[0]),
                         "Leads the queue, starts past band and slots; others start beside it within the band.")
        self.assertEqual(self.priority.sentence(BACKGROUND),
                         "Keeps its rank, reserves nothing and starts within the band; others start beside it within the band.")
        self.assertEqual(self.priority.sentence(ALONE),
                         "Leads the queue, starts past band and slots; every job without a profile waits for it.")

    def test_a_rule_may_name_any_profile_and_ties_go_to_the_stricter_admission(self):
        knobs = named(BACKGROUND, ALONE)
        rules = [{"agent": "Skills", "mode": "Background"}, {"kind": "test", "mode": "Machine alone"}]
        self.assertIsNone(self.priority.problem(rules, self.priority.modes({"priority_profiles": [BACKGROUND, ALONE]})))
        self.assertIsNotNone(self.priority.problem(rules))
        entry = fixtures.job(1, name="Skills")
        self.assertEqual(self.priority.resolve(entry, rules, None, self.priority.strictness(knobs)), ("Machine alone", "kind=test"))

    def test_a_look_clash_names_the_other_profile_wearing_the_same_colour_and_line_style(self):
        listed = [*self.priority.PRESETS, BACKGROUND]
        twin = {**BACKGROUND, "name": "Twin", "ring": {**BACKGROUND["ring"], "width": 3}}
        self.assertEqual(self.priority.look_clash(listed, twin), "Background")
        self.assertIsNone(self.priority.look_clash(listed, {**twin, "ring": {**twin["ring"], "style": "solid"}}))
        self.assertIsNone(self.priority.look_clash(listed, {**BACKGROUND, "name": "Quiet"}, "Background"))
        self.assertIsNone(self.priority.look_clash(listed, BACKGROUND))

    def test_renaming_a_profile_renames_the_rules_naming_it(self):
        rules = [{"agent": "Skills", "mode": "Background"}, {"kind": "test", "mode": "absolute"}]
        self.assertEqual(self.priority.renamed_rules(rules, "Background", "Quiet"),
                         [{"agent": "Skills", "mode": "Quiet"}, {"kind": "test", "mode": "absolute"}])


class TestProfilePass(fixtures.Passes, unittest.TestCase):
    def test_presets_unchanged_grant_exactly_as_without_profiles(self):
        rules = [{"agent": "Skills", "mode": "absolute"}, {"agent": "Main", "mode": "flexible"}]
        entries = [fixtures.job(1, name="Skills", status="active", granted=fixtures.NOW - 60), fixtures.job(2, name="Main", task="work/b"),
                   fixtures.job(3, task="work/c")]
        shares = {"j1": {"ram": 30, "cpu": 10}, "j2": {"ram": 50, "cpu": 10}, "j3": {"ram": 5, "cpu": 5}}
        plain = self.run_pass(entries, rules=rules, band=PROFILE_BAND, footprints=shares)
        self.assertEqual(plain, self.run_pass(entries, rules=rules, band=PROFILE_BAND, footprints=shares, profiles=named()))

    def test_an_alone_profile_holds_every_job_without_a_profile_and_beside_holds_none(self):
        rules = [{"agent": "Stage", "mode": "Machine alone"}]
        running = fixtures.job(1, name="Stage", status="active", granted=fixtures.NOW - 60)
        other = fixtures.job(2, task="work/b")
        verdicts = self.decide([running, other], rules=rules, band=PROFILE_BAND, profiles=named(ALONE))
        self.assertEqual(verdicts["j2"], "waits behind Machine alone j1 (agent=Stage)")
        beside = [{**rules[0], "mode": "absolute"}]
        self.assertEqual(self.decide([running, other], rules=beside, band=PROFILE_BAND, profiles=named(ALONE)), {"j2": None})

    def test_a_queue_profile_reserves_nothing_and_keeps_its_rank(self):
        rules = [{"agent": "Bg", "mode": "Background"}]
        running = fixtures.job(1, status="active", granted=fixtures.NOW - 60)
        background = fixtures.job(2, name="Bg", task="work/c")
        later = fixtures.job(3, task="work/b")
        shares = {"j1": {"ram": 60, "cpu": 0}, "j2": {"ram": 40, "cpu": 0}, "j3": {"ram": 5, "cpu": 0}}
        verdicts = self.decide([running, background, later], rules=rules, band=PROFILE_BAND, footprints=shares, profiles=named(BACKGROUND))
        self.assertEqual(list(verdicts), ["j3", "j2"])
        self.assertTrue(verdicts["j2"].startswith("would reach"), verdicts)
        self.assertIsNone(verdicts["j3"])
        flexible = [{"agent": "Bg", "mode": "flexible"}]
        led = self.decide([running, background, later], rules=flexible, band=PROFILE_BAND, footprints=shares, profiles=named(BACKGROUND))
        self.assertEqual(next(iter(led)), "j2")

    def test_a_past_band_own_profile_starts_like_an_absolute_override(self):
        rules = [{"agent": "Stage", "mode": "Machine alone"}]
        running = fixtures.job(1, status="active", granted=fixtures.NOW - 60)
        urgent = fixtures.job(2, name="Stage", task="work/c")
        shares = {"j1": {"ram": 80, "cpu": 0}, "j2": {"ram": 30, "cpu": 0}}
        self.assertIsNone(self.decide([running, urgent], rules=rules, band=PROFILE_BAND, footprints=shares, profiles=named(ALONE))["j2"])


class TestProfileCommands(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue

    def stored(self) -> dict:
        return json.loads(self.config.read_text(encoding="utf-8"))

    def background(self, *extra: str) -> list[str]:
        return ["priority", "profile", "set", "Background", "--order", "keeps_rank", "--admit", "queue", "--others", "beside",
                "--colour", "#888888", "--style", "dotted", "--width", "1", *extra]

    def test_profile_set_rm_and_reset_round_trip_and_a_preset_never_goes(self):
        done = self.run_queue(*self.background())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Keeps its rank", done.stdout)
        self.assertEqual([p["name"] for p in self.stored()["priority_profiles"]], ["absolute", "flexible", "Background"])
        listed = json.loads(self.run_queue("priority", "profile", "list", "--json").stdout)
        self.assertEqual(listed[2]["sentence"], "Keeps its rank, reserves nothing and starts within the band; others start beside it within the band.")
        before = self.config.read_bytes()
        refused = self.run_queue("priority", "profile", "rm", "absolute")
        self.assertEqual(refused.returncode, 2)
        self.assertIn("presets reset, never go", refused.stderr)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertEqual(self.run_queue("priority", "profile", "rm", "Background").returncode, 0)
        self.assertEqual([p["name"] for p in self.stored()["priority_profiles"]], ["absolute", "flexible"])
        edited = ["priority", "profile", "set", "absolute", "--order", "keeps_rank", "--admit", "reserve", "--others", "alone",
                  "--colour", "#000000", "--style", "dashed", "--width", "4"]
        self.assertEqual(self.run_queue(*edited).returncode, 0)
        self.assertEqual(self.stored()["priority_profiles"][0]["admit"], "reserve")
        self.assertEqual(self.run_queue("priority", "profile", "reset").returncode, 0)
        self.assertEqual(self.stored()["priority_profiles"][0]["admit"], "past_band")

    def test_a_rule_and_start_now_take_an_own_profile_and_a_named_profile_cannot_go(self):
        self.assertEqual(self.run_queue(*self.background()).returncode, 0)
        done = self.run_queue("priority", "set", "--agent", "Skills", "--mode", "Background")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.run_queue("priority", "profile", "rm", "Background").returncode, 2)
        queue = fixtures._load(fixtures.QUEUE)
        me = os.getpid()
        self.write_store([{**fixtures.stored(1, "waiting", (me, queue.identity(me)), (None, None)), "polled": time.time(), "code": queue.CODE}])
        self.assertEqual(self.run_queue("override", "test-1", "--mode", "Background").returncode, 0)
        self.assertEqual(self.entries()[0]["override"]["mode"], "Background")
        self.assertEqual(self.run_queue("override", "test-1", "--mode", "urgent").returncode, 2)
        rows = json.loads(self.run_queue("list", "--json").stdout)
        self.assertEqual(rows[0]["priority"]["ring"], {"colour": "#888888", "style": "dotted", "width": 1})

    def test_a_profile_wearing_another_profiles_ring_is_refused_and_the_config_stays(self):
        self.assertEqual(self.run_queue(*self.background()).returncode, 0)
        before = self.config.read_bytes()
        twin = ["priority", "profile", "set", "Twin", "--order", "leads", "--admit", "reserve", "--others", "beside",
                "--colour", "#888888", "--style", "dotted", "--width", "3"]
        refused = self.run_queue(*twin)
        self.assertEqual(refused.returncode, 2)
        self.assertIn("Background already wears a dotted #888888 ring", refused.stderr)
        self.assertEqual(self.config.read_bytes(), before)

    def test_a_rename_moves_the_rules_along(self):
        self.assertEqual(self.run_queue(*self.background()).returncode, 0)
        self.assertEqual(self.run_queue("priority", "set", "--agent", "Skills", "--mode", "Background").returncode, 0)
        self.assertEqual(self.run_queue(*self.background("--rename", "Quiet")).returncode, 0)
        cfg = self.stored()
        self.assertEqual([p["name"] for p in cfg["priority_profiles"]], ["absolute", "flexible", "Quiet"])
        self.assertEqual(cfg["priority_rules"], [{"agent": "Skills", "mode": "Quiet"}])
