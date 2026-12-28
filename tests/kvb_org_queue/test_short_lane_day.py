from __future__ import annotations

import contextlib
from unittest import TestCase, main, mock

from kvb_org_queue import _day as day
from kvb_org_queue import support as fixtures

SEED = 454
HOURS = 6
AFTER = 3
STREAM_SECONDS = 1200
EVERY_SECONDS = 20
LONG_AT = 30
RUN_SECONDS = 45
BUSY = {"ram": 30.0, "cpu": 72.0}


class Days(fixtures.Passes):
    def shut(self) -> contextlib.AbstractContextManager:
        """Returns:
            A block in which no command counts as short: the queue without
            its lane.
        """
        return fixtures.everywhere(self.queue, "small_ids", return_value=frozenset())

    def played(self, jobs: list[dict], hours: float, baseline: dict[str, float], cooling: day.Cooling | None = None) -> day.Day:
        with day.host(self.queue, day.history(jobs)) as learned:
            played = day.Day((self.queue, learned), jobs, baseline, cooling)
            played.run(hours)
        return played


class TestMixedDay(Days, TestCase):
    def test_short_jobs_wait_less_and_long_ones_no_longer_than_the_lane_may_cost_them(self):
        jobs = day.mixed_day(SEED, HOURS)
        after = self.played(jobs, HOURS + AFTER, day.BASELINE)
        with self.shut():
            before = self.played(jobs, HOURS + AFTER, day.BASELINE)
        (count, _, longest, late), (_, long_median, long_longest, _) = (day.summary(after.waited)[group] for group in (day.SHORT, day.LONG))
        (count_before, _, longest_before, late_before), (_, long_median_before, long_longest_before, _) = (day.summary(before.waited)[group] for group in (day.SHORT, day.LONG))
        self.assertEqual((count, after.most, before.most), (count_before, 2, 0))
        self.assertLess(late, late_before / 2)
        self.assertLess(longest, longest_before)
        bound = self.bound() / 60
        self.assertLessEqual(long_median, long_median_before + bound)
        self.assertLessEqual(long_longest, long_longest_before + bound)

    def bound(self) -> float:
        lane = self.queue.shortlane
        return lane.OPEN_SECONDS + lane.SECONDS + day.POLL + day.STEP


class TestNoStarvation(Days, TestCase):
    def stream(self) -> list[dict]:
        """Returns:
            A long job queued LONG_AT seconds into a stream that brings a
            short job of RUN_SECONDS every EVERY_SECONDS for STREAM_SECONDS,
            more than two places can run, one of them before the long job.
        """
        short = [day.job(2 * n, day.SHORT, "iteration", EVERY_SECONDS * n, (RUN_SECONDS, 0.5, 6)) for n in range(1, STREAM_SECONDS // EVERY_SECONDS)]
        return [*short, day.job(3, day.LONG, "docker", LONG_AT, (600, 20, 10))]

    def waited(self, cooling: day.Cooling | None = None) -> float:
        [waited] = self.played(self.stream(), STREAM_SECONDS / 3600, BUSY, cooling).waited[day.LONG]
        return waited

    def test_a_long_job_the_short_ones_keep_out_by_load_starts_within_one_short_run_and_two_polls(self):
        self.assertLessEqual(self.waited(), self.queue.shortlane.SECONDS + 2 * day.POLL)

    def test_a_long_job_they_keep_out_by_what_no_load_shows_starts_within_twelve_minutes(self):
        lane = self.queue.shortlane
        bound = lane.OPEN_SECONDS + lane.REST_SECONDS
        heat = ({day.LONG: "too hot"}, 30.0)
        self.assertLessEqual(self.waited(heat), bound)
        with mock.patch.object(lane, "resting", return_value=False):
            self.assertGreater(self.waited(heat), bound)

    def test_negative_control_a_lane_that_never_yields_starves_it_for_the_whole_stream(self):
        with fixtures.everywhere(self.queue, "kept_waiting", return_value=None), mock.patch.object(self.queue.shortlane, "resting", return_value=False):
            self.assertGreaterEqual(self.waited(), STREAM_SECONDS - LONG_AT)


if __name__ == "__main__":
    main()
