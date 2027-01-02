from __future__ import annotations

import json
import subprocess
import unittest

from hub_case import HubCase
from hub_support import AMBIENCE
from kvb_orchestrator import settings
from test_hub_sso import SUBJECT, SsoCase

PLACE = {"latitude": 52.520007, "longitude": 13.404954}
FORGETS = """
class Navigator {}
Object.defineProperty(Navigator.prototype, "geolocation", {configurable: true, get: () => "here"});
globalThis.window = {Navigator};
const before = new Navigator().geolocation;
require("node:vm").runInThisContext(require("node:fs").readFileSync(process.argv[1], "utf8"));
console.log(JSON.stringify([before, "geolocation" in new Navigator()]));
"""


class TestPagePlace(HubCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.post_json("/api/settings", {**settings.SETTINGS, **PLACE}, self.guard(self.host))[0], 200)

    def test_the_source_holds_no_place_and_the_state_route_does(self):
        status, headers, body = self.get("/")
        self.assertEqual((status, headers["permissions-policy"]), (200, "geolocation=()"))
        for value in PLACE.values():
            with self.subTest(value=value):
                self.assertNotIn(str(value).encode(), body)
        self.assertEqual({key: self.snapshot()["settings"][key] for key in PLACE}, PLACE)

    def test_the_first_script_takes_the_location_service_away(self):
        done = subprocess.run(["node", "-e", FORGETS, str(AMBIENCE.with_name("noplace.js"))], capture_output=True, text=True, timeout=60, check=True)
        self.assertEqual(json.loads(done.stdout), ["here", False])


class TestSignedInPagePlace(SsoCase):
    def test_a_signed_in_page_holds_no_place_either(self):
        self.httpd.hub.settings.put({**settings.SETTINGS, **PLACE}, settings.SETTINGS)
        self.configure()
        self.principal("Ada", "internal", ["operator"], SUBJECT)
        status, headers, body = self.browse("GET", "/", self.login(), {})
        self.assertEqual((status, headers["permissions-policy"]), (200, "geolocation=()"))
        for value in PLACE.values():
            with self.subTest(value=value):
                self.assertNotIn(str(value).encode(), body)


if __name__ == "__main__":
    unittest.main()
