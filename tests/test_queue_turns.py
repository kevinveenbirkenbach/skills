from __future__ import annotations

import itertools
import os
import select
import signal
import subprocess
import sys
import time
import unittest
import unittest.mock
from collections import Counter
from collections.abc import Callable

import _queue_counted
import _stay_until
from _linux_only import fcntl, sched_getaffinity, sched_setaffinity
from kvb_org_queue import support as fixtures
from queue_support import CPU_SECONDS, Polls, cpu_seconds, stored_yet

CROWD = 30
POLL = 3.0
SAMPLE = 0.1
SLACK = 1.0
INTERVALS = 4
FOUR_CORES = unittest.skipIf(len(sched_getaffinity(0)) < 4, "the jobs of the test need three cores beside the one kept free")
STORE, TARGET = "queue.json", "limits-target.json"


class Crowd(fixtures.Commands, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.holds: list[subprocess.Popen] = []

    def join(self, line: str, stop: str) -> int:
        """Args:
            line: the folder below base the hold starts in, its line.
            stop: the file below base whose creation ends its command.

        Returns:
            The pid of the hold.
        """
        folder = self.base / line
        folder.mkdir(exist_ok=True)
        hold = subprocess.Popen(
            [sys.executable, _queue_counted.__file__, str(fixtures.QUEUE), str(self.base), str(POLL), "1,20",
             "hold", "--kind", "deploy", "--cpus", "1", "--task", "work/a", "--session", "s1", "--", sys.executable, _stay_until.__file__, str(self.base / stop)],
            cwd=folder, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(hold.wait)
        self.addCleanup(hold.kill)
        self.holds.append(hold)
        return hold.pid

    def join_pinned(self, line: str, stop: str, cores: list[int]) -> int:
        """Returns:
            join()'s pid, of a hold that may run on cores only, as one that
            a job on them starts.
        """
        whole = sched_getaffinity(0)
        sched_setaffinity(0, cores)
        try:
            return self.join(line, stop)
        finally:
            sched_setaffinity(0, whole)

    def crowd(self, lines: list[str]) -> list[int]:
        """Args:
            lines: join()'s line of each waiting hold, behind one that runs.

        Returns:
            Their pids in the order of the queue, once each had a pass.
        """
        self.join("runs", "end")
        self.reached(lambda: [e["status"] for e in self.entries()] == ["active"])
        for place, line in enumerate(lines, 2):
            self.join(line, "end-later")
            self.queued(place)
        self.reached(lambda: all(e.get("reason") for e in self.entries()[1:]))
        return [e["pid"] for e in self.entries()[1:]]

    def roomy(self) -> None:
        self.cfg["slot_limits"]["deploy"] = CROWD
        self.cfg["budget_percent"] = {"ram": 10, "cpu": 10}
        self.write_config()

    def resumed(self) -> float:
        self.assertEqual(self.run_queue("resume").returncode, 0)
        return time.time()

    def queued(self, size: int) -> None:
        self.reached(lambda: len(self.entries()) == size)

    def reached(self, condition: Callable[[], object]) -> None:
        self.wait_for(lambda: stored_yet(condition))

    def log(self, since: float) -> list[tuple[float, int, str]]:
        """Returns:
            The (epoch seconds, pid, what) that every hold evaluated or
            wrote after since.
        """
        rows = [line.split(" ", 2) for line in (self.base / _queue_counted.LOG).read_text(encoding="utf-8").splitlines()]
        return [(float(at), int(pid), what) for at, pid, what in rows if float(at) > since]

    def evaluators(self, since: float) -> list[int]:
        return [pid for _, pid, what in self.log(since) if what == _queue_counted.EVALUATED]

    def leader(self) -> int:
        """Returns:
            The pid of the hold that evaluates: the one that did so twice in
            a row, which a hold that just joined never does.
        """
        since = time.time()
        self.wait_for(lambda: len(self.evaluators(since)) >= 2 and len(set(self.evaluators(since)[-2:])) == 1)
        return self.evaluators(since)[-1]

    def granted(self) -> dict[int, float]:
        return {e["pid"]: e["granted"] for e in self.entries() if e["status"] == "active"}

    def stopped(self, pid: int) -> None:
        """Args:
            pid: the hold to stop, at a moment it does not have the lock of
                the queue, which a stopped process would keep.
        """
        self.addCleanup(os.kill, pid, signal.SIGCONT)
        with open(self.root / "queue.lock", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            os.kill(pid, signal.SIGSTOP)


class TestOneEvaluator(Crowd):
    def test_thirty_waiting_jobs_evaluate_and_write_once_per_interval(self) -> None:
        waiting = self.crowd([f"line-{n % 3}" for n in range(CROWD)])
        self.reached(lambda: set(waiting) <= set(self.evaluators(0)))
        time.sleep(POLL)
        since, used = time.time(), cpu_seconds(waiting)
        time.sleep(INTERVALS * POLL)
        counted, intervals = Counter(what for _, _, what in self.log(since)), (time.time() - since) / POLL
        self.assertLess((cpu_seconds(waiting) - used) / intervals, CPU_SECONDS)
        self.assertGreaterEqual(counted[_queue_counted.EVALUATED], INTERVALS / 2)
        for what in (_queue_counted.EVALUATED, STORE, TARGET):
            self.assertLessEqual(counted[what], 2 * intervals, counted)
        self.assertEqual([e["status"] for e in self.entries()], ["active", *["waiting"] * CROWD])
        self.assertLess(time.time() - min(e["polled"] for e in self.entries()[1:]), 3 * POLL)


class TestJoin(Crowd):
    def test_a_hold_stores_the_cores_it_may_run_on_before_its_first_pass(self) -> None:
        self.cfg["load_limits"]["sample_seconds"] = 60
        self.write_config()
        self.join_pinned("line", "end", [max(sched_getaffinity(0))])
        self.queued(1)
        [entry] = self.entries()
        self.assertNotIn("polled", entry)
        self.assertEqual(entry["affinity"], [max(sched_getaffinity(0))])


class TestTurn(Polls, fixtures.Commands, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.start_turns()
        self.enterContext(unittest.mock.patch.object(self.queue.watch, "core_busy", return_value={}))
        self.cores = self.queue.cores.online()

    def test_a_turn_is_decided_on_the_load_that_opened_it_until_that_is_old_or_a_grant_followed(self) -> None:
        now = time.time()
        sample = {"cpu": 1.0, "mem": 20.0, "busy": {"0": 3.0, "1": 4.0}, "at": now}
        read = {**sample, "busy": {0: 3.0, 1: 4.0}}
        cases = [("young", sample, now - 60, read), ("old", {**sample, "at": now - 30}, now - 60, None), ("before a grant", sample, now + 1, None),
                 ("without its time", {key: sample[key] for key in ("cpu", "mem", "busy")}, None, None), ("without a load", {"at": now, "busy": {}}, None, None),
                 ("a core without a number", {**sample, "busy": {"x": 3.0}}, None, None), ("a share that is none", {**sample, "busy": {"0": None}}, None, None),
                 ("a time that is none", {**sample, "at": "now"}, None, None), ("a time past every clock", {**sample, "at": 10**400}, None, None), ("a grant that is none", sample, "now", None)]
        for name, kept, granted, taken in cases:
            with self.subTest(name):
                self.keep({"seq": 1, "entries": [self.stored(1, "waiting", affinity=self.cores)], "granted_at": granted, "sample": kept,
                           "evaluated": {"at": now, "turn": "deploy-1", "since": now, "tried": [], "order": ["deploy-1"]}})
                share = self.queue.Share("deploy-1")
                share.new, share.rung = False, True
                self.assertIsNone(share.followed(20))
                self.assertEqual(share.sample, taken)
                share.close()

    def left(self, *entries: dict, **evaluated: object) -> None:
        """Args:
            entries: what the store holds beside deploy-2, for which a pass
                of another hold left a reason just now.
            evaluated: what that pass left in place of the usual fields.
        """
        now = time.time()
        self.keep({"seq": 2, "entries": [*entries, self.stored(2, "waiting", lock=self.tag, reason="waits", affinity=self.cores)],
                   "evaluated": {"at": now, "turn": None, "since": now, "tried": [], "order": ["deploy-1", "deploy-2"], **evaluated}})

    def places(self, count: int, percent: int) -> None:
        self.cfg["slot_limits"]["deploy"], self.cfg["budget_percent"] = count, {"ram": percent, "cpu": percent}
        self.write_config()

    def bell(self) -> int:
        """Returns:
            The open bell of deploy-2.
        """
        return self.enterContext(self.queue.belled(self.tag, -1))

    def test_only_a_hold_that_can_show_it_lives_and_that_the_last_pass_saw_follows(self) -> None:
        self.left(self.stored(1, "waiting"))
        leader, follower = self.queue.Share("deploy-1"), self.queue.Share("deploy-2")
        self.addCleanup(leader.release)
        leader.followed(1)
        follower.new = False
        self.assertIsNone(follower.followed(1))
        self.bell()
        self.assertEqual(follower.followed(1), (2, "waits"))
        self.keep({**self.store(), "entries": [{**entry, "reason": None} for entry in self.store()["entries"]]})
        self.assertIsNone(follower.followed(1))
        self.left(self.stored(1, "waiting"), order=["deploy-1"])
        self.assertIsNone(follower.followed(1))

    def test_a_hold_whose_cores_changed_while_it_waited_evaluates_itself_and_stores_them(self) -> None:
        self.left(self.stored(1, "active", workdir="/w2"))
        self.bell()
        leader, follower = self.queue.Share("deploy-1"), self.queue.Share("deploy-2")
        self.addCleanup(leader.release)
        leader.followed(1)
        follower.new = False
        self.assertEqual(follower.followed(1), (2, "waits"))
        wider = [*self.cores, 999]
        with unittest.mock.patch.object(self.queue.cores, "online", return_value=wider):
            self.assertIsNone(follower.followed(1))
            self.queue.polled(self.queue.config(), "deploy-2", set(), None)
            self.assertEqual(self.store()["entries"][1]["affinity"], wider)
            self.assertIsNotNone(follower.followed(1))

    def test_after_a_pause_of_the_machine_one_hold_takes_the_lease_and_not_each(self) -> None:
        long_ago, lease = time.time() - 3600, self.root / "queue-evaluate.lock"
        self.left(self.stored(1, "waiting"), at=long_ago)
        self.bell()
        leader, followers = self.queue.Share("deploy-1"), [self.queue.Share("deploy-2") for _ in range(4)]
        for share in (leader, *followers):
            self.addCleanup(share.release)
            share.new = share is leader
        leader.followed(1)
        os.utime(lease, (long_ago, long_ago))
        self.assertEqual([share.followed(1) for share in followers[:3]], [None, (2, "waits"), (2, "waits")])
        os.utime(lease, (long_ago, long_ago))
        self.assertIsNone(followers[3].followed(1))

    def test_a_lease_whose_hold_is_gone_is_taken_at_the_next_poll_and_not_once_the_last_pass_is_old(self) -> None:
        self.left(self.stored(1, "waiting"))
        self.bell()
        leader, follower = self.queue.Share("deploy-1"), self.queue.Share("deploy-2")
        self.addCleanup(follower.release)
        leader.followed(1)
        follower.new = False
        self.assertEqual(follower.followed(1), (2, "waits"))
        leader.release()
        self.assertIsNone(follower.followed(1))
        self.assertFalse(leader.leads())

    @FOUR_CORES
    def test_a_pass_wakes_the_hold_whose_turn_it_is(self) -> None:
        self.places(3, 10)
        bell, caught, rung = self.bell(), [], []

        def pause(_wake: int, _spent: float) -> None:
            rung.extend(select.select([bell], [], [], 0)[0])
            caught.append(signal.SIGTERM)

        self.keep({"seq": 3, "entries": [self.stored(1, "active"), self.stored(2, "waiting", workdir="/w1"), self.stored(3, "waiting", lock=self.tag)]})
        with fixtures.everywhere(self.queue, "pause", side_effect=pause):
            self.queue.wait(self.queue.config(), "deploy-2", self.queue.Listening(caught, -1))
        self.assertEqual((self.store()["evaluated"]["turn"], rung), ("deploy-3", [bell]))

    def test_a_leader_that_leaves_wakes_the_next_one_which_keeps_the_times_of_the_passes(self) -> None:
        self.left(self.stored(1, "waiting"), at=time.time() - self.queue.POLL_SECONDS / 2)
        bell = self.bell()
        leader, follower = self.queue.Share("deploy-1"), self.queue.Share("deploy-2")
        self.addCleanup(follower.release)
        leader.followed(1)
        follower.new = False
        self.assertEqual(select.select([bell], [], [], 0)[0], [])
        leader.close()
        self.assertEqual(select.select([bell], [], [], 0)[0], [bell])
        follower.rung = True
        self.assertEqual(follower.followed(1), (2, "waits"))
        self.assertAlmostEqual(follower.spent(1), self.queue.POLL_SECONDS / 2 + 1, delta=1)

    def test_what_no_pass_wrote_is_never_followed_and_the_next_pass_replaces_it(self) -> None:
        self.bell()
        for odd in ({"since": None, "turn": "deploy-1"}, {"tried": [{}]}, {"order": [["deploy-2"], "deploy-2"]}, {"turn": 7}, {"at": "now"}, {"at": 10**400}, {"since": 10**400}):
            with self.subTest(odd):
                self.left(self.stored(1, "active"), **odd)
                share = self.queue.Share("deploy-2")
                share.new, share.rung = False, True
                self.assertIsNone(share.followed(1))
                share.release()
                self.queue.polled(self.queue.config(), "deploy-2", set(), None)
                self.assertEqual(self.store()["evaluated"]["tried"], ["deploy-2"], self.store()["entries"][1].get("reason"))

    @unittest.skipIf(len(sched_getaffinity(0)) < 4, "two of the cores have to be a share that fits beside the running job")
    def test_a_job_is_judged_by_the_cores_its_own_hold_may_use_now(self) -> None:
        self.places(3, 10)
        sleeper = subprocess.Popen(["sleep", "60"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        self.keep({"seq": 3, "entries": [self.stored(1, "active", cores=self.cores[-1:]), self.stored(2, "waiting", workdir="/w1"),
                                         self.stored(3, "waiting", cpus=2, pid=sleeper.pid, pid_start=self.queue.identity(sleeper.pid))]})
        for cores, turn in ((self.cores[-1:], None), (self.cores, "deploy-3")):
            with self.subTest(cores=cores):
                sched_setaffinity(sleeper.pid, cores)
                self.queue.polled(self.queue.config(), "deploy-2", set(), None)
                self.assertEqual(self.store()["evaluated"]["turn"], turn, self.store()["entries"][2].get("reason"))

    @FOUR_CORES
    def test_a_waiting_hold_that_may_use_one_core_only_keeps_no_other_from_a_free_place(self) -> None:
        self.places(3, 1)
        ran = self.stored(1, "active", cores=self.cores[:1], granted=time.time() - 400, **{self.queue.FROZEN: {"ram": 1.0, "cpu": 25.0}})
        narrow = self.stored(2, "waiting", workdir="/w2", cpus=1, lock=self.tag, pid=None, pid_start=None, affinity=self.cores[:1])
        self.keep({"seq": 3, "entries": [ran, narrow, self.stored(3, "waiting", workdir="/w3", cpus=1)]})
        self.queue.polled(self.queue.config(), "deploy-3", set(), None)
        self.assertEqual([e["status"] for e in self.store()["entries"]], ["active", "waiting", "active"], self.store()["entries"][2].get("reason"))

    @FOUR_CORES
    def test_a_pinned_evaluator_judges_a_hold_it_cannot_see_by_what_that_hold_stored(self) -> None:
        self.places(3, 10)
        pin = max(self.cores)
        self.addCleanup(os.sched_setaffinity, 0, self.cores)
        sched_setaffinity(0, {pin})
        unseen = {"no pid is known": (None, None), "another process has its pid": (os.getppid(), "1")}
        for (name, (pid, start)), cpus in itertools.product(unseen.items(), (None, 2)):
            for stored, turn in (({"affinity": self.cores}, "deploy-3"), ({}, "deploy-3"), ({"affinity": [pin]}, None)):
                with self.subTest(name, cpus=cpus, stored=stored), self.queue.holding() as (tag, _):
                    entry = self.stored(3, "waiting", cpus=cpus, lock=tag, pid=pid, pid_start=start, **stored)
                    self.keep({"seq": 3, "entries": [self.stored(1, "active", cores=[pin]), self.stored(2, "waiting", workdir="/w1"), entry]})
                    self.queue.polled(self.queue.config(), "deploy-2", set(), None)
                    self.assertEqual(self.store()["evaluated"]["turn"], turn, self.store()["entries"][2].get("reason"))

    def test_cores_of_an_odd_shape_count_as_none_stored(self) -> None:
        for odd in ([], ["x"], [0, None], "01", 7):
            with self.subTest(odd):
                self.assertEqual(self.queue.seen_by(self.stored(3, "waiting", pid=None, affinity=odd)), sorted(self.queue.watch.core_times()))

    def test_a_broken_entry_of_another_hold_ends_no_follower(self) -> None:
        for broken in ({"kind": "deploy"}, None, 7):
            with self.subTest(broken=broken):
                self.left(broken)
                share = self.queue.Share("deploy-2")
                share.new, share.rung = False, True
                share.followed(1)
                share.close()

    def test_a_turn_not_taken_goes_on_after_one_interval_however_many_passes_there_are(self) -> None:
        now, turns = time.time(), []
        own, *others = [self.stored(n, "waiting") for n in (9, 1, 2)]
        view = {"entries": [own, *others]}
        for step in range(3):
            own["polled"] = now + step * self.queue.POLL_SECONDS / 2
            self.queue.publish(view, own, {e["id"]: None for e in view["entries"]}, lambda *_: None)
            turns.append(view["evaluated"]["turn"])
        self.assertEqual(turns, ["deploy-1", "deploy-1", "deploy-2"])

    def test_a_turn_from_before_the_clock_went_back_goes_on(self) -> None:
        now, turns = time.time(), []
        own, *others = [self.stored(n, "waiting") for n in (9, 1, 2)]
        view = {"entries": [own, *others]}
        for polled in (now, now - 3600):
            own["polled"] = polled
            self.queue.publish(view, own, {e["id"]: None for e in view["entries"]}, lambda *_: None)
            turns.append(view["evaluated"]["turn"])
        self.assertEqual(turns, ["deploy-1", "deploy-2"])

    def test_a_council_that_takes_no_lease_leaves_every_hold_its_own_pass(self) -> None:
        self.keep({"seq": 1, "entries": [self.stored(1, "waiting")]})
        (self.root / "queue-evaluate.lock").symlink_to(self.base / "elsewhere")
        first, second = (self.queue.Share("deploy-1") for _ in range(2))
        self.assertEqual([share.followed(1) for share in (first, second, first, second)], [None] * 4)
        self.assertFalse((self.base / "elsewhere").exists())


class TestTakeover(Crowd):
    def test_a_killed_evaluator_is_replaced_within_one_interval(self) -> None:
        waiting = self.crowd(["line"] * 6)
        first = self.leader()
        os.kill(first, signal.SIGKILL)
        killed = time.time()
        self.wait_for(lambda: self.evaluators(killed))
        self.assertLess(self.log(killed)[0][0] - killed, POLL + SAMPLE + SLACK)
        self.reached(lambda: [e["pid"] for e in self.entries()[1:]] == [pid for pid in waiting if pid != first])

    def test_one_that_dies_in_the_middle_of_its_evaluation_stops_nobody(self) -> None:
        waiting = self.crowd(["line"] * 6)
        self.leader()
        (self.base / _queue_counted.DIES).touch()
        self.wait_for(lambda: not (self.base / _queue_counted.DIES).exists())
        died = time.time()
        self.wait_for(lambda: self.evaluators(died))
        self.assertLess(self.log(died)[0][0] - died, POLL + SAMPLE + SLACK)
        self.reached(lambda: len(self.entries()[1:]) == len(waiting) - 1)
        (self.base / "end").touch()
        self.reached(lambda: set(self.granted()) & set(waiting))

    def test_a_stopped_evaluator_is_replaced_and_follows_once_it_runs_again(self) -> None:
        self.crowd(["line"] * 6)
        first = self.leader()
        self.stopped(first)
        since = time.time()
        self.wait_for(lambda: len(self.evaluators(since)) >= 3)
        self.assertLess(self.log(since)[0][0] - since, 2.5 * POLL + SAMPLE + SLACK)
        [second] = set(self.evaluators(since))
        os.kill(first, signal.SIGCONT)
        time.sleep(POLL)
        again = time.time()
        self.wait_for(lambda: len(self.evaluators(again)) >= 3)
        self.assertEqual(set(self.evaluators(again)), {second})


class TestFreePlace(Crowd):
    def test_the_next_in_line_starts_within_one_interval_of_a_free_place(self) -> None:
        waiting = self.crowd(["line"] * 6)
        self.leader()
        ended = time.time()
        (self.base / "end").touch()
        self.reached(lambda: list(self.granted()) == waiting[:1])
        self.assertLess(self.granted()[waiting[0]] - ended, POLL + SAMPLE + SLACK)

    @FOUR_CORES
    def test_every_free_place_is_taken_at_once_and_not_one_per_interval(self) -> None:
        self.roomy()
        self.assertEqual(self.run_queue("pause").returncode, 0)
        for place in range(6):
            self.join(f"line-{place}", "end-later")
            self.queued(place + 1)
            time.sleep(POLL / 3)
        waiting = [e["pid"] for e in self.entries()]
        free = self.resumed()
        self.reached(lambda: len(self.granted()) == 3)
        times = self.granted()
        self.assertEqual(sorted(times), sorted(waiting[:3]))
        self.assertLess(min(times.values()) - free, POLL + SAMPLE + SLACK)
        self.assertLess(max(times.values()) - min(times.values()), POLL + SLACK)

    @FOUR_CORES
    def test_a_first_hold_pinned_to_one_core_keeps_no_other_from_a_free_place(self) -> None:
        self.roomy()
        self.join("runs", "end")
        self.reached(lambda: len(self.granted()) == 1)
        self.join_pinned("runs", "end-later", self.entries()[0]["cores"])
        self.reached(lambda: len(self.entries()) == 2 and self.entries()[1].get("reason"))
        self.assertEqual(self.run_queue("pause").returncode, 0)
        waiting = [self.join(line, "end-later") for line in ("line-1", "line-2")]
        self.reached(lambda: len([e for e in self.entries() if e.get("reason")]) == 3)
        free = self.resumed()
        self.reached(lambda: set(waiting) <= set(self.granted()))
        self.assertLess(max(self.granted().values()) - free, 2 * POLL + SLACK)

    @FOUR_CORES
    def test_a_stopped_hold_whose_turn_it_is_loses_it_to_the_next_after_one_interval(self) -> None:
        self.roomy()
        self.join("runs", "end")
        self.reached(lambda: len(self.granted()) == 1)
        self.assertEqual(self.run_queue("pause").returncode, 0)
        for place, line in enumerate(("runs", "line-1", "line-2"), 2):
            self.join(line, "end-later")
            self.queued(place)
        leader = self.leader()
        behind, stopped, after = [e["pid"] for e in self.entries()[1:]]
        self.assertEqual(leader, behind)
        self.stopped(stopped)
        free = self.resumed()
        self.reached(lambda: after in self.granted())
        taken = self.granted()[after]
        self.assertLessEqual(len([at for at, pid, what in self.log(free) if (pid, what) == (leader, _queue_counted.EVALUATED) and at < taken]), 2)


class TestSignsOfLife(Crowd):
    def test_a_stopped_follower_goes_silent_and_a_living_one_does_not(self) -> None:
        waiting = self.crowd(["line"] * 4)
        first = self.leader()
        stopped, *living = [pid for pid in waiting if pid != first]
        self.stopped(stopped)
        time.sleep(4 * POLL)
        ages = {e["pid"]: time.time() - e["polled"] for e in self.entries() if e["status"] == "waiting"}
        self.assertGreater(ages[stopped], 3 * POLL)
        self.assertTrue(all(ages[pid] < 3 * POLL for pid in living), ages)

    def test_no_bell_outlives_its_hold(self) -> None:
        waiting = self.crowd(["line"] * 3)
        bells = self.root / "holds"
        self.assertEqual(len(list(bells.glob("*.bell"))), 4)
        os.kill(waiting[1], signal.SIGKILL)
        self.wait_for(lambda: len(list(bells.glob("*.bell"))) == 3)
        for stop in ("end", "end-later"):
            (self.base / stop).touch()
        for hold in self.holds:
            hold.wait(timeout=60)
        self.assertEqual(list(bells.glob("*.bell")), [])


if __name__ == "__main__":
    unittest.main()
