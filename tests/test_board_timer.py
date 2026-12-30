"""What the timer of the waiting list reads of the board of a real hub."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
import unittest.mock

from _board_case import CHAIR, BoardCase
from hub_support import HUB, REPO_ROOT
from kvb_orchestrator import boardlimits
from test_hub_kanban import change

sys.path[:0] = [str(HUB / "client"), str(REPO_ROOT / "skills" / "kvb-org-parallel" / "scripts")]
import cloud_door
import cloudpart_waiting
import waitingfacts


class TestTimer(BoardCase):
    def limit(self) -> int:
        return waitingfacts.limit_in(self.read())

    def pins(self) -> dict[str, int]:
        with unittest.mock.patch.dict(os.environ, {"AGENTS_COUNCIL_ROOT": str(self.council)}):
            return waitingfacts.pins_in(self.read())

    def read(self) -> dict:
        """Returns:
            What the timer finds in the hub's own folder.
        """
        return waitingfacts.board_in(self.state / cloudpart_waiting.BOARD)

    def signed(self, *argv: str) -> None:
        """The operator moves a task on the board, and the host's runner does it."""
        items = [change(list(argv), argv[1])]
        self.assertEqual(self.route("/api/tasks", {"items": items, "proof": super().signed(items, self.signer)})[0], 202)
        self.run_runner()

    def test_the_timer_goes_by_the_limit_the_operator_sets_on_the_board(self):
        self.assertEqual(self.limit(), 25)
        self.set_limit("remote", 25, 4)
        self.assertEqual(self.limit(), 4)
        self.set_limit("remote", 4, None)
        self.assertEqual(self.limit(), 25)

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_hub_the_page_and_the_door_name_the_same_highest_number_of_remote_starts(self):
        asked = [{"call": "limitOf", "args": [{"limits": {"remote": None}, "working": {}}, {"id": "remote", "label": "Remote", "count": 0, "cards": 0}]}]
        done = subprocess.run(["node", str(REPO_ROOT / "tests" / "board_rules.js"), str(HUB / "templates")], input=json.dumps(asked), capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f"of which at most {cloud_door.MOST} are started", json.loads(done.stdout)[0]["hint"])
        self.assertEqual(boardlimits.DEFAULTS[boardlimits.REMOTE], cloud_door.MOST)

    def test_the_timer_goes_by_a_lane_the_operator_or_the_chairman_set_and_by_none_of_an_agent(self):
        self.assertEqual((self.pin_of("work/pinned"), self.pins()), (2, {}))
        self.assertEqual(self.real.run(boardlimits.RASCI, ["set", "work/plain", "--prio", "1"])["code"], 0)
        self.assertEqual((self.pin_of("work/plain"), self.pins()), (1, {}))
        self.signed("set", "work/pinned", "--prio", "3")
        self.httpd.hub.steer(CHAIR, "lane:work/plain", "P1", "P2")
        self.assertEqual(self.pins(), {"work/pinned": 3, "work/plain": 2})
        self.assertEqual(self.real.run(boardlimits.RASCI, ["set", "work/pinned", "--unpin"])["code"], 0)
        self.assertEqual(self.pins(), {"work/pinned": 3, "work/plain": 2})
        self.signed("set", "work/plain", "--unpin")
        self.assertEqual(self.pins(), {"work/pinned": 3})

    def test_a_signature_over_the_pin_an_agent_set_makes_it_count_and_goes_back_to_the_regular_lane(self):
        self.real.run(boardlimits.RASCI, ["set", "work/plain", "--prio", "1"])
        self.signed("set", "work/plain", "--prio", "1")
        self.httpd.hub.steer(CHAIR, "lane:work/pinned", "P2", "P2")
        self.assertEqual(self.pins(), {"work/pinned": 2, "work/plain": 1})
        self.assertEqual(self.rows(), [(CHAIR, "lane:work/pinned", "regular", "P2"), ("Operator", "lane:work/plain", "regular", "P1")])
        self.signed("set", "work/plain", "--prio", "1")
        with self.assertRaisesRegex(boardlimits.ToolError, "is P2 already"):
            self.httpd.hub.steer(CHAIR, "lane:work/pinned", "P2", "P2")
        self.assertEqual(len(self.rows()), 2)
        for row in self.board()["history"]:
            self.assertEqual(self.back(row["id"])[0], 200)
        self.assertEqual((self.pins(), self.pin_of("work/plain"), self.pin_of("work/pinned")), ({}, None, None))

    def test_a_store_that_does_not_read_names_neither_a_limit_nor_a_lane(self):
        (self.state / boardlimits.BOARD_FILE).write_text("{", encoding="utf-8")
        for ask in (self.limit, self.pins):
            with self.assertRaisesRegex(cloud_door.Closed, "nothing new starts"):
                ask()


if __name__ == "__main__":
    unittest.main()
