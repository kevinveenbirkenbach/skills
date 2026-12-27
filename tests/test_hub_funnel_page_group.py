from __future__ import annotations

import unittest

from test_hub_funnel import probed

DRAWN_WHEN_GIVEN = 'groups.here.length ? groupOf(entry, widgets, picked, ["page", `This page: ${name}`, groups.here, ""]) : null);'
DRAWN_ALWAYS = 'groupOf(entry, widgets, picked, ["page", `This page: ${name}`, groups.here, "Nothing to filter on this page."]));'
EVERYWHERE = ["everywhere", "Everywhere", ["agent", "silent"]]


class TestPageGroup(unittest.TestCase):
    def test_negative_control_a_page_group_drawn_always_shows_an_empty_this_page_group(self):
        found = probed({"funnel.js": (DRAWN_WHEN_GIVEN, DRAWN_ALWAYS)})
        self.assertEqual(found["radio"]["groups"], [EVERYWHERE, ["page", "This page: Radio", []]])
        self.assertEqual(found["radio"]["none"], ["Nothing to filter on this page."])


if __name__ == "__main__":
    unittest.main()
