from __future__ import annotations

import json
import tempfile
import tracemalloc
import unittest
from pathlib import Path

from hub_case import HubCase
from kvb_orchestrator import memory
from kvb_orchestrator.memory import MEMORY_ROUTE

STATUS = "Name:\thub\nVmHWM:\t  900000 kB\nVmRSS:\t  850000 kB\nRssAnon:\t  800000 kB\nRssFile:\t   50000 kB\nThreads:\t5\n"


class TestResident(unittest.TestCase):
    def test_the_resident_figures_come_from_the_status_file_in_kibibytes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            status = Path(directory) / "status"
            status.write_text(STATUS, encoding="ascii")
            self.assertEqual(memory.resident(status), {"VmHWM": 900000, "VmRSS": 850000, "RssAnon": 800000, "RssFile": 50000})


class TestTraced(unittest.TestCase):
    def tearDown(self) -> None:
        tracemalloc.stop()

    def test_untraced_the_view_names_no_allocation_site(self) -> None:
        tracemalloc.stop()
        shown = memory.view()
        self.assertFalse(shown["tracing"])
        self.assertEqual(shown["top"], [])
        self.assertIn("VmRSS", shown["rss_kib"])

    def test_traced_the_view_names_the_site_holding_the_most_memory_first(self) -> None:
        tracemalloc.start()
        held = [bytes(1024 * 1024) for _ in range(8)]
        shown = memory.view()
        self.assertTrue(shown["tracing"])
        self.assertLessEqual(len(shown["top"]), memory.TOP)
        self.assertTrue(shown["top"][0]["site"].startswith(__file__), shown["top"][:3])
        self.assertGreaterEqual(shown["top"][0]["kib"], 8 * 1024)
        self.assertEqual(len(held), 8)


class TestMemoryRoute(HubCase):
    def test_the_route_answers_the_view_as_json(self) -> None:
        status, _, body = self.get(MEMORY_ROUTE)
        self.assertEqual(status, 200, body)
        self.assertEqual(set(json.loads(body)), {"rss_kib", "tracing", "traced_kib", "peak_kib", "top"})


if __name__ == "__main__":
    unittest.main()
