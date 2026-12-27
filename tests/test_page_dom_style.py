from __future__ import annotations

import shutil
import unittest

from test_page_reveal import TEMPLATES, shown


@unittest.skipUnless(shutil.which("node"), "no node")
class TestNoStyleAttribute(unittest.TestCase):
    def test_h_throws_a_type_error_on_a_style_key(self):
        with self.assertRaisesRegex(AssertionError, r"TypeError: h\(\) refuses a style attribute"):
            shown(TEMPLATES, [["h", ["i", {"style": "width: 10%"}]]])

    def test_negative_control_a_custom_property_key_draws_the_node(self):
        self.assertEqual(shown(TEMPLATES, [["h", ["i", {"--share": "10%"}, "kept"]]]), [["kept"]])


if __name__ == "__main__":
    unittest.main()
