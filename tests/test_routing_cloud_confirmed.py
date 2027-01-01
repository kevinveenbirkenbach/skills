from __future__ import annotations

import unittest

from hub_support import HUB
from kvb_orchestrator import cloudsettings, routing
from kvb_orchestrator.errors import ToolError

ALL = {"ruleset": True, "app": False, "card146": True}


def setting(**more: object) -> dict:
    return {"start": "operator-row", "repos": [], "secrets": [], **more}


class TestCloudConfirmed(unittest.TestCase):
    def test_the_hub_package_under_test_is_the_one_of_this_tree(self):
        self.assertTrue(routing.__file__.startswith(str(HUB)))

    def test_a_map_of_the_three_confirmations_per_repository_is_kept(self):
        found = routing.cloud_setting(setting(confirmed={"me/demo": ALL}))
        self.assertEqual(found["confirmed"], {"me/demo": ALL})

    def test_a_setting_saved_before_the_map_reads_with_none(self):
        self.assertEqual(routing.cloud_setting(setting())["confirmed"], {})

    def test_each_malformed_map_is_refused_naming_the_key(self):
        broken = {
            "not a map": [],
            "repository not owner/name": {"demo": ALL},
            "an unknown key": {"me/demo": {"ruleset": True, "other": True}},
            "an extra key": {"me/demo": {**ALL, "other": True}},
            "a value that is no boolean": {"me/demo": {**ALL, "app": "yes"}},
            "too many repositories": {f"me/r{number}": ALL for number in range(cloudsettings.REPOS_LIMIT + 1)},
        }
        for label, value in broken.items():
            with self.subTest(label), self.assertRaisesRegex(ToolError, "routing.cloud.confirmed"):
                routing.cloud_setting(setting(confirmed=value))


if __name__ == "__main__":
    unittest.main()
