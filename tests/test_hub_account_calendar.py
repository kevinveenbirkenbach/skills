"""Exercise requirement 118: the accounts calendar's spans, weekly cycle segments, marks, colours and tooltips."""

from __future__ import annotations

import unittest

from hub_support import HUB
from test_hub_accounts import mutated, node_probe

CALENDAR = HUB / "templates" / "accountcalendar.js"
PROBE = r"""
const C = require(process.argv[1]);
const U = require(require("path").join(require("path").dirname(process.argv[1]), "usagebar.js"));
const local = (...parts) => new Date(...parts).getTime();
const NOW = local(2026, 10, 25, 12, 0);
const iso = (ms) => {
  const at = new Date(ms);
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, "0")}-${String(at.getDate()).padStart(2, "0")} ${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`;
};
const account = (resubscribe, autorenew) => ({id: "a".repeat(16), provider: "Anthropic", email: "one@example.org", reset: {day: 1, time: "09:00"}, resubscribe, autorenew, limit: 1000, note: ""});
const entry = {total: 840, hours: [[local(2026, 10, 20, 10) / 1000, 600], [local(2026, 10, 25, 10) / 1000, 240]]};
const box = C.frame("month", NOW);
const plain = (list) => list.map((segment) => ({from: iso(segment.from), to: iso(segment.to), start: iso(segment.start), kind: segment.kind, share: segment.share === null ? null : Math.round(segment.share * 10) / 10,
  paceName: segment.paceName, color: segment.color, partial: segment.partial}));
const ending = C.segments({account: account("2026-12-10", false), entry, limit: 1000, share: 40, rate: 24 / 86400}, box, NOW, false);
const renewing = C.segments({account: account("2026-12-10", true), entry, limit: 1000, share: 40, rate: 24 / 86400}, box, NOW, false);
const forecast = C.segments({account: account("2026-12-10", true), entry, limit: 1000, share: 40, rate: 24 / 86400}, box, NOW, true);
const unlimited = C.segments({account: account("", true), entry, limit: null, share: 40, rate: null}, box, NOW, true);
const current = ending[1];
const marks = (list) => list.map((mark) => [mark.kind, iso(mark.at)]);
console.log(JSON.stringify({
  frames: ["month", "quarter", "year"].map((span) => [iso(C.frame(span, NOW).from), iso(C.frame(span, NOW).to)]),
  ending: plain(ending), renewing: plain(renewing), forecast: plain(forecast), unlimited: plain(unlimited),
  currentExpected: {color: U.paceColor(U.pace(40, U.weekShare(local(2026, 10, 23, 9), local(2026, 10, 30, 9), NOW))), week: Math.round(current.week * 10) / 10},
  pastExpected: U.paceColor(60 - 100), futureExpected: U.paceColor(168 - 100),
  marksEnding: marks(C.marks(account("2026-12-10", false), box)),
  marksRenewing: marks(C.marks(account("2026-12-10", true), box)),
  marksPlain: marks(C.marks(account("", true), box)),
  places: [C.place(box, box.from), C.place(box, box.to), Math.round(C.place(box, NOW) * 10) / 10],
  texts: [ending[0], current, forecast[2], ending[2]].map((segment) => C.segmentText(segment, iso)),
  markText: C.markText("end", local(2026, 11, 11), iso),
  visible: C.visible([{account: {email: "a"}, state: "active"}, {account: {email: "b"}, state: "inactive"}, {account: {email: "c"}, state: "exhausted"}, {account: null, state: undefined}]).map((row) => row.account.email),
}));
"""


class TestAccountCalendar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = node_probe(PROBE, CALENDAR)

    def test_the_spans_show_one_three_and_twelve_months_from_a_week_ago_and_month_starts_the_list(self):
        self.assertEqual(self.found["frames"], [
            ["2026-11-18 00:00", "2026-12-18 00:00"], ["2026-11-18 00:00", "2027-02-18 00:00"], ["2026-11-18 00:00", "2027-11-18 00:00"],
        ])
        self.assertEqual(self.found["places"][:2], [0, 100])
        self.assertEqual(self.found["places"][2], round(100 * (7 * 24 + 12) / (30 * 24), 1))

    def test_each_weekly_cycle_is_a_segment_that_stops_at_the_end_without_autorenew_and_runs_on_with_it(self):
        ending = self.found["ending"]
        self.assertEqual([(row["start"], row["from"], row["to"], row["kind"]) for row in ending], [
            ("2026-11-16 09:00", "2026-11-18 00:00", "2026-11-23 09:00", "past"),
            ("2026-11-23 09:00", "2026-11-23 09:00", "2026-11-30 09:00", "current"),
            ("2026-11-30 09:00", "2026-11-30 09:00", "2026-12-07 09:00", "future"),
            ("2026-12-07 09:00", "2026-12-07 09:00", "2026-12-11 00:00", "future"),
        ])
        renewing = self.found["renewing"]
        self.assertEqual([row["start"] for row in renewing], ["2026-11-16 09:00", "2026-11-23 09:00", "2026-11-30 09:00", "2026-12-07 09:00", "2026-12-14 09:00"])
        self.assertEqual(renewing[-1]["to"], "2026-12-18 00:00")

    def test_the_marks_sit_at_every_reset_the_resubscribe_date_and_the_end_or_the_renewal(self):
        self.assertEqual(self.found["marksEnding"], [
            ["reset", "2026-11-23 09:00"], ["reset", "2026-11-30 09:00"], ["reset", "2026-12-07 09:00"], ["resubscribe", "2026-12-10 00:00"], ["end", "2026-12-11 00:00"],
        ])
        self.assertEqual(self.found["marksRenewing"], [
            ["reset", "2026-11-23 09:00"], ["reset", "2026-11-30 09:00"], ["reset", "2026-12-07 09:00"], ["resubscribe", "2026-12-10 00:00"], ["renew", "2026-12-11 00:00"],
            ["reset", "2026-12-14 09:00"],
        ])
        self.assertEqual([kind for kind, _ in self.found["marksPlain"]], ["reset"] * 4)

    def test_the_current_week_carries_the_pace_colour_past_weeks_their_use_and_future_weeks_stay_neutral_without_forecast(self):
        past, current, future, last = self.found["ending"]
        self.assertEqual((current["share"], current["color"]), (40, self.found["currentExpected"]["color"]))
        self.assertEqual((past["share"], past["color"], past["paceName"], past["partial"]), (60, self.found["pastExpected"], "green", True))
        for segment in (future, last):
            self.assertEqual((segment["share"], segment["color"], segment["paceName"]), (None, None, None))

    def test_with_auto_forecast_on_future_weeks_take_the_forecast_colour_and_without_a_forecast_they_stay_neutral(self):
        future = self.found["forecast"][2:]
        self.assertTrue(all(row["share"] == 168 and row["color"] == self.found["futureExpected"] and row["paceName"] == "red" for row in future), future)
        self.assertEqual(self.found["forecast"][1]["color"], self.found["currentExpected"]["color"])
        unlimited = self.found["unlimited"]
        self.assertEqual([row["color"] is None for row in unlimited], [True, False, True, True, True])

    def test_a_segment_tooltip_names_its_dates_the_used_share_and_the_pace(self):
        past, current, forecast, future = self.found["texts"]
        self.assertEqual(past, "2026-11-16 09:00 – 2026-11-23 09:00: used 60 % (counted from the 8 days of hours kept); pace 40 points under the full week")
        week = round(self.found["currentExpected"]["week"])
        self.assertEqual(current, f"2026-11-23 09:00 – 2026-11-30 09:00: this week; pace: used 40 %, week {week} %: {abs(40 - week)} points {'behind' if 40 < week else 'ahead'}")
        self.assertEqual(forecast, "2026-11-30 09:00 – 2026-12-07 09:00: forecast 168 % at the rate of the last 24 hours; pace 68 points over the full week")
        self.assertEqual(future, "2026-11-30 09:00 – 2026-12-07 09:00: ahead, no forecast; pace unknown")
        self.assertEqual(self.found["markText"], "⛔ Ends: autorenew is off, 2026-12-11 00:00")

    def test_inactive_accounts_and_the_unassigned_row_get_no_calendar_row(self):
        self.assertEqual(self.found["visible"], ["a", "c"])

    def test_negative_control_a_cycle_that_ignores_the_end_or_counts_the_current_week_as_past_breaks_the_probe(self):
        endless = node_probe(PROBE, mutated(self, CALENDAR, "const stop = end === null ? span.to : Math.min(span.to, end);", "const stop = span.to;"))
        self.assertNotEqual([row["to"] for row in endless["ending"]], [row["to"] for row in self.found["ending"]])
        self.assertEqual(len(endless["ending"]), 5)
        shifted = node_probe(PROBE, mutated(self, CALENDAR, 'const kind = next <= now ? "past"', 'const kind = start <= now ? "past"'))
        self.assertNotIn("current", [row["kind"] for row in shifted["ending"]])
        self.assertNotEqual(shifted["ending"][1]["color"], self.found["currentExpected"]["color"])
        hidden = node_probe(PROBE, mutated(self, CALENDAR, 'row.state !== "inactive"', "true"))
        self.assertEqual(hidden["visible"], ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
