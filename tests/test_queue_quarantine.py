from __future__ import annotations

import argparse
import contextlib
import io
import unittest
from unittest import mock

from kvb_org_queue import support as fixtures
from queue_support import STOPPED, Polls

MARK = "quarantined, its room stays booked: "
POST = f"kvb-org-queue: {MARK}entry deploy-1 of s1: pid missing"


class TestQuarantine(Polls, unittest.TestCase):
    write_config = fixtures.Commands.write_config
    write_store = fixtures.Commands.write_store
    entries = fixtures.Commands.entries

    def setUp(self):
        fixtures.Commands.setUp(self)
        self.cfg["budget_percent"] = {"ram": 20, "cpu": 20}
        self.write_config()
        self.start_polls()
        self.enterContext(mock.patch.object(self.queue.watch, "load", return_value=(1.0, 20.0)))
        self.enterContext(mock.patch.object(self.queue.watch, "core_busy", return_value={}))
        self.quarantine = self.queue.sibling("quarantine")

    def broken(self) -> dict:
        return {key: value for key, value in self.stored(1, "active").items() if key != "pid"}

    def security(self) -> list[str]:
        return [words[2] for sends, _ in self.sent for _, words in sends if words[:2] == ["send", "security"]]

    def dropped(self, data: dict, _now: float, _aliases: str) -> list[dict]:
        data["entries"] = [e for e in data["entries"] if self.quarantine.fault(e) is None]
        return data["entries"]

    def at(self, moment: float) -> contextlib.AbstractContextManager:
        return fixtures.everywhere(self.queue, "time", mock.Mock(time=mock.Mock(return_value=moment)))

    def test_a_broken_entry_beside_two_holds_keeps_its_deploy_slot_while_the_test_hold_starts(self):
        broken = self.broken()
        held = [broken, self.stored(2, "waiting", id="test-2", kind="test"), self.stored(3, "waiting")]
        self.write_store(held)
        self.assertEqual((self.polled("deploy-3", 1), self.polled("test-2", 1)), (STOPPED, None))
        stand_in, test, deploy = self.entries()
        self.assertEqual([(e["id"], e["status"]) for e in (stand_in, test, deploy)], [("quarantined-4", "active"), ("test-2", "active"), ("deploy-3", "waiting")])
        self.assertEqual((stand_in["kind"], stand_in["pid"], stand_in["reason"], stand_in["quarantined"]["entry"]), ("deploy", None, POST.removeprefix("kvb-org-queue: "), broken))
        self.assertIn("all 1 deploy slots taken", deploy["reason"])
        self.assertEqual(self.security(), [POST])
        self.write_store(held)
        with mock.patch.object(self.quarantine, "sound", side_effect=lambda data, _now, _aliases: data["entries"]):
            self.assertEqual((self.polled("deploy-3", 1), self.polled("test-2", 1)), (STOPPED, STOPPED))
        self.assertTrue(all(e["reason"].startswith("queue evaluation failed: KeyError") for e in self.entries()[1:]))
        self.write_store(held)
        with mock.patch.object(self.quarantine, "sound", side_effect=self.dropped):
            self.assertIsNone(self.polled("deploy-3", 1))

    def test_one_post_names_the_entry_over_every_hold_and_poll_and_a_refused_send_posts_again(self):
        self.write_store([self.broken(), self.stored(2, "waiting"), self.stored(3, "waiting")])
        self.assertEqual([self.polled(entry_id, 3) for entry_id in ("deploy-2", "deploy-3")], [STOPPED, STOPPED])
        self.assertEqual(self.security(), [POST])
        self.write_store([self.broken(), self.stored(2, "waiting")])
        self.sent.clear()
        self.refused = True
        self.polled("deploy-2", 1)
        self.refused = False
        self.polled("deploy-2", 3)
        self.assertEqual(self.security(), [POST, POST])
        self.assertTrue(self.entries()[0]["quarantined"]["posted"])

    def test_a_stand_in_without_a_readable_pid_keeps_its_room_one_hour_and_one_with_a_pid_while_it_lives(self):
        since = 1_000_000.0
        data = {"seq": 3, "entries": [
            {key: value for key, value in self.stored(1, "active", child=None, child_start=None).items() if key != "pid"},
            self.stored(2, "active", pid="x", child="y"),
            self.stored(3, "active", need_gb="2"),
            self.stored(4, "active", cmd=5, pid_start="gone", child_start="gone"),
        ]}
        self.quarantine.sound(data, since, self.queue.ALIASES)
        kept = {}
        for offset in (1, 3599, 3600):
            with self.at(since + offset):
                kept[offset] = [e["id"] for e in self.queue.prune(data["entries"])]
        self.assertEqual(kept, {1: ["quarantined-4", "quarantined-5", "quarantined-6"], 3599: ["quarantined-4", "quarantined-5", "quarantined-6"],
                                3600: ["quarantined-6"]})
        with self.at(since + 1), mock.patch.object(self.quarantine, "kept", return_value=None):
            self.assertEqual([e["id"] for e in self.queue.prune(data["entries"])], ["quarantined-6"])

    def test_list_shows_each_stand_in_marked_and_never_fails_on_a_broken_entry(self):
        held = [1, self.stored(2, "active", need_gb="2"), self.stored(3, "waiting")]
        self.write_store(held)
        with mock.patch.object(self.quarantine, "sound", return_value=[]), self.assertRaises(TypeError), contextlib.redirect_stdout(io.StringIO()):
            self.queue.cmd_list(argparse.Namespace(json=False, trace=False))
        self.write_store(held)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.queue.cmd_list(argparse.Namespace(json=False, trace=False)), 0)
        rows = [line.split("\t") for line in out.getvalue().splitlines()[1:]]
        self.assertEqual([(row[1], row[2], row[-1][row[-1].find(MARK):]) for row in rows[:2]], [
            ("quarantined-4", "active", f"{MARK}an entry without an id: no object"),
            ("quarantined-5", "active", f"{MARK}entry deploy-2 of s1: need_gb malformed"),
        ])
        self.assertEqual((rows[2][1], rows[2][2]), ("deploy-3", "waiting"))


if __name__ == "__main__":
    unittest.main()
