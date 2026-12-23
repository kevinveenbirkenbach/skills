from __future__ import annotations

import json
import os
import stat
import unittest

from kvb_org_queue import support as fixtures

PRIORITY = fixtures.REPO_ROOT / "skills" / "kvb-org-queue" / "scripts" / "priority.py"
BAND = {"low": {"ram": 70, "cpu": 100}, "high": {"ram": 90, "cpu": 100}}
SKILLS_ABSOLUTE = {"agent": "Skills", "mode": "absolute"}
MAIN_FLEXIBLE = {"agent": "Main", "mode": "flexible"}


def entry(seq: int, **fields: object) -> dict:
    return fixtures.job(seq, **fields)


class TestModeResolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.priority = fixtures._load(PRIORITY)
        cls.queue = fixtures._load(fixtures.QUEUE)

    def resolve(self, rules: list[dict], own: str | None = None, **fields: object) -> tuple[str, str | None]:
        return self.priority.resolve(entry(1, **fields), rules, own)

    def test_no_matching_rule_leaves_a_job_normal_without_a_rule(self):
        self.assertEqual(self.resolve([], name="Skills"), ("normal", None))
        self.assertEqual(self.resolve([{"agent": "Main", "mode": "absolute"}], name="Skills"), ("normal", None))

    def test_the_more_specific_rule_wins_and_a_subkind_counts_as_kind_plus_subkind(self):
        rules = [{"agent": "Skills", "mode": "flexible"}, {"kind": "test", "subkind": "e2e", "mode": "absolute"}]
        self.assertEqual(self.resolve(rules, name="Skills", subkind="test/e2e"), ("absolute", "kind=test/e2e"))
        self.assertEqual(self.resolve(rules, name="Skills", subkind="test/unit"), ("flexible", "agent=Skills"))
        both = [*rules, {"agent": "Skills", "kind": "test", "subkind": "e2e", "mode": "normal"}]
        self.assertEqual(self.resolve(both, name="Skills", subkind="test/e2e"), ("normal", "agent=Skills kind=test/e2e"))

    def test_equally_specific_rules_tie_to_the_strictest(self):
        rules = [{"agent": "Skills", "mode": "flexible"}, {"kind": "test", "mode": "absolute"}]
        self.assertEqual(self.resolve(rules, name="Skills"), ("absolute", "kind=test"))
        calm = [{"agent": "Skills", "mode": "normal"}, {"kind": "test", "mode": "flexible"}]
        self.assertEqual(self.resolve(calm, name="Skills"), ("flexible", "kind=test"))

    def test_the_jobs_own_mode_beats_every_rule(self):
        rules = [{"agent": "Skills", "mode": "flexible"}, {"kind": "test", "subkind": "e2e", "mode": "absolute"}]
        self.assertEqual(self.resolve(rules, "flexible", name="Skills", subkind="test/e2e"), ("flexible", "job"))
        self.assertEqual(self.resolve([], "absolute"), ("absolute", "job"))

    def test_an_override_record_without_mode_counts_as_absolute_and_one_with_mode_keeps_it(self):
        rules = [SKILLS_ABSOLUTE]
        self.assertEqual(self.queue.mode_of(entry(1, override={"ts": fixtures.NOW}), []), ("absolute", "job"))
        flexible = entry(1, name="Skills", override={"ts": fixtures.NOW, "mode": "flexible"})
        self.assertEqual(self.queue.mode_of(flexible, rules), ("flexible", "job"))
        self.assertEqual(self.queue.mode_of(entry(1, name="Skills"), rules), ("absolute", "agent=Skills"))

    def test_a_rule_without_a_matcher_or_with_a_bad_shape_is_a_config_problem(self):
        cases = {
            "no list": {"agent": "Skills", "mode": "absolute"},
            "no matcher": [{"mode": "absolute"}],
            "empty matcher": [{"agent": "", "mode": "absolute"}],
            "subkind alone": [{"subkind": "e2e", "mode": "absolute"}],
            "bad mode": [{"agent": "Skills", "mode": "urgent"}],
            "unknown key": [{"agent": "Skills", "mode": "absolute", "repo": "x"}],
            "twice": [{"agent": "Skills", "mode": "absolute"}, {"agent": "Skills", "mode": "normal"}],
        }
        for name, rules in cases.items():
            with self.subTest(case=name):
                self.assertIsNotNone(self.priority.problem(rules))
        self.assertIsNone(self.priority.problem([{"kind": "test", "subkind": "e2e", "mode": "normal"}, SKILLS_ABSOLUTE]))

    def test_upsert_replaces_the_rule_of_the_same_matchers_in_place_and_remove_drops_it(self):
        rules = [SKILLS_ABSOLUTE, {"kind": "test", "mode": "flexible"}]
        changed = self.priority.upserted(rules, {"agent": "Skills", "mode": "normal"})
        self.assertEqual(changed, [{"agent": "Skills", "mode": "normal"}, {"kind": "test", "mode": "flexible"}])
        self.assertEqual(self.priority.upserted(rules, MAIN_FLEXIBLE), [*rules, MAIN_FLEXIBLE])
        self.assertEqual(self.priority.removed(rules, {"kind": "test"}), ([SKILLS_ABSOLUTE], True))
        self.assertEqual(self.priority.removed(rules, {"kind": "deploy"}), (rules, False))


class TestMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.priority = fixtures._load(PRIORITY)

    def test_priority_agents_become_rules_skills_flexible_others_absolute_and_the_list_goes(self):
        ported = self.priority.migrated({"budget": 1, "priority_agents": ["Main", "Skills", "Main"]})
        self.assertEqual(ported, {"budget": 1, "priority_rules": [{"agent": "Main", "mode": "absolute"}, {"agent": "Skills", "mode": "flexible"}]})

    def test_an_existing_rule_of_the_agent_stays_and_a_config_without_the_list_is_untouched(self):
        kept = {"agent": "Main", "mode": "normal"}
        ported = self.priority.migrated({"priority_agents": ["Main"], "priority_rules": [kept]})
        self.assertEqual(ported, {"priority_rules": [kept]})
        plain = {"priority_rules": [kept]}
        self.assertIs(self.priority.migrated(plain), plain)


class TestPriorityPass(fixtures.Passes, unittest.TestCase):
    def pass_of(self, entries: list[dict], rules: list[dict], **overrides: object) -> tuple[dict, str | None, list[dict]]:
        return self.run_pass(entries, rules=rules, **overrides)

    def test_an_absolute_job_goes_first_but_not_alone_and_its_footprint_holds_the_band(self):
        running = entry(1, name="Skills", status="active", granted=fixtures.NOW - 3 * fixtures.HOUR)
        heavy, light = entry(2, task="work/b"), entry(3, kind="lint", task="work/c")
        roomy = {"j1": {"ram": 30, "cpu": 10}, "j2": {"ram": 20, "cpu": 10}, "j3": {"ram": 5, "cpu": 5}}
        verdicts = self.pass_of([running, heavy, light], [SKILLS_ABSOLUTE], light={"lint"}, band=BAND, footprints=roomy)[0]
        self.assertEqual(verdicts, {"j2": None, "j3": None})
        crowded = {**roomy, "j2": {"ram": 70, "cpu": 10}}
        verdicts = self.pass_of([running, heavy, light], [SKILLS_ABSOLUTE], light={"lint"}, band=BAND, footprints=crowded)[0]
        self.assertTrue(verdicts["j2"].startswith("would reach 100 % RAM"), verdicts["j2"])

    def test_a_flexible_job_starts_beside_an_absolute_one_within_the_band_only(self):
        running = entry(1, name="Skills", status="active", granted=fixtures.NOW - fixtures.HOUR)
        flexible = entry(2, name="Main", task="work/b")
        rules = [SKILLS_ABSOLUTE, MAIN_FLEXIBLE]
        roomy = {"j1": {"ram": 30, "cpu": 10}, "j2": {"ram": 30, "cpu": 10}}
        self.assertEqual(self.pass_of([running, flexible], rules, band=BAND, footprints=roomy)[0], {"j2": None})
        fat = {**roomy, "j2": {"ram": 70, "cpu": 10}}
        self.assertEqual(self.pass_of([running, flexible], rules, band=BAND, footprints=fat)[0], {"j2": "would reach 100 % RAM > 90 %"})

    def test_two_absolute_jobs_start_beside_each_other_while_the_band_has_room_for_both(self):
        first, second = entry(1, name="Skills"), entry(2, name="Skills", task="work/b")
        both = {"j1": {"ram": 30, "cpu": 10}, "j2": {"ram": 30, "cpu": 10}}
        self.assertEqual(self.pass_of([first, second], [SKILLS_ABSOLUTE], band=BAND, footprints=both)[0], {"j1": None, "j2": None})
        big = {"j1": {"ram": 50, "cpu": 10}, "j2": {"ram": 50, "cpu": 10}}
        verdicts = self.pass_of([first, second], [SKILLS_ABSOLUTE], band=BAND, footprints=big)[0]
        self.assertEqual(verdicts, {"j1": None, "j2": "override held by the band: would reach 100 % RAM > 90 %"})

    def test_a_flexible_job_leads_reserves_its_room_and_later_jobs_backfill_what_it_leaves(self):
        running = entry(9, status="active", workdir="/r", need_gb=50)
        flexible = entry(1, name="Main", task="work/c", need_gb=60)
        fits, late = entry(2, task="work/a", need_gb=0), entry(3, task="work/b", need_gb=0)
        waits = "60 GB fit once running jobs give back 50 GB of 100 GB free"
        shares = {"j9": {"ram": 20, "cpu": 10}, "j1": {"ram": 40, "cpu": 10}, "j2": {"ram": 20, "cpu": 10}, "j3": {"ram": 20, "cpu": 10}}
        rules = {"band": BAND, "footprints": shares}
        verdicts, _, order = self.pass_of([running, flexible, fits, late], [MAIN_FLEXIBLE], **rules)
        self.assertEqual([e["id"] for e in order], ["j1", "j2", "j3"])
        self.assertEqual(verdicts, {"j1": waits, "j2": None, "j3": "reserved for j1"})
        verdicts, _, order = self.pass_of([running, flexible, fits, late], [], **rules)
        self.assertEqual([e["id"] for e in order], ["j2", "j3", "j1"])
        self.assertEqual((verdicts["j2"], verdicts["j3"]), (None, None))

    def test_a_hotfix_still_goes_ahead_of_a_flexible_job(self):
        flexible, hotfix = entry(1, name="Main"), entry(2, task="work/b", hotfix="fix-1")
        order = self.pass_of([flexible, hotfix], [MAIN_FLEXIBLE])[2]
        self.assertEqual([e["id"] for e in order], ["j2", "j1"])

    def test_a_flexible_override_starts_within_the_band_and_an_absolute_one_skips_it(self):
        running = entry(9, status="active", workdir="/r")
        shares = {"j9": {"ram": 60, "cpu": 10}, "j1": {"ram": 40, "cpu": 10}}
        flexible = entry(1, task="work/c", override={"ts": fixtures.NOW - 30, "mode": "flexible"})
        held = self.pass_of([running, flexible], [], band=BAND, footprints=shares)[0]
        self.assertEqual(held, {"j1": "would reach 100 % RAM > 90 %"})
        absolute = {**flexible, "override": {"ts": fixtures.NOW - 30, "mode": "absolute"}}
        self.assertEqual(self.pass_of([running, absolute], [], band=BAND, footprints=shares)[0], {"j1": None})

    def test_with_every_rule_normal_the_order_and_verdicts_are_the_plain_rank_order(self):
        running = entry(9, status="active", workdir="/r")
        waiting = [entry(1, name="Skills", task="work/c"), entry(2, name="Main", task="work/b"), entry(3, task="work/a")]
        shares = {"j9": {"ram": 50, "cpu": 10}, **{e["id"]: {"ram": 20, "cpu": 10} for e in waiting}}
        normal = [{"agent": "Skills", "mode": "normal"}, {"agent": "Main", "mode": "normal"}, {"kind": "test", "mode": "normal"}]
        plain = self.pass_of([running, *waiting], [], band=BAND, footprints=shares)
        ruled = self.pass_of([running, *waiting], normal, band=BAND, footprints=shares)
        self.assertEqual([e["id"] for e in ruled[2]], ["j3", "j2", "j1"])
        self.assertEqual([e["id"] for e in ruled[2]], [e["id"] for e in plain[2]])
        self.assertEqual(list(ruled[0].items()), list(plain[0].items()))

    def test_absolute_skills_flexible_main_and_two_normal_jobs_grant_in_order_and_all_in_parallel(self):
        skills, main = entry(1, name="Skills", task="work/c"), entry(2, name="Main", task="work/c")
        first, second = entry(3, task="work/a"), entry(4, task="work/b")
        rules = [SKILLS_ABSOLUTE, MAIN_FLEXIBLE]
        shares = {e["id"]: {"ram": 15, "cpu": 10} for e in (skills, main, first, second)}
        verdicts = self.pass_of([skills, main, first, second], rules, band=BAND, footprints=shares)[0]
        self.assertEqual(list(verdicts.items()), [("j1", None), ("j2", None), ("j3", None), ("j4", None)])
        running = [{**e, "status": "active", "granted": fixtures.NOW} for e in (skills, main)]
        self.assertEqual(self.pass_of([*running, first, second], rules, band=BAND, footprints=shares)[0], {"j3": None, "j4": None})


class TestPriorityCommand(unittest.TestCase):
    setUp = fixtures.Commands.setUp
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue

    def stored_config(self) -> dict:
        return json.loads(self.config.read_text(encoding="utf-8"))

    def rules(self) -> list[dict]:
        listing = self.run_queue("priority", "list", "--json")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        return json.loads(listing.stdout)

    def test_set_upserts_list_prints_and_rm_drops_a_rule_keeping_the_file_mode(self):
        os.chmod(self.config, 0o640)
        steps = (
            ("set", "--agent", "Skills", "--mode", "flexible"),
            ("set", "--kind", "test", "--subkind", "e2e", "--mode", "absolute"),
            ("set", "--agent", "Skills", "--mode", "absolute"),
        )
        for args in steps:
            done = self.run_queue("priority", *args)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.rules(), [SKILLS_ABSOLUTE, {"kind": "test", "subkind": "e2e", "mode": "absolute"}])
        self.assertEqual(stat.S_IMODE(os.stat(self.config).st_mode), 0o640)
        self.assertEqual(self.stored_config()["budget_percent"], self.cfg["budget_percent"])
        self.assertEqual(self.run_queue("priority", "rm", "--kind", "test", "--subkind", "e2e").returncode, 0)
        self.assertEqual(self.rules(), [SKILLS_ABSOLUTE])
        self.assertEqual(self.run_queue("priority", "list").stdout, "agent=Skills\tabsolute\n")

    def test_a_rule_without_a_matcher_or_a_subkind_without_its_kind_exits_2_and_leaves_the_file(self):
        before = self.config.read_bytes()
        cases = {
            ("set", "--mode", "absolute"): "name at least one of --agent, --kind and --subkind",
            ("rm",): "name at least one of --agent, --kind and --subkind",
            ("set", "--subkind", "e2e", "--mode", "absolute"): "--subkind needs --kind",
        }
        for args, reason in cases.items():
            with self.subTest(args=args):
                done = self.run_queue("priority", *args)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn(reason, done.stderr)
                self.assertEqual(self.config.read_bytes(), before)

    def test_the_first_run_ports_priority_agents_into_rules_and_drops_the_list(self):
        self.cfg["priority_agents"] = ["Main", "Skills"]
        self.write_config()
        os.chmod(self.config, 0o600)
        self.assertEqual(self.rules(), [{"agent": "Main", "mode": "absolute"}, {"agent": "Skills", "mode": "flexible"}])
        written = self.stored_config()
        self.assertNotIn("priority_agents", written)
        self.assertEqual(written["priority_rules"], [{"agent": "Main", "mode": "absolute"}, {"agent": "Skills", "mode": "flexible"}])
        self.assertEqual(stat.S_IMODE(os.stat(self.config).st_mode), 0o600)

    def test_override_defaults_to_flexible_and_mode_absolute_keeps_its_place(self):
        me = os.getpid()
        self.write_store([fixtures.stored(1, "waiting", (me, None), (None, None)), fixtures.stored(2, "waiting", (me, None), (None, None))])
        self.assertEqual(self.run_queue("override", "test-1").returncode, 0)
        first = {e["id"]: e.get("override") for e in self.entries()}["test-1"]
        self.assertEqual(first["mode"], "flexible")
        self.assertEqual(self.run_queue("override", "test-1", "--mode", "absolute").returncode, 0)
        again = {e["id"]: e.get("override") for e in self.entries()}["test-1"]
        self.assertEqual(again, {**first, "mode": "absolute"})
        self.assertEqual(self.run_queue("override", "test-2", "--mode", "urgent").returncode, 2)

    def test_list_json_names_each_entrys_mode_and_deciding_rule(self):
        self.cfg["priority_rules"] = [{"agent": "s1", "mode": "absolute"}]
        self.write_config()
        me = os.getpid()
        mine = fixtures._load(fixtures.QUEUE).identity(me)
        self.write_store([
            {**fixtures.stored(1, "waiting", (me, mine), (None, None)), "override": {"ts": fixtures.NOW, "mode": "flexible"}},
            fixtures.stored(2, "waiting", (me, mine), (None, None)),
            {**fixtures.stored(3, "waiting", (me, mine), (None, None)), "name": "s3"},
        ])
        listing = self.run_queue("list", "--json")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        shown = {row["id"]: row["priority"] for row in json.loads(listing.stdout)}
        self.assertEqual(shown, {
            "test-1": {"mode": "flexible", "rule": "job", "ring": {"colour": "#3b82f6", "style": "dashed", "width": 2}},
            "test-2": {"mode": "absolute", "rule": "agent=s1", "ring": {"colour": "#d4a017", "style": "solid", "width": 2}},
            "test-3": {"mode": "normal", "rule": None},
        })


if __name__ == "__main__":
    unittest.main()
