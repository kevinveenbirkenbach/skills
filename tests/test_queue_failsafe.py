from __future__ import annotations

import argparse
import contextlib
import functools
import io
import json
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

from kvb_org_queue import support as fixtures
from queue_support import DEFECT, STOPPED, Polls, RealHolds

FAILED = "queue evaluation failed: TypeError: injected defect"
UNRANKED = f"{FAILED}; positions follow arrival, not the grant order"
GRANT = "queue evaluation failed: TypeError: grant"
STAY = "import os, sys, time\nwhile not os.path.exists(sys.argv[1]):\n    time.sleep(0.05)\n"


def drifting(*_args: object, **_kwargs: object) -> None:
    raise TypeError(f"entry seen at {time.monotonic_ns()}")


def unreadable(*_args: object, **_kwargs: object) -> None:
    json.loads("")


class TestEvaluationCrash(Polls, unittest.TestCase):
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.start_polls()
        self.cores = self.queue.granted_cores
        self.write_store([self.stored(n, "waiting") for n in (1, 2)])

    def test_two_waiting_holds_keep_their_entries_while_decide_raises_and_the_first_is_granted_once_it_stops(self):
        before = {e["id"]: (e["seq"], e["enqueued"]) for e in self.entries()}
        with fixtures.everywhere(self.queue, "decide", side_effect=TypeError("injected defect")):
            codes = [self.polled(entry_id, 3) for entry_id in ("deploy-1", "deploy-2")]
        self.assertEqual(codes, [STOPPED, STOPPED])
        self.assertEqual([(e["id"], e["status"], e["reason"]) for e in self.entries()], [("deploy-1", "waiting", FAILED), ("deploy-2", "waiting", FAILED)])
        self.assertNotIn("granted_at", self.store())
        self.assertEqual([words[:2] for sends, _ in self.sent for _, words in sends], [["send", "security"]])
        self.assertEqual([bool(logs) for _, logs in self.sent], [True, False, False, True, False, False])
        self.assertIsNone(self.polled("deploy-1", 1))
        self.assertEqual({e["id"]: (e["seq"], e["enqueued"], e["status"]) for e in self.entries()},
                         {"deploy-1": (*before["deploy-1"], "active"), "deploy-2": (*before["deploy-2"], "waiting")})

    def test_a_message_that_changes_every_poll_posts_once_and_a_refused_send_posts_again(self):
        with fixtures.everywhere(self.queue, "decide", side_effect=drifting):
            self.polled("deploy-1", 2)
            self.polled("deploy-2", 2)
            self.assertEqual(self.posts(), [True, False, False, False])
            self.sent.clear()
            with mock.patch.object(self.queue.failsafe, "key_of", side_effect=lambda error, root: "other"):
                self.refused = True
                self.polled("deploy-1", 2)
                self.refused = False
                self.polled("deploy-1", 2)
        self.assertEqual(self.posts(), [True, True, True, False])

    def flaky(self, period: int) -> Callable[..., tuple]:
        real, calls = self.queue.decide, []

        def decide(*args: object, **kwargs: object) -> tuple:
            calls.append(len(calls))
            if len(calls) % period == 1:
                raise TypeError("injected defect")
            return real(*args, **kwargs)

        return decide

    def test_a_fault_back_on_every_second_or_fourth_poll_posts_once(self):
        self.write_store([*self.entries(), self.stored(3, "active")])
        fresh = self.store()
        for period, polls in ((2, 6), (4, 9)):
            with self.subTest(period=period), fixtures.everywhere(self.queue, "decide", side_effect=self.flaky(period)):
                self.keep(fresh)
                self.sent.clear()
                self.assertEqual(self.polled("deploy-1", polls), STOPPED)
                self.assertEqual(self.posts(), [True, *[False] * (polls - 1)])

    def test_a_fault_back_within_a_day_of_its_last_sighting_stays_silent_and_one_back_after_a_quiet_day_posts_again(self):
        failsafe, error = self.queue.failsafe, TypeError("injected defect")
        day = failsafe.FORGET_SECONDS
        for times, posts in (([0.0, 0.6 * day, 1.5 * day, 2.4 * day], [True, False, False, False]), ([0.0, day - 1], [True, False]),
                             ([0.0, day], [True, True])):
            with self.subTest(times=times):
                data: dict = {}
                self.assertEqual([bool(failsafe.posted(data, error, "", self.queue.SKILLS, now)) for now in times], posts)

    def test_a_fault_a_hold_posted_stays_silent_for_every_other_hold_also_once_that_hold_is_gone(self):
        with fixtures.everywhere(self.queue, "decide", side_effect=TypeError("injected defect")):
            self.polled("deploy-1", 1)
            self.polled("deploy-2", 1)
            data = self.store()
            data["entries"] = [{**e, "pid_start": "gone"} if e["id"] == "deploy-1" else e for e in data["entries"]]
            self.keep(data)
            self.polled("deploy-2", 1)
        self.assertEqual(self.posts(), [True, False, False])

    def test_two_faults_through_one_library_line_post_once_each(self):
        self.write_store([*self.entries(), self.stored(3, "active")])
        for name in ("decide", "labelled", "decide"):
            with self.subTest(name=name), fixtures.everywhere(self.queue, name, side_effect=unreadable):
                self.assertEqual(self.polled("deploy-1", 1), STOPPED)
        self.assertEqual(self.posts(), [True, True, False])

    def test_a_register_read_that_exits_during_a_pass_keeps_both_holds_waiting_and_posts_once(self):
        (self.root / "rasci.json").write_text("{", encoding="utf-8")
        self.assertEqual([self.polled(entry_id, 1) for entry_id in ("deploy-1", "deploy-2")], [STOPPED, STOPPED])
        exited = "queue evaluation failed: SystemExit: 2"
        self.assertEqual([(e["id"], e["status"], e["reason"]) for e in self.entries()], [("deploy-1", "waiting", exited), ("deploy-2", "waiting", exited)])
        self.assertEqual(self.posts(), [True, False])

    def broken(self, cfg: dict, entries: list[dict], entry: dict, ahead: list[str], budget: tuple) -> tuple[list[int], str | None, int]:
        if entry["id"] == "deploy-1":
            raise TypeError("grant")
        return self.cores(cfg, entries, entry, ahead, budget)

    def test_a_grant_step_that_raises_fails_that_hold_and_no_other_pass_counts_it_granted(self):
        with fixtures.everywhere(self.queue, "granted_cores", side_effect=self.broken):
            self.assertEqual(self.polled("deploy-1", 1), STOPPED)
            self.assertIsNone(self.polled("deploy-2", 1))
        self.assertEqual({e["id"]: (e["status"], e["reason"]) for e in self.entries()},
                         {"deploy-1": ("waiting", GRANT), "deploy-2": ("active", "backfilled")})

    def test_a_grant_fault_keeps_its_entry_s_line_in_other_passes_until_its_own_next_pass_clears_the_mark(self):
        self.write_store([*self.entries(), self.stored(3, "waiting", workdir="/w1")])
        marked = self.queue.failsafe.UNGRANTED
        with fixtures.everywhere(self.queue, "granted_cores", side_effect=self.broken):
            self.assertEqual(self.polled("deploy-1", 1), STOPPED)
            self.assertEqual(self.polled("deploy-3", 1), STOPPED)
        before = {e["id"]: (e["status"], e["reason"], marked in e) for e in self.entries() if e["id"] != "deploy-2"}
        self.assertIsNone(self.polled("deploy-1", 1))
        after = {e["id"]: (e["status"], marked in e) for e in self.entries() if e["id"] == "deploy-1"}
        self.assertEqual((before, after), ({"deploy-1": ("waiting", GRANT, True), "deploy-3": ("waiting", "waits in line behind deploy-1", False)},
                                           {"deploy-1": ("active", False)}))

    def test_an_override_of_an_entry_whose_grant_failed_is_held_by_that_fault_and_else_by_the_live_guard(self):
        entry, loaded = {"id": "deploy-1", "need_gb": 0}, {"deploy-1": "CPU 95 % busy reaches the limit 90 %"}
        view = self.queue.Pass(**{**fixtures.BASE, "order": self.queue.order_rule({}), "floor": 0.0, "footprints": {}, "load": {"ram": 0, "cpu": 0}, "loaded": loaded})
        held = [self.queue.override_reason(e, 100.0, view) for e in ({**entry, self.queue.failsafe.UNGRANTED: GRANT}, entry)]
        self.assertEqual(held, [f"override held by {GRANT}", "override held by the live guard load_limits: CPU 95 % busy reaches the limit 90 %"])

    def test_a_pass_that_raises_at_any_step_keeps_the_entry_and_grants_nothing(self):
        self.write_store([*self.entries(), self.stored(3, "active")])
        for name in ("learned", "living", "rejoin", "ramps", "forced", "labelled", "stalled"):
            with self.subTest(name=name), fixtures.everywhere(self.queue, name, side_effect=TypeError(name)):
                self.assertEqual(self.polled("deploy-1", 1), STOPPED)
                shown = {e["id"]: (e["status"], e.get("reason")) for e in self.entries()}
                self.assertEqual(shown["deploy-1"], ("waiting", f"queue evaluation failed: TypeError: {name}"))
        self.assertEqual({e["id"]: e["status"] for e in self.entries()}, {"deploy-1": "waiting", "deploy-2": "waiting", "deploy-3": "active"})

    def test_a_pass_that_raises_late_leaves_the_store_as_it_was(self):
        self.write_store([*self.entries(), self.stored(3, "active")])
        kept = {key: value for key, value in self.store().items() if key != "entries"}
        for entry_id in ("deploy-1", "deploy-2"):
            with self.subTest(entry_id=entry_id), fixtures.everywhere(self.queue, "labelled", side_effect=TypeError("late")):
                self.polled(entry_id, 1)
                self.assertEqual({key: value for key, value in self.store().items() if key not in ("entries", self.queue.failsafe.POSTED)}, kept)

    def due(self, data: dict, *_args: object, **_kwargs: object) -> tuple[list, bool, None]:
        data[self.queue.CLEANUP] = self.queue.cleanup_due({}, "deploy-1", True, time.time())[0]
        return [], True, None

    def moved(self, head: str, *_args: object) -> None:
        data = self.store()
        data[self.queue.CLEANUP] = {**data[self.queue.CLEANUP], "head": head}
        self.keep(data)
        raise OSError("refused")

    def test_a_cleanup_that_did_not_start_settles_the_head_it_was_for_and_no_head_that_took_its_place(self):
        self.write_store([*self.entries(), self.stored(3, "active")])
        settled = {}
        for head in ("deploy-1", "deploy-2"):
            with fixtures.everywhere(self.queue, "stalled", side_effect=self.due), \
                    mock.patch.object(self.queue.watch, "spawn_cleanup", side_effect=functools.partial(self.moved, head)):
                self.assertEqual(self.polled("deploy-1", 1), STOPPED)
            settled[head] = self.store()[self.queue.CLEANUP]["settled"]
        self.assertEqual(settled, {"deploy-1": True, "deploy-2": False})

    def listing(self, wide: bool, name: str | None) -> str:
        out = io.StringIO()
        with fixtures.everywhere(self.queue, name, side_effect=TypeError("injected defect")) if name else contextlib.nullcontext(), contextlib.redirect_stdout(out):
            self.assertEqual(self.queue.cmd_list(argparse.Namespace(json=wide, trace=False)), 0)
        return out.getvalue()

    def test_list_marks_the_arrival_order_while_its_pass_raises_and_only_then(self):
        plain, raising = self.listing(False, None).splitlines(), self.listing(False, "decide").splitlines()
        self.assertEqual((len(raising), raising[0]), (len(plain) + 1, UNRANKED))
        self.assertEqual([row[-1] for row in (line.split("\t") for line in raising[2:])], [FAILED, FAILED])
        self.assertEqual([row.get(self.queue.failsafe.FAILED) for row in json.loads(self.listing(True, None))], [None, None])
        self.assertEqual([row[self.queue.failsafe.FAILED] for row in json.loads(self.listing(True, "decide"))], [UNRANKED, UNRANKED])
        self.assertEqual([row[self.queue.failsafe.FAILED] for row in json.loads(self.listing(True, "timing_of"))], [FAILED, FAILED])

    def test_list_json_shows_every_hold_while_the_register_read_exits(self):
        (self.root / "rasci.json").write_text("{", encoding="utf-8")
        exited = "queue evaluation failed: SystemExit: 2; positions follow arrival, not the grant order"
        self.assertEqual([(row["id"], row[self.queue.failsafe.FAILED]) for row in json.loads(self.listing(True, None))], [("deploy-1", exited), ("deploy-2", exited)])

    def test_a_stale_install_and_a_corrupt_store_still_end_the_wait(self):
        with fixtures.everywhere(self.queue, "code_of", return_value="other"), self.assertRaises(self.queue.Stale):
            self.polled("deploy-1", 1)
        (self.root / "queue.json").write_text("{", encoding="utf-8")
        with self.assertRaises(SystemExit):
            self.polled("deploy-1", 1)


class Refusing(io.StringIO):
    def write(self, text: str) -> int:
        raise OSError(5, "Input/output error")


class TestPostOutlivesItsLog(unittest.TestCase):
    def test_a_post_goes_out_and_counts_as_sent_while_stderr_refuses_every_line(self):
        queue = fixtures._load(fixtures.QUEUE)
        with tempfile.TemporaryDirectory() as tmp:
            seen, fake = Path(tmp, "argv.json"), Path(tmp, "radio.py")
            fake.write_text(f"import json, sys\njson.dump(sys.argv[1:], open({str(seen)!r}, 'w'))\n", encoding="utf-8")
            outcomes = []
            for stderr in (io.StringIO(), Refusing()):
                with fixtures.everywhere(queue, "RADIO", fake), mock.patch.object(sys, "stderr", stderr):
                    failed = queue.act([(queue.failsafe.LABEL, ["send", "security", "fault"])], ["a log line"], "s1")
                outcomes.append((failed, json.loads(seen.read_text(encoding="utf-8")), stderr.getvalue()))
                seen.unlink()
        self.assertEqual(outcomes, [
            ([], ["send", "security", "fault", "--session", "s1"], f"queue: a log line\nqueue: {queue.failsafe.LABEL}\n"),
            ([], ["send", "security", "fault", "--session", "s1"], ""),
        ])


class TestRealHoldsSurvive(RealHolds, unittest.TestCase):
    write_config = fixtures.Commands.write_config
    entries = fixtures.Commands.entries
    run_queue = fixtures.Commands.run_queue

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.defect = self.base / DEFECT
        self.defect.touch()
        self.posted = fixtures._load(fixtures.QUEUE).failsafe.POSTED
        self.stay = (sys.executable, "-c", STAY, str(self.base / "stop"))

    def polls(self, seen: dict[str, set[float]], more: int) -> bool:
        for entry in self.entries():
            if entry.get("polled") is not None:
                seen.setdefault(entry["id"], set()).add(entry["polled"])
        return len(seen) == 2 and all(len(polled) > more for polled in seen.values())

    def test_two_real_holds_keep_their_entries_through_an_evaluation_defect_and_the_first_is_granted_once_it_is_gone(self):
        first, first_err = self.real_hold("first", "decide", "deploy", *self.stay)
        self.wait_for(lambda: [e.get("reason") for e in self.entries()] == [FAILED])
        second, second_err = self.real_hold("second", "decide", "deploy", *self.stay)
        seen: dict[str, set[float]] = {}
        self.wait_for(lambda: self.polls(seen, 3))
        logged = [err.read_text(encoding="utf-8") for err in (first_err, second_err)]
        self.wait_for(lambda: self.polls(seen, 5))
        self.assertEqual([err.read_text(encoding="utf-8") for err in (first_err, second_err)], logged)
        self.assertTrue(all(logged))
        data = json.loads((self.root / "queue.json").read_text(encoding="utf-8"))
        listing = self.run_queue("list", "--json")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertEqual([(row["id"], row["status"], row["reason"]) for row in json.loads(listing.stdout)],
                         [("deploy-1", "waiting", FAILED), ("deploy-2", "waiting", FAILED)])
        self.assertNotIn("granted_at", data)
        self.assertEqual(len(data[self.posted]), 1)
        news = [json.loads(line) for line in (self.root / "news.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([row["class"] for row in news], ["security"])
        enqueued = {e["id"]: (e["seq"], e["enqueued"]) for e in data["entries"]}
        self.defect.unlink()
        self.wait_for(lambda: any(e["status"] == "active" for e in self.entries()))
        self.assertEqual({e["id"]: (e["seq"], e["enqueued"], e["status"]) for e in self.entries()},
                         {"deploy-1": (*enqueued["deploy-1"], "active"), "deploy-2": (*enqueued["deploy-2"], "waiting")})
        (self.base / "stop").touch()
        self.assertEqual((first.wait(timeout=60), second.wait(timeout=60)), (0, 0))

    def test_a_record_that_raises_still_passes_the_exit_code_and_the_entry_leaves_once_the_command_ended(self):
        seen = self.base / "seen.json"
        hold, _ = self.real_hold("record", "record", "test", sys.executable, "-c", fixtures.CHILD, str(self.root / "queue.json"), str(seen))
        self.assertEqual(hold.wait(timeout=60), 7)
        [entry] = json.loads(seen.read_text(encoding="utf-8"))
        self.assertEqual(entry["status"], "active")
        self.assertEqual(self.entries(), [])

    def test_a_supervision_that_raises_keeps_the_entry_until_the_command_ends(self):
        seen = self.base / "seen.json"
        hold, _ = self.real_hold("supervise", "supervise", "test", sys.executable, "-c", fixtures.CHILD, str(self.root / "queue.json"), str(seen))
        self.assertEqual(hold.wait(timeout=60), 7)
        [entry] = json.loads(seen.read_text(encoding="utf-8"))
        self.assertEqual(entry["status"], "active")
        self.assertEqual(self.entries(), [])


if __name__ == "__main__":
    unittest.main()
