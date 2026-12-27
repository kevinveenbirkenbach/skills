"""The regulator that keeps a share of the processor free (requirement 448)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import subprocess
import tempfile
from pathlib import Path
from unittest import TestCase, main, mock

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "kvb-org-organize" / "cpu" / "cpureserve.py"
spec = importlib.util.spec_from_file_location("kvb_cpureserve", SCRIPT)
cpureserve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cpureserve)
EDITOR = "app-code-oss-1.scope"


def measured(rest: float, agents: dict[str, float]) -> tuple:
    """Args:
        rest: the cores everything but the agents uses.
        agents: the cores each group of agents uses.

    Returns:
        Two readings ten seconds apart.
    """
    return cpureserve.Reading(0.0, 0.0, dict.fromkeys(agents, 0.0)), cpureserve.Reading(10.0, 10 * (rest + sum(agents.values())), {unit: 10 * cores for unit, cores in agents.items()})


class TestShares(TestCase):
    def test_the_agents_get_what_the_rest_leaves_below_the_limit(self):
        for rest, allowed in ((0, 18), (6, 12), (13, 5), (19, 5)):
            with self.subTest(rest=rest):
                self.assertAlmostEqual(cpureserve.shares(*measured(rest, {EDITOR: 1}), 20, 90)[EDITOR], allowed)

    def test_a_busy_group_gets_what_an_idle_one_leaves_and_the_idle_one_can_start(self):
        found = cpureserve.shares(*measured(2, {EDITOR: 14, "agents.slice": 0}), 20, 90)
        self.assertAlmostEqual(found[EDITOR], 16)
        self.assertAlmostEqual(found["agents.slice"], 8)

    def test_a_group_that_wakes_up_gets_its_part_and_the_reserve_holds_again(self):
        for rest, part in ((2, 8), (13, 2.5)):
            with self.subTest(rest=rest), mock.patch.object(cpureserve, "quota", return_value=True):
                standing = {EDITOR: 2 * part, "agents.slice": part}
                for _ in range(4):
                    standing = cpureserve.turned(standing, cpureserve.shares(*measured(rest, standing), 20, 90))
                self.assertAlmostEqual(standing[EDITOR], part)
                self.assertAlmostEqual(standing["agents.slice"], part)

    def test_a_scope_that_just_started_counts_from_now_on(self):
        before, after = measured(2, {EDITOR: 4})
        self.assertAlmostEqual(cpureserve.shares(before._replace(agents={}), after, 20, 90)[EDITOR], 12)

    def test_the_machine_settles_below_the_limit_while_the_agents_want_more(self):
        rest, got, busy = 4.0, 20.0, []
        for turn in range(12):
            rest = 9.0 if turn > 5 else 4.0
            got = min(20.0, cpureserve.shares(*measured(rest, {EDITOR: got}), 20, 90)[EDITOR])
            busy.append(rest + got)
        self.assertEqual([round(one, 1) for one in busy], [18.0] * 12)


class TestQuota(TestCase):
    def test_a_little_more_waits_a_little_less_holds_and_an_ended_unit_is_forgotten(self):
        with mock.patch.object(cpureserve, "quota", return_value=True) as quota:
            standing = cpureserve.turned({EDITOR: 12.0, "gone.scope": 3.0}, {EDITOR: 12.3, "agents.slice": 5.0})
            self.assertEqual(standing, {EDITOR: 12.0, "agents.slice": 5.0})
            self.assertEqual(cpureserve.turned(standing, {EDITOR: 11.9, "agents.slice": 5.5}), {EDITOR: 11.9, "agents.slice": 5.5})
        self.assertEqual(quota.call_args_list, [mock.call("agents.slice", 5.0), mock.call(EDITOR, 11.9), mock.call("agents.slice", 5.5)])

    def test_a_new_level_holds_in_the_next_round_and_a_refused_file_is_named_once(self):
        readings = [measured(0, {EDITOR: 20})[1]._replace(at=10.0 * turn, busy=200.0 * turn, agents={EDITOR: 200.0 * turn}) for turn in range(5)]
        levels = [(90, None), (60, "refused"), (60, "refused"), (90, None)]
        out = io.StringIO()
        with (mock.patch.object(cpureserve, "reading", side_effect=readings), mock.patch.object(cpureserve, "upper", side_effect=levels), mock.patch.object(cpureserve.os, "cpu_count", return_value=20),
              mock.patch.object(cpureserve.time, "sleep", side_effect=[None, None, None, None, KeyboardInterrupt]), mock.patch.object(cpureserve, "quota", return_value=True) as quota,
              contextlib.redirect_stderr(out), self.assertRaises(KeyboardInterrupt)):
            cpureserve.run()
        self.assertEqual([round(call.args[1], 1) for call in quota.call_args_list], [18.0, 12.0, 18.0])
        self.assertEqual(out.getvalue().splitlines(), ["cpureserve: refused", "cpureserve: the limits file is valid again"])

    def test_a_quota_that_was_refused_is_tried_again(self):
        with mock.patch.object(cpureserve, "quota", return_value=False):
            self.assertEqual(cpureserve.turned({}, {EDITOR: 9.0}), {})

    def test_the_words_for_systemd(self):
        done = subprocess.CompletedProcess([], 0, "", "")
        with mock.patch.object(cpureserve.subprocess, "run", return_value=done) as run:
            self.assertTrue(cpureserve.quota(EDITOR, 12.34))
            self.assertTrue(cpureserve.quota(EDITOR, None))
        words = [call.args[0] for call in run.call_args_list]
        self.assertEqual(words[0], ["systemctl", "--user", "set-property", "--runtime", EDITOR, "CPUQuota=1234%"])
        self.assertEqual(words[1][-1], "CPUQuota=")

    def test_lift_tries_every_unit_and_says_when_one_failed(self):
        held = cpureserve.Reading(0.0, 0.0, {EDITOR: 1.0, "agents.slice": 1.0})
        with mock.patch.object(cpureserve, "reading", return_value=held), mock.patch.object(cpureserve, "quota", side_effect=[False, True]) as quota:
            self.assertEqual(cpureserve.lift(), 1)
        self.assertEqual(quota.call_count, 2)


class TestReading(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_idle_and_waiting_time_is_not_busy_and_only_agents_are_named(self):
        ticks = cpureserve.os.sysconf("SC_CLK_TCK")
        stat = self.root / "stat"
        stat.write_text(f"cpu  {3 * ticks} 0 {ticks} {50 * ticks} {5 * ticks} 0 0 0 {ticks} 0\ncpu0 1 1 1 1 1 1 1 1 1 1\n", encoding="utf-8")
        for place in (f"app.slice/{EDITOR}", "app.slice/app-gnome-code\\x2doss-2.scope", "app.slice/app-gnome-chromium-3.scope", "agents.slice"):
            folder = self.root / place
            folder.mkdir(parents=True)
            (folder / "cpu.stat").write_text("usage_usec 2500000\nuser_usec 1\n", encoding="utf-8")
        found = cpureserve.reading(stat, self.root)
        self.assertEqual(found.busy, 4)
        self.assertEqual(found.agents, {EDITOR: 2.5, "app-gnome-code\\x2doss-2.scope": 2.5, "agents.slice": 2.5})

    def test_the_limit_is_the_upper_level_of_the_controls(self):
        levels = {metric: {"lower": 10, "upper": 60, "stop": 80, "mayday": 90} for metric in cpureserve.limits.METRICS}
        self.assertEqual(cpureserve.upper(self.root), (cpureserve.WITHOUT_FILE, None))
        with mock.patch.object(cpureserve.watch, "load_config", return_value={"disk": "/"}):
            for disk in (levels["disk"], {level: {"value": free, "unit": "GB"} for level, free in (("lower", 4), ("upper", 3), ("stop", 2), ("mayday", 1))}):
                with self.subTest(disk=disk):
                    (self.root / "limits.json").write_text(json.dumps({**levels, "disk": disk}), encoding="utf-8")
                    self.assertEqual(cpureserve.upper(self.root), (60, None))
        (self.root / "limits.json").write_text("{}", encoding="utf-8")
        percent, why = cpureserve.upper(self.root)
        self.assertEqual(percent, cpureserve.WITHOUT_FILE)
        self.assertTrue(why)


if __name__ == "__main__":
    main()
