from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import wiplimit
from test_hub_queue_priority import node

KANBAN = HUB / "templates" / "kanban.js"
PROBE = r"""
const K = require(process.argv[1]);
const [view, claims] = JSON.parse(process.argv[2]);
console.log(JSON.stringify({board: K.wipBoard(view, claims), none: [K.wipBoard(null, []), K.wipBoard({setting: {per_session: 4, hub: 12}}, []), K.wipBoard({live: {sessions: []}}, [])]}));
"""


def ledger(folder: Path, session: str, rows: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{session}.json").write_text(json.dumps({"live": rows, "stopped": []}), encoding="utf-8")


class TestLiveSessions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.council = Path(tmp.name)
        self.folder = self.council / wiplimit.LEDGERS

    def test_each_session_with_live_subagents_counts_its_units_most_first_and_the_hub_sums_them(self):
        ledger(self.folder, "s-stage", [{"units": 0.5}])
        ledger(self.folder, "s-main", [{"units": 1.0}] * 4)
        ledger(self.folder, "s-idle", [])
        self.assertEqual(wiplimit.live_sessions(self.council), {"sessions": [{"session": "s-main", "live": 4, "units": 4.0}, {"session": "s-stage", "live": 1, "units": 0.5}], "units": 4.5})

    def test_negative_control_malformed_ledgers_links_and_bad_names_count_nothing(self):
        self.folder.mkdir()
        (self.folder / "s-bad.json").write_text("{", encoding="utf-8")
        ledger(self.folder, "s-rows", [{"units": "1"}, {"units": True}, {"units": -1}, {"units": float("inf")}, "x"])
        ledger(self.council / "elsewhere", "s-real", [{"units": 1.0}])
        (self.folder / "s-link.json").symlink_to(self.council / "elsewhere" / "s-real.json")
        ledger(self.folder, ".hidden", [{"units": 1.0}])
        self.assertEqual(wiplimit.live_sessions(self.council), {"sessions": [], "units": 0})
        self.assertEqual(wiplimit.live_sessions(self.council / "missing"), {"sessions": [], "units": 0})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestWipBoard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        view = {"setting": {"per_session": 4, "hub": 12}, "live": {"sessions": [{"session": "s-main-0001", "live": 4, "units": 4.0},
                                                                                {"session": "s-stage-0002", "live": 1, "units": 0.5}], "units": 4.5}}
        claims = [{"session": "s-main-0001", "agent": "Main 2.0"}, {"session": "-", "agent": "Nobody"}]
        cls.data = node(PROBE, str(KANBAN), json.dumps([view, claims]))

    def test_the_board_shows_n_of_limit_per_session_and_hub_wide_and_marks_a_session_at_its_limit(self):
        board = self.data["board"]
        self.assertEqual((board["hub"], board["full"]), ("4.5 of 12", False))
        self.assertEqual([(row["name"], row["text"], row["full"]) for row in board["sessions"]], [("Main 2.0", "4 of 4", True), ("s-stage-", "0.5 of 4", False)])

    def test_negative_control_without_a_valid_answer_there_are_no_marks(self):
        self.assertEqual(self.data["none"], [None, None, None])


class TestHubWipLive(HubCase):
    def test_the_route_carries_the_live_units_of_each_session_beside_the_setting(self):
        ledger(self.council / wiplimit.LEDGERS, "s-main", [{"units": 1.0}, {"units": 0.25}])
        status, _, body = self.get(wiplimit.WIP_ROUTE)
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["live"], {"sessions": [{"session": "s-main", "live": 2, "units": 1.25}], "units": 1.25})


if __name__ == "__main__":
    unittest.main()
