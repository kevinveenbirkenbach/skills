from __future__ import annotations

import copy
import json
import subprocess
import unittest

from hub_support import HUB
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.viewstore import VIEW, upgraded, valid_view

PANELS = HUB / "templates" / "panels.js"
KEY = "panel:tasks/board"
OTHER = "panel:stream"
PINS = [{"kind": "panel", "id": "tasks/board", "w": 6, "h": 4}, {"kind": "panel", "id": "stream", "w": 6, "h": 4}]
TOGGLES = """
const P = require(process.argv[1]);
const once = P.barToggle({}, "panel:tasks/board");
console.log(JSON.stringify({once, twice: P.barToggle(once, "panel:tasks/board"), other: P.barToggle({"panel:stream": true}, "panel:tasks/board")}));
"""


def viewed(bar: object) -> dict:
    doc = copy.deepcopy(VIEW)
    doc["home"] = {**VIEW["home"], "pins": PINS, "bar": bar}
    return doc


class TestBarToggle(unittest.TestCase):
    def test_one_press_keeps_the_bar_and_a_second_hides_it_again_without_touching_other_tiles(self):
        done = subprocess.run(["node", "-e", TOGGLES, str(PANELS)], capture_output=True, text=True, timeout=60, check=True)
        out = json.loads(done.stdout)
        self.assertEqual(out["once"], {KEY: True})
        self.assertEqual(out["twice"], {})
        self.assertEqual(out["other"], {OTHER: True, KEY: True})


class TestBarStore(unittest.TestCase):
    def test_a_new_document_shows_no_bar_on_any_tile(self):
        self.assertEqual(VIEW["home"]["bar"], {})
        self.assertEqual(valid_view(viewed({}))["home"]["bar"], {})

    def test_two_tiles_keep_their_own_choice_and_an_unpinned_tile_loses_it(self):
        self.assertEqual(valid_view(viewed({KEY: True}))["home"]["bar"], {KEY: True})
        self.assertEqual(valid_view(viewed({KEY: True, "panel:gone": True, OTHER: False}))["home"]["bar"], {KEY: True})

    def test_a_malformed_choice_is_refused(self):
        for bad in ({KEY: "yes"}, {KEY: 1}, {"no key": True}, []):
            with self.subTest(bad=bad), self.assertRaises(ToolError):
                valid_view(viewed(bad))

    def test_an_older_document_without_bars_reads_with_none(self):
        old = copy.deepcopy(VIEW)
        old["home"] = {"pins": PINS, "zoom": {}}
        self.assertEqual(valid_view(upgraded(old))["home"]["bar"], {})


if __name__ == "__main__":
    unittest.main()
