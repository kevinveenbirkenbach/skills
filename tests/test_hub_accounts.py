from __future__ import annotations

import copy
import datetime
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import hub_support
from hub_case import HubCase
from kvb_orchestrator import accounts, calibration, settings
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.viewstore import VIEW, upgraded, valid_view

HUB = hub_support.HUB
REPO = hub_support.REPO_ROOT
HOOK = REPO / "skills" / "kvb-org-organize" / "scripts" / "account.py"
SAMPLER = HUB / "client" / "resources.py"
MODULE = HUB / "templates" / "resources.js"
BAR = HUB / "templates" / "usagebar.js"
ACCOUNT = {
    "provider": "Anthropic", "email": "one@example.org", "reset": {"day": 4, "time": "18:30"},
    "resubscribe": "2026-12-01", "autorenew": True, "limit": 1000, "note": "team seat",
}
MOMENTS = r"""
const R = require(process.argv[1]);
const at = (text) => new Date(text).getTime();
const iso = (ms) => new Date(ms).toISOString();
const reset = {day: 0, time: "03:30"};
const entry = {total: 900, hours: [[at("2026-10-24T22:00:00Z") / 1000, 100], [at("2026-10-25T03:00:00Z") / 1000, 200], [at("2026-10-26T08:00:00Z") / 1000, 300]]};
console.log(JSON.stringify({
  before: iso(R.lastMoment(reset, at("2026-10-25T01:00:00Z"))),
  after: iso(R.lastMoment(reset, at("2026-10-25T04:00:00Z"))),
  next: iso(R.nextMoment(reset, at("2026-10-25T04:00:00Z"))),
  exact: iso(R.lastMoment(reset, at("2026-10-25T02:30:00Z"))),
  used: R.accountUsage(entry, reset, at("2026-10-26T09:00:00Z")),
  unassigned: R.accountUsage(entry, null, at("2026-10-26T09:00:00Z")),
}));
"""

COLOURS = r"""
const U = require(process.argv[1]);
const HOUR = 3600;
const LAST = Date.UTC(2026, 10, 23, 8, 0) / 1000;
const AT = LAST + 2 * HOUR;
const NOW = Date.UTC(2026, 10, 25, 12, 0);
const DAY = 86400000;
const entry = {total: 150, hours: [[LAST + HOUR, 100], [AT + HOUR, 50]]};
const recent = {total: 240, hours: [[NOW / 1000 - HOUR, 240]]};
console.log(JSON.stringify({
  stops: [-15, 0, 10, 30].map((d) => U.paceColor(d)),
  named: ["green", "yellow", "orange", "red"].map((name) => U.css(U.COLORS[name])),
  names: [-15, -6, 0, 4, 10, 17, 30].map(U.paceName),
  colors: U.COLORS,
  five: U.paceStop(5),
  hues: Array.from({length: 501}, (_, tenth) => U.paceStop(-15 + tenth / 10)[2]),
  pace: U.pace(42, 35),
  text: [U.paceText(42, 35), U.paceText(20, 35.4)],
  week: [U.weekShare(0, 7 * DAY, 3.5 * DAY), U.weekShare(0, 7 * DAY, 9 * DAY), U.weekShare(0, 7 * DAY, -DAY)],
  calibrated: U.usage(1000, entry, {share: 40, at: AT}, LAST * 1000),
  stale: U.usage(1000, entry, {share: 40, at: LAST - 60}, LAST * 1000),
  plain: U.usage(1000, entry, undefined, LAST * 1000),
  empty: U.usage(0, {total: 0, hours: []}, undefined, LAST * 1000),
  unlimited: U.usage(null, entry, {share: 40, at: AT}, LAST * 1000),
  bare: U.usage(null, entry, undefined, LAST * 1000),
  estimated: U.usage(2000, entry, {share: 40, at: AT}, LAST * 1000),
  full: U.forecast(1000, recent, 40, NOW, NOW + 5 * DAY),
  late: U.forecast(1000, recent, 40, NOW, NOW + 2 * DAY),
  idle: U.forecast(1000, {total: 0, hours: []}, 40, NOW, NOW + 2 * DAY),
  over: U.forecast(1000, {total: 0, hours: []}, 100, NOW, NOW + 2 * DAY),
  now: NOW, day: DAY,
}));
"""
STATE = HUB / "templates" / "accountstate.js"
STATES = r"""
const A = require(process.argv[1]);
const NOW = new Date(2026, 10, 25, 12, 0).getTime();
const DAY = 86400000;
const account = (email, resubscribe, autorenew) => ({id: email[0].repeat(16), provider: "Anthropic", email, reset: {day: 4, time: "18:30"}, resubscribe, autorenew, limit: 1000, note: "", created: "x"});
const row = (email, share, days, resubscribe = "", autorenew = true) => {
  const item = account(email, resubscribe, autorenew);
  return {account: item, state: A.state(item, share, NOW), next: NOW + days * DAY};
};
const rows = [
  row("late@example.org", 10, 1, "2026-11-24", false), row("full@example.org", 100, 1), row("soon@example.org", 30, 1), row("cur@example.org", 50, 5),
  row("edge@example.org", 98.9, 3, "2026-11-25", false), row("brim@example.org", 99, 2), row("renew@example.org", 20, 4, "2026-11-01", true), row("gone@example.org", 100, 0.5, "2026-10-01", false),
];
const emails = (list) => list.map((item) => item.account.email);
const back = rows.map((item) => (item.account.email === "late@example.org" ? row("late@example.org", 10, 1, "2027-01-15", false) : item));
const value = (item) => item.value;
const keyed = [{value: 3, n: "a"}, {value: null, n: "b"}, {value: 1, n: "c"}, {value: 3, n: "d"}, {value: undefined, n: "e"}];
console.log(JSON.stringify({
  states: Object.fromEntries(rows.map((item) => [item.account.email, item.state])),
  order: emails(A.order(rows, "cur@example.org")),
  reactivated: emails(A.order(back, "cur@example.org")),
  reasons: ["inactive", "exhausted", "active"].map((found) => A.reason(account("x@example.org", "2026-11-24", false), found, 99.4, "Thu 18:30")),
  cycle: [A.nextSort(null, "email"), A.nextSort({key: "email", dir: "asc"}, "email"), A.nextSort({key: "email", dir: "desc"}, "email"), A.nextSort({key: "email", dir: "desc"}, "next")],
  asc: A.sortRows(keyed, value, "asc").map((item) => item.n),
  desc: A.sortRows(keyed, value, "desc").map((item) => item.n),
  words: A.sortRows([{value: "b"}, {value: "a"}, {value: "c"}], value, "asc").map(value),
  single: A.withField(account("one@example.org", "2026-12-01", true), "note", "edited"),
  parsed: [["limit", ""], ["limit", " 12 "], ["limit", "1.5"], ["limit", "-3"], ["reset", {day: "2", time: "07:15"}], ["provider", "  Anthropic "], ["resubscribe", ""], ["autorenew", 1]].map(([field, raw]) => A.parseCell(field, raw)),
  same: [A.same({day: 1, time: "09:00"}, {day: 1, time: "09:00"}), A.same(null, 0)],
}));
"""


def node_probe(script: str, module: Path) -> dict:
    """Args:
        script: a node script that reads the module path as argv[1] and prints JSON.
        module: the template module to load, perhaps a mutated copy.

    Returns:
        The printed JSON, computed in Europe/Berlin.
    """
    done = subprocess.run(["node", "-e", script, str(module)], capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "TZ": "Europe/Berlin"})
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def mutated(case: unittest.TestCase, module: Path, before: str, after: str) -> Path:
    """Returns:
        A copy of the templates folder in a temporary directory whose module has before replaced by after once; a
        before the module lacks fails the test, so a negative control never passes vacuously.
    """
    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    copy_root = Path(folder.name)
    for path in module.parent.glob("*.js"):
        (copy_root / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    text = module.read_text(encoding="utf-8")
    case.assertIn(before, text)
    (copy_root / module.name).write_text(text.replace(before, after, 1), encoding="utf-8")
    return copy_root / module.name


def epoch(text: str) -> float:
    return datetime.datetime.fromisoformat(text).timestamp()


def in_berlin(case: unittest.TestCase) -> None:
    zone = mock.patch.dict(os.environ, {"TZ": "Europe/Berlin"})
    zone.start()
    case.addCleanup(time.tzset)
    case.addCleanup(zone.stop)
    time.tzset()


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestValidation(unittest.TestCase):
    def test_a_full_account_passes_and_every_bad_field_is_refused(self):
        self.assertEqual(accounts.valid_account(copy.deepcopy(ACCOUNT)), ACCOUNT)
        self.assertEqual(accounts.valid_account({**ACCOUNT, "limit": None, "resubscribe": ""})["limit"], None)
        bad = {
            "email": "not-an-address", "reset": {"day": 1, "time": "24:00"},
            "resubscribe": "2026-02-30", "autorenew": "yes", "limit": -1, "provider": "", "note": "x" * 201,
        }
        for key, value in bad.items():
            with self.subTest(key=key), self.assertRaises(ToolError):
                accounts.valid_account({**ACCOUNT, key: value})
        with self.assertRaises(ToolError):
            accounts.valid_account({**ACCOUNT, "extra": 1})

    def test_an_account_without_renewal_passes_and_one_still_sending_it_is_refused_as_unknown(self):
        self.assertNotIn("renewal", accounts.valid_account(copy.deepcopy(ACCOUNT)))
        with self.assertRaisesRegex(ToolError, "renewal"):
            accounts.valid_account({**ACCOUNT, "renewal": {"day": 1, "time": "09:00"}})

    def test_usage_sums_per_account_with_recent_hours_and_unmapped_rows_under_the_empty_key(self):
        now = 1_000_000.0
        rows = [
            {"t": now - 7200, "agent": "A", "model": "m", "input": 10, "output": 5, "cache_read": 0, "cache_write": 0, "account": "one@example.org"},
            {"t": now - 3600, "agent": "B", "model": "m", "input": 1, "output": 1, "cache_read": 1, "cache_write": 1, "account": "two@example.org"},
            {"t": now - 3600, "agent": "A", "model": "m", "input": 20, "output": 0, "cache_read": 0, "cache_write": 0, "account": "one@example.org"},
            {"t": now - 30 * 86400, "agent": "A", "model": "m", "input": 100, "output": 0, "cache_read": 0, "cache_write": 0, "account": "one@example.org", "width": 86400},
            {"t": now - 3600, "agent": "C", "model": "m", "input": 7, "output": 0, "cache_read": 0, "cache_write": 0},
        ]
        self.assertEqual(accounts.usage(rows, now), {
            "one@example.org": {"total": 135, "hours": [(int(now - 7200), 15), (int(now - 3600), 20)]},
            "two@example.org": {"total": 4, "hours": [(int(now - 3600), 4)]},
            "": {"total": 7, "hours": [(int(now - 3600), 7)]},
        })


class TestResetMath(unittest.TestCase):
    def test_the_weekly_reset_keeps_its_wall_clock_across_the_october_dst_change(self):
        done = subprocess.run(["node", "-e", MOMENTS, str(MODULE)], capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "TZ": "Europe/Berlin"})
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(done.stdout)
        self.assertEqual(found["before"], "2026-10-18T01:30:00.000Z")
        self.assertEqual(found["after"], "2026-10-25T02:30:00.000Z")
        self.assertEqual(found["exact"], "2026-10-25T02:30:00.000Z")
        self.assertEqual(found["next"], "2026-11-01T02:30:00.000Z")
        self.assertEqual(found["used"], {"since": 500, "today": 300, "total": 900})
        self.assertEqual(found["unassigned"], {"since": None, "today": 300, "total": 900})


class TestUsageBar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", COLOURS, str(BAR)], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.found = json.loads(done.stdout)

    def test_the_pace_colour_is_green_yellow_orange_and_red_at_its_stops_and_flows_between_them_without_steps(self):
        found = self.found
        self.assertEqual(found["stops"], found["named"])
        self.assertEqual(found["names"], ["green", "green", "yellow", "yellow", "orange", "orange", "red"])
        hues = {name: found["colors"][name][2] for name in ("green", "yellow", "orange", "red")}
        for name, (low, high) in {"green": (120, 160), "yellow": (85, 105), "orange": (45, 70), "red": (15, 35)}.items():
            with self.subTest(colour=name):
                self.assertTrue(low <= hues[name] <= high, hues[name])
        self.assertTrue(hues["orange"] < found["five"][2] < hues["yellow"], found["five"])
        steps = [before - after for before, after in zip(found["hues"], found["hues"][1:], strict=False)]
        self.assertTrue(all(0 <= step < 1 for step in steps), max(steps))
        self.assertTrue(any(step > 0 for step in steps))

    def test_the_pace_is_used_minus_the_elapsed_week_and_the_tooltip_names_both_and_the_difference(self):
        found = self.found
        self.assertEqual(found["pace"], 7)
        self.assertEqual(found["text"], ["used 42 %, week 35 %: 7 points ahead", "used 20 %, week 35 %: 15 points behind"])
        self.assertEqual(found["week"], [50, 100, 0])

    def test_the_share_is_the_calibration_plus_the_tokens_since_it_and_a_calibration_older_than_the_reset_counts_nothing(self):
        found = self.found
        self.assertEqual(found["calibrated"], {"share": 45, "used": 450, "calibrated": True})
        self.assertEqual(found["stale"], {"share": 15, "used": 150, "calibrated": False})
        self.assertEqual(found["plain"], found["stale"])
        self.assertEqual(found["empty"], {"share": 0, "used": 0, "calibrated": False})

    def test_without_a_limit_the_bar_holds_the_calibrated_share_and_an_estimate_counts_on(self):
        found = self.found
        self.assertEqual(found["unlimited"], {"share": 40, "used": None, "calibrated": True})
        self.assertEqual(found["bare"], {"share": 0, "used": None, "calibrated": False})
        self.assertEqual(found["estimated"], {"share": 42.5, "used": 850, "calibrated": True})

    def test_the_forecast_extends_the_rate_of_the_last_24_hours_to_the_reset_and_names_when_it_reaches_100(self):
        found = self.found
        now, day = found["now"], found["day"]
        self.assertAlmostEqual(found["full"]["share"], 160)
        self.assertAlmostEqual(found["full"]["full"], now + 2.5 * day, delta=1)
        self.assertAlmostEqual(found["late"]["share"], 88)
        self.assertIsNone(found["late"]["full"])
        self.assertEqual(found["idle"], {"share": 40, "full": None})
        self.assertEqual(found["over"], {"share": 100, "full": now})


class TestAccountState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node_probe(STATES, STATE)

    def test_the_state_is_inactive_after_a_passed_resubscribe_date_without_autorenew_else_exhausted_from_99_percent(self):
        self.assertEqual(self.found["states"], {
            "late@example.org": "inactive", "full@example.org": "exhausted", "soon@example.org": "active", "cur@example.org": "active",
            "edge@example.org": "active", "brim@example.org": "exhausted", "renew@example.org": "active", "gone@example.org": "inactive",
        })

    def test_the_tooltip_names_the_reason_of_each_state(self):
        inactive, exhausted, active = self.found["reasons"]
        self.assertTrue(inactive.startswith("Inactive: the resubscribe date 2026-11-24 has passed and autorenew is off"), inactive)
        self.assertTrue(exhausted.startswith("Exhausted: 99 % used, 99 % or more; active again at the next reset, Thu 18:30"), exhausted)
        self.assertTrue(active.startswith("Active: 99 % used, under 99 % until the next reset, Thu 18:30"), active)

    def test_the_default_order_is_current_then_active_then_exhausted_by_next_reset_then_inactive(self):
        self.assertEqual(self.found["order"], [
            "cur@example.org", "soon@example.org", "edge@example.org", "renew@example.org", "full@example.org", "brim@example.org", "gone@example.org", "late@example.org",
        ])

    def test_a_resubscribe_date_moved_into_the_future_makes_an_inactive_account_active_and_moves_it_up(self):
        self.assertEqual(self.found["reactivated"][:3], ["cur@example.org", "late@example.org", "soon@example.org"])
        self.assertEqual(self.found["reactivated"][-1], "gone@example.org")

    def test_a_column_head_sorts_ascending_then_descending_then_back_to_the_default_with_empty_values_last(self):
        self.assertEqual(self.found["cycle"], [{"key": "email", "dir": "asc"}, {"key": "email", "dir": "desc"}, None, {"key": "next", "dir": "asc"}])
        self.assertEqual(self.found["asc"], ["c", "a", "d", "b", "e"])
        self.assertEqual(self.found["desc"], ["a", "d", "c", "b", "e"])
        self.assertEqual(self.found["words"], ["a", "b", "c"])

    def test_a_cell_save_changes_only_its_field_and_parses_the_fitting_input(self):
        self.assertEqual(self.found["single"], {**ACCOUNT, "reset": {"day": 4, "time": "18:30"}, "note": "edited"})
        self.assertEqual(self.found["parsed"], [
            {"value": None}, {"value": 12}, {"error": "limit must be empty or a whole number of tokens"}, {"error": "limit must be empty or a whole number of tokens"},
            {"value": {"day": 2, "time": "07:15"}}, {"value": "Anthropic"}, {"value": ""}, {"value": True},
        ])
        self.assertEqual(self.found["same"], [True, False])

    def test_negative_control_a_threshold_off_by_one_point_or_a_dropped_current_group_breaks_the_probe(self):
        shifted = node_probe(STATES, mutated(self, STATE, "const EXHAUSTED = 99;", "const EXHAUSTED = 100;"))
        self.assertEqual(shifted["states"]["brim@example.org"], "active")
        self.assertNotEqual(shifted["states"], self.found["states"])
        flat = node_probe(STATES, mutated(self, STATE, "row.account.email === current ? -1 : ", "false ? -1 : "))
        self.assertNotEqual(flat["order"], self.found["order"])
        self.assertEqual(flat["order"][0], "soon@example.org")
        loose = node_probe(STATES, mutated(self, STATE, "end <= now", "end <= now - 86400000 * 365"))
        self.assertEqual(loose["states"]["late@example.org"], "active")


class TestCalibration(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / calibration.CALIBRATION

    def test_a_share_from_0_to_100_passes_and_anything_else_is_refused(self):
        for share in (0, 40.5, 100):
            with self.subTest(share=share):
                self.assertEqual(calibration.valid_share(json.dumps({"share": share}).encode()), float(share))
        for body in ({"share": -0.1}, {"share": 100.1}, {"share": True}, {"share": "40"}, {"share": None}, {}, {"share": 40, "at": 1}, [40]):
            with self.subTest(body=body), self.assertRaises(ToolError):
                calibration.valid_share(json.dumps(body).encode())
        with self.assertRaises(ToolError):
            calibration.valid_share(b"not json")

    def test_the_last_reset_keeps_its_wall_clock_across_the_october_dst_change_as_the_page_counts_it(self):
        in_berlin(self)
        reset = {"day": 0, "time": "03:30"}
        self.assertEqual(calibration.last_reset(reset, epoch("2026-10-25T01:00:00+00:00")), epoch("2026-10-18T01:30:00+00:00"))
        self.assertEqual(calibration.last_reset(reset, epoch("2026-10-25T04:00:00+00:00")), epoch("2026-10-25T02:30:00+00:00"))
        self.assertEqual(calibration.last_reset(reset, epoch("2026-10-25T02:30:00+00:00")), epoch("2026-10-25T02:30:00+00:00"))

    def test_a_calibration_holds_until_the_account_resets_or_goes_and_the_file_stays_0600(self):
        in_berlin(self)
        now = epoch("2026-11-25T10:00:00+00:00")
        soon = datetime.datetime.fromtimestamp(now + 3600)
        listed = [{"id": "a" * 16, "reset": {"day": soon.isoweekday() % 7, "time": soon.strftime("%H:%M")}}]
        store = calibration.Calibrations(self.file)
        self.assertEqual(store.put("a" * 16, 40.0, now + 0.7), {"share": 40.0, "at": int(now)})
        store.put("b" * 16, 10.0, now)
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)
        self.assertEqual(store.current(listed, now + 60), {"a" * 16: {"share": 40.0, "at": int(now)}})
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"a" * 16: {"share": 40.0, "at": int(now)}})
        self.assertEqual(calibration.Calibrations(self.file).current(listed, now + 60), {"a" * 16: {"share": 40.0, "at": int(now)}})
        self.assertEqual(store.current(listed, now + 7200), {})
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {})
        self.assertEqual(stat.S_IMODE(self.file.stat().st_mode), 0o600)

    def test_one_calibration_estimates_the_limit_from_the_tokens_since_the_reset(self):
        reset, hour = 1_000_000, 3600
        hours = [[reset - hour, 999], [reset, 300], [reset + hour, 100], [reset + 3 * hour, 50]]
        self.assertEqual(calibration.estimate({"share": 20.0, "at": reset + 2 * hour}, hours, reset), 2000)
        self.assertEqual(calibration.estimate({"share": 20.0, "at": reset + hour - 1}, hours, reset), 1500)
        self.assertIsNone(calibration.estimate({"share": 0.0, "at": reset + 2 * hour}, hours, reset))
        self.assertIsNone(calibration.estimate({"share": 20.0, "at": reset}, hours, reset))

    def test_with_no_tokens_at_the_first_calibration_the_second_estimates_from_the_tokens_between_both(self):
        reset, hour = 1_000_000, 3600
        hours = [[reset + 2 * hour, 600], [reset + 5 * hour, 50]]
        first = {"share": 10.0, "at": reset + hour}
        self.assertIsNone(calibration.estimate(first, hours, reset))
        second = {"share": 25.0, "at": reset + 4 * hour, "prior": first}
        self.assertEqual(calibration.estimate(second, hours, reset), 4000)
        self.assertIsNone(calibration.estimate({**second, "share": 10.0}, hours, reset))
        self.assertEqual(calibration.estimate({**second, "prior": {"share": 10.0, "at": reset - hour}}, hours, reset), 2400)
        counted = [[reset, 200], *hours]
        self.assertEqual(calibration.estimate(second, counted, reset), round(100 * 800 / 25))

    def test_a_new_calibration_keeps_the_one_it_replaces_as_its_prior_until_the_reset(self):
        in_berlin(self)
        now = epoch("2026-11-25T10:00:00+00:00")
        soon = datetime.datetime.fromtimestamp(now + 3 * 3600)
        listed = [{"id": "a" * 16, "reset": {"day": soon.isoweekday() % 7, "time": soon.strftime("%H:%M")}}]
        store = calibration.Calibrations(self.file)
        store.put("a" * 16, 10.0, now)
        self.assertEqual(store.put("a" * 16, 25.0, now + 3600), {"share": 25.0, "at": int(now) + 3600})
        expected = {"share": 25.0, "at": int(now) + 3600, "prior": {"share": 10.0, "at": int(now)}}
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"a" * 16: expected})
        self.assertEqual(calibration.Calibrations(self.file).current(listed, now + 7200), {"a" * 16: expected})

    def test_malformed_stored_entries_are_ignored_on_load(self):
        self.file.write_text(json.dumps({"a" * 16: {"share": 140, "at": 1}, "b" * 16: {"share": 5, "at": "x"}, "c" * 16: {"share": 5, "at": 1, "x": 1}, "d" * 16: {"share": 5, "at": 9},
            "e" * 16: {"share": 5, "at": 9, "prior": {"share": 1, "at": 10}}, "f" * 16: {"share": 5, "at": 9, "prior": {"share": 1}}, "0" * 16: {"share": 5, "at": 9, "prior": {"share": 1, "at": 4}}}), encoding="utf-8")
        self.assertEqual(calibration.Calibrations(self.file).items, {"d" * 16: {"share": 5, "at": 9}, "0" * 16: {"share": 5, "at": 9, "prior": {"share": 1, "at": 4}}})


class TestHook(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home, self.council = self.root / "home", self.root / "council"
        self.home.mkdir()
        profile = {"oauthAccount": {"emailAddress": "one@example.org", "accountUuid": "u-1", "organizationName": "Org"}, "projects": {"/x": {"history": ["secret"]}}}
        (self.home / ".claude.json").write_text(json.dumps(profile), encoding="utf-8")

    def hook(self, payload: dict) -> subprocess.CompletedProcess:
        env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "AGENTS_COUNCIL_ROOT": str(self.council)}
        return subprocess.run([sys.executable, str(HOOK), "hook"], input=json.dumps(payload), capture_output=True, text=True, timeout=60, check=False, env=env)

    def test_the_hook_writes_one_line_of_session_and_email_only_mode_0600_and_no_repeat(self):
        for payload in ({"session_id": "s1"}, {"session_id": "s1"}, {"session_id": "s2", "agent_id": "sub"}, {}):
            self.assertEqual(self.hook(payload).returncode, 0)
        path = self.council / accounts.SESSION_ACCOUNTS
        self.assertEqual(path.read_text(encoding="utf-8").splitlines(), ['{"session": "s1", "email": "one@example.org"}'])
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(accounts.mapping(path), {"s1": "one@example.org"})
        self.assertEqual(accounts.active(path), "one@example.org")

    def test_a_profile_without_the_field_writes_nothing(self):
        (self.home / ".claude.json").write_text(json.dumps({"oauthAccount": {}}), encoding="utf-8")
        self.assertEqual(self.hook({"session_id": "s1"}).returncode, 0)
        self.assertFalse((self.council / accounts.SESSION_ACCOUNTS).exists())


class TestSampler(unittest.TestCase):
    def test_token_rows_carry_the_account_of_their_session_and_merge_per_account(self):
        sampler = load(SAMPLER, "kvb_resources_sampler")
        sums: dict = {}
        sampler.add(sums, (3600, "A", "m", 3600, "one@example.org"), (1, 2, 0, 0))
        sampler.add(sums, (3600, "A", "m", 3600, ""), (5, 0, 0, 0))
        rows = sampler.token_rows(sums)
        self.assertEqual([(row["input"], row.get("account")) for row in rows], [(5, None), (1, "one@example.org")])
        merged = sampler.compact(rows + rows, 7200)
        self.assertEqual([(row["input"], row.get("account")) for row in merged], [(10, None), (2, "one@example.org")])
        with tempfile.TemporaryDirectory() as folder:
            council = Path(folder)
            (council / sampler.SESSION_ACCOUNTS).write_text('{"session": "s1", "email": "a@example.org"}\n{"session": "s1", "email": "b@example.org"}\nnot json\n', encoding="utf-8")
            self.assertEqual(sampler.session_accounts(council), {"s1": "b@example.org"})

    def test_an_agent_written_mapping_that_is_a_link_a_fifo_too_big_or_too_long_maps_nothing(self):
        sampler = load(SAMPLER, "kvb_resources_sampler")
        line = '{"session": "s1", "email": "a@example.org"}\n'
        with tempfile.TemporaryDirectory() as folder:
            council = Path(folder)
            path = council / sampler.SESSION_ACCOUNTS
            target = council / "target.jsonl"
            target.write_text(line, encoding="utf-8")
            path.symlink_to(target)
            self.assertEqual(sampler.session_accounts(council), {})
            path.unlink()
            os.mkfifo(path)
            self.assertEqual(sampler.session_accounts(council), {})
            path.unlink()
            path.write_text(line + " " * sampler.JSON_BYTES, encoding="utf-8")
            self.assertEqual(sampler.session_accounts(council), {})
            path.write_text(line + json.dumps({"session": "s2", "email": "x" * (sampler.EMAIL_CHARS + 1)}) + "\n", encoding="utf-8")
            self.assertEqual(sampler.session_accounts(council), {"s1": "a@example.org"})


class TestView(unittest.TestCase):
    def test_the_panels_list_replaces_the_combined_flag_of_older_documents(self):
        for combined, panels in ((True, ["combined", "accounts"]), (False, ["hardware", "tokens", "accounts"])):
            with self.subTest(combined=combined):
                old = copy.deepcopy(VIEW)
                old["resources"] = {key: value for key, value in old["resources"].items() if key != "panels"} | {"combined": combined}
                self.assertEqual(valid_view(upgraded(old))["resources"]["panels"], panels)


class TestAccountsApi(HubCase):
    def post(self, path: str, payload: object) -> tuple[int, bytes]:
        status, _, body = self.post_json(path, payload, self.guard(self.host))
        return status, body

    def test_add_edit_and_remove_keep_the_file_0600_outside_the_repo_and_refuse_bad_input(self):
        status, body = self.post("/api/accounts", {"id": "", "account": ACCOUNT})
        self.assertEqual(status, 200, body)
        added = json.loads(body)
        file = self.state / accounts.ACCOUNTS
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        status, body = self.post("/api/accounts", {"id": added["id"], "account": {**ACCOUNT, "limit": None}})
        self.assertEqual((status, json.loads(body)["limit"]), (200, None))
        for payload in ({"id": "", "account": {**ACCOUNT, "email": "x"}}, {"id": "", "account": {**ACCOUNT, "limit": -5}}, {"id": "zz", "account": ACCOUNT}, {"account": ACCOUNT}):
            with self.subTest(payload=str(payload)[:60]):
                self.assertEqual(self.post("/api/accounts", payload)[0], 400)
        self.assertEqual(self.post("/api/accounts", {"id": "0" * 16, "account": ACCOUNT})[0], 404)
        status, _, body = self.get("/api/accounts")
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertEqual(([row["email"] for row in view["accounts"]], view["active"], view["usage"]), (["one@example.org"], None, {}))
        self.assertEqual(self.post(f"/api/accounts/{added['id']}/delete", {})[0], 200)
        self.assertEqual(self.post(f"/api/accounts/{added['id']}/delete", {})[0], 404)
        view_file = self.state / "view.json"
        self.assertNotIn("example.org", view_file.read_text(encoding="utf-8") if view_file.exists() else "")
        self.assertFalse(str(file).startswith(str(REPO)))

    def test_a_single_cell_save_through_the_save_api_keeps_every_other_field(self):
        added = json.loads(self.post("/api/accounts", {"id": "", "account": ACCOUNT})[1])
        stored = json.loads(self.get("/api/accounts")[2])["accounts"][0]
        script = "const A = require(process.argv[1]); const [account, field, value] = JSON.parse(process.argv[2]); console.log(JSON.stringify(A.withField(account, field, value)));"
        changes = (("note", "edited"), ("limit", None), ("autorenew", False), ("reset", {"day": 2, "time": "07:15"}), ("resubscribe", ""))
        expected = dict(ACCOUNT)
        for field, value in changes:
            with self.subTest(field=field):
                done = subprocess.run(["node", "-e", script, str(STATE), json.dumps([stored, field, value])], capture_output=True, text=True, timeout=60, check=False)
                self.assertEqual(done.returncode, 0, done.stderr)
                status, body = self.post("/api/accounts", {"id": added["id"], "account": json.loads(done.stdout)})
                self.assertEqual(status, 200, body)
                expected[field] = value
                stored = json.loads(self.get("/api/accounts")[2])["accounts"][0]
                self.assertEqual({key: stored[key] for key in accounts.KEYS}, expected)
                self.assertEqual((stored["id"], stored["created"]), (added["id"], added["created"]))

    def test_negative_control_a_save_of_the_changed_field_alone_is_refused_and_changes_nothing(self):
        added = json.loads(self.post("/api/accounts", {"id": "", "account": ACCOUNT})[1])
        status, body = self.post("/api/accounts", {"id": added["id"], "account": {"note": "edited"}})
        self.assertEqual(status, 400, body)
        stored = json.loads(self.get("/api/accounts")[2])["accounts"][0]
        self.assertEqual({key: stored[key] for key in accounts.KEYS}, ACCOUNT)

    def test_an_account_stored_with_a_renewal_loses_it_on_read_and_the_next_write_stores_it_without(self):
        legacy = {"a" * 16: {**ACCOUNT, "renewal": {"day": 1, "time": "09:00"}, "id": "a" * 16, "created": "2026-11-01T00:00:00Z"}}
        file = self.state / accounts.ACCOUNTS
        file.write_text(json.dumps(legacy), encoding="utf-8")
        self.httpd.hub.accounts.ledger = accounts.AccountLedger(file)
        status, _, body = self.get("/api/accounts")
        self.assertEqual(status, 200, body)
        listed = json.loads(body)["accounts"]
        self.assertEqual([row["email"] for row in listed], ["one@example.org"])
        self.assertNotIn("renewal", listed[0])
        status, body = self.post("/api/accounts", {"id": "a" * 16, "account": {**ACCOUNT, "note": "edited"}})
        self.assertEqual(status, 200, body)
        self.assertNotIn("renewal", json.loads(body))
        self.assertNotIn("renewal", json.loads(file.read_text(encoding="utf-8"))["a" * 16])

    def test_the_view_maps_usage_and_the_active_account_from_the_hook_and_the_sampler_rows(self):
        self.post("/api/accounts", {"id": "", "account": ACCOUNT})
        self.council.mkdir(parents=True, exist_ok=True)
        (self.council / accounts.SESSION_ACCOUNTS).write_text('{"session": "s1", "email": "one@example.org"}\n', encoding="utf-8")
        folder = self.kept / "resources"
        folder.mkdir(parents=True, exist_ok=True)
        hour = int(time.time() // 3600 * 3600)
        rows = [{"t": hour, "agent": "A", "model": "m", "input": 40, "output": 2, "cache_read": 0, "cache_write": 0, "account": "one@example.org"}, {"t": hour, "agent": "B", "model": "m", "input": 3, "output": 0, "cache_read": 0, "cache_write": 0}]
        (folder / "tokens.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        status, _, body = self.get("/api/accounts")
        self.assertEqual(status, 200, body)
        view = json.loads(body)
        self.assertEqual(view["active"], "one@example.org")
        self.assertEqual(view["usage"], {"one@example.org": {"total": 42, "hours": [[hour, 42]]}, "": {"total": 3, "hours": [[hour, 3]]}})

    def test_the_calibrate_route_stores_share_and_time_0600_refuses_bad_input_and_guards_like_the_other_account_routes(self):
        added = json.loads(self.post("/api/accounts", {"id": "", "account": ACCOUNT})[1])
        route = f"/api/accounts/{added['id']}/calibrate"
        before = int(time.time())
        status, body = self.post(route, {"share": 40})
        self.assertEqual(status, 200, body)
        stored = json.loads(body)
        self.assertEqual(stored["share"], 40.0)
        self.assertTrue(before <= stored["at"] <= time.time())
        file = self.state / calibration.CALIBRATION
        self.assertEqual(stat.S_IMODE(file.stat().st_mode), 0o600)
        self.assertEqual(json.loads(self.get("/api/accounts")[2])["calibrations"], {added["id"]: stored})
        for payload in ({"share": 100.5}, {"share": -1}, {"share": "40"}, {}, {"share": 40, "extra": 1}):
            with self.subTest(payload=payload):
                self.assertEqual(self.post(route, payload)[0], 400)
        self.assertEqual(self.post(f"/api/accounts/{'0' * 16}/calibrate", {"share": 40})[0], 404)
        self.assertEqual(self.post("/api/accounts/zz/calibrate", {"share": 40})[0], 404)
        self.assertEqual(self.post_json(route, {"share": 50}, {"Host": self.host, "X-Kvb-Orchestrator": "1"})[0], 403)
        self.assertEqual(self.post_json(route, {"share": 50}, {**self.guard(self.host), "Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.get(route)[0], 405)
        self.assertEqual(json.loads(self.get("/api/accounts")[2])["calibrations"], {added["id"]: stored})

    def test_the_payload_drops_a_calibration_older_than_the_last_reset_and_one_of_a_removed_account(self):
        added = json.loads(self.post("/api/accounts", {"id": "", "account": ACCOUNT})[1])
        other = json.loads(self.post("/api/accounts", {"id": "", "account": {**ACCOUNT, "email": "two@example.org"}})[1])
        hub = self.httpd.hub.accounts
        hub.calibrations.put(added["id"], 30.0, time.time() - 8 * 86400)
        self.assertEqual(self.post(f"/api/accounts/{other['id']}/calibrate", {"share": 12.5})[0], 200)
        calibrations = json.loads(self.get("/api/accounts")[2])["calibrations"]
        self.assertEqual(list(calibrations), [other["id"]])
        self.assertEqual(list(json.loads((self.state / calibration.CALIBRATION).read_text(encoding="utf-8"))), [other["id"]])
        self.assertEqual(self.post(f"/api/accounts/{other['id']}/delete", {})[0], 200)
        self.assertEqual(json.loads(self.get("/api/accounts")[2])["calibrations"], {})

    def test_the_payload_carries_the_estimated_limit_after_a_calibration_without_one_and_an_explicit_limit_wins(self):
        earlier = datetime.datetime.fromtimestamp(time.time() - 3 * 3600)
        reset = {"day": earlier.isoweekday() % 7, "time": earlier.strftime("%H:%M")}
        bare = json.loads(self.post("/api/accounts", {"id": "", "account": {**ACCOUNT, "reset": reset, "limit": None}})[1])
        capped = json.loads(self.post("/api/accounts", {"id": "", "account": {**ACCOUNT, "email": "two@example.org", "reset": reset}})[1])
        folder = self.kept / "resources"
        folder.mkdir(parents=True, exist_ok=True)
        hour = int((time.time() - 2 * 3600) // 3600 * 3600)
        rows = [{"t": hour, "agent": "A", "model": "m", "input": 500, "output": 0, "cache_read": 0, "cache_write": 0, "account": email} for email in ("one@example.org", "two@example.org")]
        (folder / "tokens.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        self.assertEqual(json.loads(self.get("/api/accounts")[2])["estimates"], {})
        for account in (bare, capped):
            self.assertEqual(self.post(f"/api/accounts/{account['id']}/calibrate", {"share": 25})[0], 200)
        view = json.loads(self.get("/api/accounts")[2])
        self.assertEqual(view["estimates"], {bare["id"]: 2000})
        self.assertEqual(set(view["calibrations"][bare["id"]]), {"share", "at"})

    def test_the_accounts_settings_pick_used_by_default_keep_the_chip_off_and_refuse_other_values(self):
        guard = self.guard(self.host)
        self.assertEqual(settings.SETTINGS["accounts"], {"show": "used", "chip": False, "view": "table", "span": "month"})
        status, _, body = self.post_json("/api/settings", {**settings.SETTINGS, "accounts": {"show": "remaining", "chip": True}}, guard)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["settings"]["accounts"], {"show": "remaining", "chip": True, "view": "table", "span": "month"})
        older = {key: value for key, value in settings.SETTINGS.items() if key != "accounts"}
        status, _, body = self.post_json("/api/settings", older, guard)
        self.assertEqual((status, json.loads(body)["settings"]["accounts"]), (200, {"show": "remaining", "chip": True, "view": "table", "span": "month"}))
        for bad in ({"show": "left", "chip": False}, {"show": "used", "chip": "yes"}, {"show": "used"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/settings", {**settings.SETTINGS, "accounts": bad}, guard)[0], 400)

    def test_the_table_or_calendar_pick_and_the_span_are_hub_settings_that_survive_a_reload_and_refuse_other_values(self):
        guard = self.guard(self.host)
        picked = {"show": "used", "chip": False, "view": "calendar", "span": "quarter"}
        status, _, body = self.post_json("/api/settings", {**settings.SETTINGS, "accounts": picked}, guard)
        self.assertEqual((status, json.loads(body)["settings"]["accounts"]), (200, picked), body)
        self.assertEqual(json.loads((self.state / "settings.json").read_text(encoding="utf-8"))["accounts"], picked)
        self.assertEqual(settings.Settings(self.state / "settings.json").get()["accounts"], picked)
        for bad in ({**picked, "view": "grid"}, {**picked, "span": "week"}, {**picked, "span": 3}, {**picked, "extra": 1}):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_json("/api/settings", {**settings.SETTINGS, "accounts": bad}, guard)[0], 400)
        stored = self.state / "older-settings.json"
        stored.write_text(json.dumps({**settings.SETTINGS, "accounts": {"show": "remaining", "chip": True}}), encoding="utf-8")
        self.assertEqual(settings.Settings(stored).get()["accounts"], {"show": "remaining", "chip": True, "view": "table", "span": "month"})

    def test_the_forecast_toggle_is_a_hub_setting_that_needs_no_passkey_and_survives_a_page_that_omits_it(self):
        guard = self.guard(self.host)
        status, _, body = self.post_json("/api/settings", {**settings.SETTINGS, "forecast": True}, guard)
        self.assertEqual(status, 200, body)
        self.assertTrue(json.loads(body)["settings"]["forecast"])
        older = {key: value for key, value in settings.SETTINGS.items() if key != "forecast"}
        status, _, body = self.post_json("/api/settings", older, guard)
        self.assertEqual(status, 200, body)
        self.assertTrue(json.loads(body)["settings"]["forecast"])
        self.assertEqual(self.post_json("/api/settings", {**settings.SETTINGS, "forecast": "yes"}, guard)[0], 400)
        self.assertTrue(json.loads((self.state / "settings.json").read_text(encoding="utf-8"))["forecast"])


if __name__ == "__main__":
    unittest.main()
