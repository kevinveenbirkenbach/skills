from __future__ import annotations

import json
import shutil
import unittest

from hub_support import HUB
from kvb_orchestrator import queue_order
from test_hub_queue_controls import LEARNED
from test_hub_queue_priority import node

QUEUE_CONTROLS = HUB / "templates" / "queuecontrols.js"
SWAP = {"lines": {"swap_used_percent": 70, "swap_out_mb_min": 1000, "swap_out_samples": 2, "editor_gb": 35}, "used": 75.0, "rate": None,
        "editor": {"name": "app-code-oss-1.scope", "gb": 21.4}, "holding": ["swap used 75 %, above 70 %"]}
PROBE = r"""
const C = require(process.argv[1]);
const [holding, calm] = JSON.parse(process.argv[2]);
console.log(JSON.stringify({holding: C.swapLine({swap: holding}), calm: C.swapLine({swap: calm}), none: [C.swapLine(null), C.swapLine({}), C.swapLine({swap: {}})]}));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestSwapLine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(PROBE, str(QUEUE_CONTROLS), json.dumps([SWAP, {**SWAP, "used": 12.0, "rate": 3.5, "editor": None, "holding": []}]))

    def test_controls_name_the_swap_line_and_the_reason_while_it_holds_a_grant(self):
        held = self.data["holding"]
        self.assertIn("Swap used 75 % (line 70 %)", held["line"])
        self.assertIn("swap-out unmeasured", held["line"])
        self.assertIn("editor 21.4 GB of 35 GB", held["line"])
        self.assertEqual(held["holding"], "Holds every new grant: swap used 75 %, above 70 %; running jobs go on")

    def test_negative_control_below_the_lines_nothing_holds_and_without_swap_nothing_shows(self):
        self.assertEqual(self.data["calm"]["holding"], "")
        self.assertIn("swap-out 3.5 MB/min", self.data["calm"]["line"])
        self.assertEqual(self.data["none"], [None, None, None])


class TestSwapLearned(unittest.TestCase):
    def test_learned_keeps_the_swap_summary_and_drops_a_malformed_one(self):
        self.assertEqual(queue_order.learned_of(json.dumps({**LEARNED, "swap": SWAP}))["swap"], SWAP)
        self.assertNotIn("swap", queue_order.learned_of(json.dumps({**LEARNED, "swap": "hot"})))


if __name__ == "__main__":
    unittest.main()
