"""Exercise kvb-org-queue-cleanup: jobs whose hold lock no living process holds leave the queue after a pan-pan and a security, every other job stays."""

from __future__ import annotations

import os
import re
import time
import unittest
from pathlib import Path
from unittest import mock

from _cleanup_round_support import CLEANUP, WINDOW, FakeClock, QueueCleanupCase, _load

__all__ = ["FakeClock"]

SYSTEMD = CLEANUP.parents[1] / "systemd"
WORKER = "systemd kvb-org-queue-cleanup"


class TestQueueCleanup(QueueCleanupCase):
    def waited(self, phase: str) -> float:
        return sum(seconds for p, seconds in self.slept if p == phase)

    def install_unit(self) -> Path:
        unit = self.home / ".config" / "systemd" / "user" / "kvb-org-queue-cleanup.path"
        unit.parent.mkdir(parents=True)
        unit.write_text((SYSTEMD / "kvb-org-queue-cleanup.path").read_text(encoding="utf-8"), encoding="utf-8")
        return unit

    def test_a_vacant_or_stale_chair_deletes_nothing_and_sends_nothing(self):
        entries = [self.dead("waiting"), self.dead("active")]
        self.queue(*entries)
        for name, vacate in (("stale", lambda: self.chair("gone")), ("vacant", (self.root / "chair" / "claim.json").unlink)):
            with self.subTest(name):
                vacate()
                code, out = self.round()
                self.assertEqual(code, 0)
                self.ends(out, "; no one is accountable, nothing is deleted")
                self.assertEqual((self.entries(), self.rows()), (entries, []))

    def test_jobs_whose_hold_died_or_whose_lock_file_is_gone_leave_the_queue_after_a_pan_pan_and_a_security(self):
        waiting, active, gone, alive = self.dead("waiting"), self.dead("active"), self.entry("waiting"), self.held("active")
        self.queue(waiting, active, gone, alive)
        code, out = self.round()
        self.assertEqual((code, self.entries()), (0, [alive]))
        self.assertFalse((self.kept / "queue-stops.json").exists())
        self.assertEqual(
            [(row["class"], row["from"], row["to"]) for row in self.rows()],
            [("pan-pan", "queue-cleanup", []), ("security", "queue-cleanup", []), ("post", "queue-cleanup", ["Main"])],
        )
        pan_pan, security, post = (row["text"] for row in self.rows())
        self.assertRegex(
            pan_pan,
            r"^queue cleanup \d\d:\d\d, chair Main: no living process holds the lock of 3 queue jobs: test-1, test-2, test-3\. "
            r"A security at \d\d:\d\d names those still dead, deleted 15 min after it; nothing is signalled\. "
            r"1 held and 0 unclear jobs stay; ",
        )
        self.assertRegex(
            security,
            r"^queue cleanup \d\d:\d\d, chair Main: still no living lock holder, deleted at \d\d:\d\d: test-1, test-2, test-3; "
            r"held by a living process, not deleted: test-4\.$",
        )
        self.assertTrue(post.endswith(f": deleted 3; left the queue 0; python3 {CLEANUP} status lists the ids"), post)
        self.ends(out, ": deleted test-1, test-2, test-3; left the queue none")

    def test_the_round_removes_the_log_of_each_deleted_job_and_of_finished_jobs_past_the_window_only(self):
        dead, alive = {**self.dead("active"), "log": "test-1-1"}, {**self.held("active"), "log": "test-2-2"}
        self.queue(dead, alive)
        logs = self.root / "logs"
        logs.mkdir()
        for name in ("test-1-1", "test-2-2", "test-0-old", "test-0-new"):
            (logs / f"{name}.log").write_text("line\n", encoding="utf-8")
        stale = self.clock.wall - self.cleanup.queue.LOG_SECONDS - 60
        os.utime(logs / "test-0-old.log", (stale, stale))
        code, out = self.round()
        self.assertEqual((code, self.entries()), (0, [alive]))
        self.assertEqual(sorted(path.name for path in logs.iterdir()), ["test-0-new.log", "test-2-2.log"])
        self.assertIn("queue-cleanup: dropped 1 job logs", out)

    def test_a_job_that_dies_after_the_snapshot_waits_for_the_next_round_and_one_living_again_stays(self):
        revived, later = self.dead("waiting"), self.entry("active")
        hold = self.holder(self.lock_file(later))
        self.queue(revived, later)
        self.actions[("need", 0)] = lambda: (self.holder(self.lock_file(revived)), self.kill(hold))
        code, out = self.round()
        self.assertEqual((code, self.entries(), self.classes()), (0, [revived, later], ["pan-pan", "post"]))
        self.ends(out, ": deleted none; held by a living process, not deleted test-1; left the queue none")

    def test_a_job_alive_at_the_security_and_dead_again_at_the_end_is_not_deleted(self):
        flapping, other = self.dead("waiting"), self.dead("waiting")
        self.queue(flapping, other)
        holds = {}
        self.actions[("need", 0)] = lambda: holds.update(proc=self.holder(self.lock_file(flapping)))
        self.actions[("warn", 0)] = lambda: self.kill(holds["proc"])
        code, out = self.round()
        self.assertEqual((code, self.entries()), (0, [flapping]))
        self.assertRegex(self.rows()[1]["text"], r": still no living lock holder, deleted at \d\d:\d\d: test-2; held by a living process, not deleted: test-1\.$")
        self.ends(out, ": deleted test-2; not deleted, alive at the security test-1; left the queue none")

    def test_a_job_living_again_replaced_or_gone_by_the_delete_is_left_alone(self):
        revived, replaced, gone = self.dead("waiting"), self.dead("active"), self.dead("waiting")
        self.queue(revived, replaced, gone)
        swap = {**self.dead("active"), "id": replaced["id"]}

        def act() -> None:
            self.holder(self.lock_file(revived))
            self.queue(revived, swap)

        code, out, _ = self.at_the_close(act)
        self.assertEqual((code, self.entries()), (0, [revived, swap]))
        self.ends(out, ": deleted none; held by a living process, not deleted test-1; left the queue test-2, test-3")

    def test_an_entry_replaced_in_the_first_window_is_no_candidate_for_the_security(self):
        old = self.dead("waiting")
        self.queue(old)
        replaced = {**self.dead("waiting"), "id": old["id"]}
        self.actions[("need", 0)] = lambda: self.queue(replaced)
        code, out = self.round()
        self.assertEqual((code, self.entries(), self.classes()), (0, [replaced], ["pan-pan", "post"]))
        self.ends(out, ": deleted none; left the queue test-1")

    def test_a_dead_job_queued_after_the_snapshot_is_neither_named_nor_deleted(self):
        old, new = self.dead("waiting"), self.dead("waiting")
        self.queue(old)
        self.actions[("need", 0)] = lambda: self.queue(old, new)
        code, out = self.round()
        self.assertEqual((code, self.entries()), (0, [new]))
        self.ends(out, ": deleted test-1; left the queue none")
        self.assertNotIn("test-2", " ".join(row["text"] for row in self.rows()))

    def test_malformed_entries_stay_counted_and_block_no_round(self):
        job = self.dead("waiting")
        odd = [1, {"id": "x"}, {"seq": 2, "status": "waiting", "kind": "test", "lock": "2-2"},
               {"id": 5, "status": "waiting", "kind": "test", "lock": "3-3"}, {"id": "y", "status": "waiting", "lock": "4-4"},
               {"id": "z", "status": "waiting", "kind": "test"}, {**self.dead("waiting"), "status": "done"}]
        self.queue(job, *odd)
        code, out = self.round()
        self.assertEqual((code, self.entries()), (0, odd))
        self.ends(out, f": deleted {job['id']}; left the queue none")
        self.assertIn(" 0 held and 0 unclear jobs, 7 malformed entries stay; ", self.rows()[0]["text"])

    def test_the_alarms_stay_bounded_for_50_long_ids(self):
        ids = [f"test-nostack-{1000 + n}-" + "x" * 50 for n in range(50)]
        state = {"round": "12:00", "chair": "Main", "jobs": [{"id": i, "lock": f"{n}-{n}", "status": "waiting", "kind": "test"}
                 for n, i in enumerate(ids)], "held": ids, "unclear": ids, "malformed": 3, "deadline": time.time() + WINDOW,
                 "window": WINDOW, "delete": ids}
        for text in (self.cleanup.announcing.ask(self.cleanup.radio, state), self.cleanup.announcing.warn(self.cleanup.radio, state)):
            with self.subTest(text=text[:40]):
                self.assertLess(len(text), self.cleanup.radio.untrusted.LIMIT)
                self.assertIn(", +44 more", text)

    def test_each_window_lasts_its_length_on_both_clocks_from_its_own_alarm(self):
        cases = (
            ("wall ahead within the stall limit", {("need", 0): (100, 0)}, 900, 900),
            ("wall back", {("need", 0): (-600, 0)}, 1500, 900),
            ("monotonic ahead", {("need", 0): (0, 2000)}, 900, 900),
            ("monotonic ahead in the second window", {("warn", 0): (0, 2000)}, 900, 900),
        )
        for name, jumps, need, warn in cases:
            with self.subTest(name):
                self.slept.clear()
                self.jumps = jumps
                self.queue(self.dead("waiting"))
                self.assertEqual(self.round()[0], 0)
                self.assertGreaterEqual(self.waited("need"), need)
                self.assertGreaterEqual(self.waited("warn"), warn)
                self.assertEqual(self.entries(), [])

    def test_status_shows_the_phase_and_each_judged_job(self):
        self.queue(self.dead("waiting"), self.held("active"), {**self.dead("waiting"), "lock": "x"})
        shown = {}
        self.actions[("need", 1)] = lambda: shown.update(status=self.cli("status"))
        self.round()
        lines = shown["status"][1].splitlines()
        self.assertRegex(lines[0], r"^round \d\d:\d\d need until \d\d:\d\d$")
        self.assertEqual(lines[1:], ["test-1 waiting test delete", "test-2 held", "test-3 unclear"])
        code, out, _ = self.cli("status")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"^no open round; last: queue cleanup \d\d:\d\d: deleted test-1; left the queue none\n$")

    def test_the_round_lands_in_the_register_with_the_chair_accountable(self):
        self.queue(self.dead("waiting"))
        self.round()
        row = self.register()
        self.assertEqual(
            (row["status"], row["worker"], row["roles"], row["objective"]),
            ("done", WORKER, {"Main": "A", WORKER: "R"}, self.cleanup.OBJECTIVE),
        )
        self.assertTrue(row["description"].endswith(": deleted test-1; left the queue none"))

    def test_a_long_peer_set_chair_name_is_cut_to_a_name_in_the_stale_reason(self):
        job = self.dead("waiting")
        self.queue(job)
        self.actions[("warn", 0)] = lambda: self.chair("x" * 300)
        _, out = self.round()
        shown = out.split("the chair ", 1)[1].split(" is stale", 1)[0]
        self.assertLessEqual(len(shown), self.cleanup.radio.untrusted.NAME)

    def test_a_second_round_refuses_while_one_runs(self):
        self.queue(self.dead("waiting"))
        inner = {}
        self.actions[("need", 0)] = lambda: inner.update(need=self.round()[0])
        self.actions[("warn", 0)] = lambda: inner.update(warn=self.round()[0])
        self.round()
        self.assertEqual(inner, {"need": 3, "warn": 3})
        self.assertEqual(self.classes(), ["pan-pan", "security", "post"])

    def test_run_refuses_an_agent_session_a_short_window_and_a_read_only_host_state(self):
        self.queue(self.dead("waiting"))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "s1"}):
            inside = self.cli("run", "--window", "900")
        short = self.cli("run", "--window", "899")
        self.kept.chmod(0o500)
        self.addCleanup(self.kept.chmod, 0o700)
        sandboxed = self.cli("run", "--window", "900")
        self.assertEqual(inside, (2, "", "queue-cleanup: run starts from kvb-org-queue-cleanup.service, never in an agent session; agents use request\n"))
        self.assertEqual(short, (2, "", "queue-cleanup: --window must be at least 900 seconds\n"))
        self.assertEqual(sandboxed, (2, "", f"queue-cleanup: cannot write {self.kept}; run starts outside the sandbox only\n"))
        self.assertEqual(self.rows(), [])
        self.assertFalse((self.kept / "queue-cleanup.json").exists())

    def test_request_needs_the_path_unit_and_appends_in_place(self):
        request = self.root / "queue-cleanup.request"
        unit = self.home / ".config" / "systemd" / "user" / "kvb-org-queue-cleanup.path"
        self.assertEqual(self.cli("request"), (2, "", f"queue-cleanup: {unit} is missing, so no round would start; make install enables it\n"))
        self.assertFalse(request.exists())
        self.install_unit()
        code, out, _ = self.cli("request")
        self.assertEqual((code, out), (0, f"requested a queue-cleanup round through {request}\n"))
        inode = request.stat().st_ino
        self.cli("request")
        self.assertEqual((request.stat().st_ino, len(request.read_text(encoding="utf-8").splitlines())), (inode, 2))
        self.assertIn("PathModified=%S/agents-shared/queue-cleanup.request\n", unit.read_text(encoding="utf-8"))

    def test_agents_request_in_their_root_and_the_round_state_stays_host_only(self):
        with mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": ""}):
            cleanup = _load(CLEANUP)
        state = self.home / ".local" / "state"
        self.assertEqual((cleanup.REQUEST, cleanup.STATE), (state / "agents-shared" / "queue-cleanup.request", self.kept / "queue-cleanup.json"))

    def test_request_refuses_during_a_round_and_for_30_minutes_after_one(self):
        self.install_unit()
        now, clock = self.clock.wall, self.cleanup.radio.clock
        self.write_state({"round": "12:00", "start": now - 100, "beat": now, "phase": "closing"})
        self.assertEqual(self.cli("request"), (2, "", "queue-cleanup: round 12:00 runs; status shows it\n"))
        ended = now - 600
        self.write_state({"round": "12:00", "start": now - 2000, "beat": ended, "phase": "done", "end": ended})
        self.assertEqual(
            self.cli("request"),
            (2, "", f"queue-cleanup: the last round ended at {clock(ended)}; request again from {clock(ended + 1800)}\n"),
        )
        self.write_state({"round": "12:00", "start": now - 4000, "beat": now - 1800, "phase": "done", "end": now - 1800})
        self.assertEqual(self.cli("request")[0], 0)

    def test_the_service_outlasts_both_windows_and_every_poll(self):
        service = (SYSTEMD / "kvb-org-queue-cleanup.service").read_text(encoding="utf-8")
        window = int(re.search(r"^ExecStart=/usr/bin/python3 -I \S+/cleanup\.py run --window (\d+)$", service, re.MULTILINE)[1])
        self.assertEqual(window, WINDOW)
        budget = 2 * window + 4 * self.cleanup.POLL_SECONDS
        self.assertGreater(int(re.search(r"^TimeoutStartSec=(\d+)$", service, re.MULTILINE)[1]), budget)


if __name__ == "__main__":
    unittest.main()
