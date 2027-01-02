from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB, REPO_ROOT
from kvb_orchestrator.galaxy import sites
from test_hub_galaxy_model_sites import BLANK, MERGED, PLANET, RUNNING, pull

PROBE = REPO_ROOT / "tests" / "fixtures" / "galaxy_harbour_probe.js"
GALAXY = HUB / "templates" / "harbour" / "galaxy"
THREE = HUB / "vendor" / "three" / "three.core.js"


def answer(state: str, checks: str, tags: list[int]) -> dict:
    """Returns:
        A surface answer whose one site the server built from that pull
        request.
    """
    return {"sites": [sites.site(PLANET, BLANK, RUNNING, pull("feature/990", state, checks), tags)], "tags": [], "workshop": []}


def drawn(*answers: dict) -> list[dict]:
    """Returns:
        What the page draws of each answer, read one after the other.
    """
    done = subprocess.run(["node", str(PROBE), str(GALAXY), str(THREE), json.dumps(answers)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


class TestHarbourOfAPlanet(unittest.TestCase):
    def test_a_released_surface_holds_no_geometry_and_no_model_any_more(self):
        (found,) = drawn(answer("OPEN", "PENDING", []))
        geometries, models = found["standing"]
        self.assertGreater(geometries, 10)
        self.assertGreater(models, 5)
        self.assertEqual(found["left"], [0, 0])

    def test_a_site_under_inspection_shows_the_light_of_its_checks(self):
        found = drawn(*(answer("OPEN", checks, []) for checks in ("FAILURE", "SUCCESS", "PENDING")))
        self.assertEqual([one["beams"] for one in found], [["ff0000"], ["00ff00"], ["ffaa00"]])

    def test_a_tag_that_contains_the_merge_lets_one_ship_leave_with_the_pennant_of_the_building(self):
        merged, tagged = answer("MERGED", "SUCCESS", []), answer("MERGED", "SUCCESS", [MERGED + 60])
        found = drawn(merged, tagged, tagged)
        self.assertEqual([one["ships"] for one in found], [0, 1, 0])
        self.assertEqual((found[1]["spots"], found[1]["open"], found[1]["plate"]), ([f"Ship leaving the release harbour · {BLANK['title']}"], [], True))

    def test_a_building_launched_before_the_first_read_lets_no_ship_leave(self):
        tagged = answer("MERGED", "SUCCESS", [MERGED + 60])
        self.assertEqual([one["ships"] for one in drawn(tagged, tagged)], [0, 0])


if __name__ == "__main__":
    unittest.main()
