from __future__ import annotations

import importlib
import json
import os
import tempfile
import unittest
from pathlib import Path

importlib.import_module("hub_support")
from kvb_orchestrator.wakegap import UNREAD, UNTAKEN, WAKE_BYTES, WAKE_FILE, unreachable

NOW = 1_800_000_000.0


class TestUnreachable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.council = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, data: object) -> None:
        (self.council / WAKE_FILE).write_text(json.dumps(data), encoding="utf-8")

    def test_an_entry_untaken_for_two_minutes_names_its_agent_and_row_oldest_first(self):
        self.write({"entries": [
            {"to": "Store", "text": "✅ store-push-7 exit 0", "since": NOW - UNTAKEN - 5},
            {"to": "Stage 2.0", "text": "✅ iam-gate exit 0", "since": NOW - UNTAKEN - 50},
            {"to": "Young", "text": "x", "since": NOW - UNTAKEN + 1},
            {"to": "Taken", "text": "y", "since": NOW - 900, "taken": NOW - 10},
        ]})
        self.assertEqual(unreachable(self.council, NOW), [
            {"agent": "Stage 2.0", "row": "✅ iam-gate exit 0"},
            {"agent": "Store", "row": "✅ store-push-7 exit 0"},
        ])

    def test_an_entry_whose_agent_or_program_brought_no_receipt_in_ten_minutes_is_named_again(self):
        self.write({"entries": [
            {"to": f"{key} {ago}", "text": "x", "since": NOW - 2000, key: NOW - ago} for key in ("taken", "program") for ago in (UNREAD - 1, UNREAD)
        ] + [{"to": "waits", "since": NOW - 30, "program": "waits"}, {"to": "failed", "text": "x", "since": NOW - UNTAKEN, "program": "failed"}]})
        self.assertEqual([found["agent"] for found in unreachable(self.council, NOW)], [f"taken {UNREAD}", f"program {UNREAD}", "failed"])

    def test_a_missing_hostile_or_oversized_list_names_nobody(self):
        self.assertEqual(unreachable(self.council, NOW), [])
        for name, data in (
            ("not a dict", ["x"]),
            ("entries not a list", {"entries": "x"}),
            ("bad since", {"entries": [{"to": "A", "since": True}, {"to": "B", "since": "1"}, {"to": 3, "since": 0}]}),
        ):
            with self.subTest(name=name):
                self.write(data)
                self.assertEqual(unreachable(self.council, NOW), [])
        (self.council / WAKE_FILE).write_text("x" * (WAKE_BYTES + 1), encoding="utf-8")
        self.assertEqual(unreachable(self.council, NOW), [])
        os.unlink(self.council / WAKE_FILE)
        outside = self.council / "outside.json"
        outside.write_text(json.dumps({"entries": [{"to": "A", "since": 0}]}), encoding="utf-8")
        (self.council / WAKE_FILE).symlink_to(outside)
        self.assertEqual(unreachable(self.council, NOW), [])


if __name__ == "__main__":
    unittest.main()
