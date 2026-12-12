from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

HARBOUR = HUB / "templates" / "harbour"
STAGE = {"w": 390, "h": 600}
PROBE = r"""
const [cameraPath, overlayPath, stagePath] = process.argv.slice(1);
globalThis.HarbourCamera = require(cameraPath);
const O = require(overlayPath);
const viewport = JSON.parse(stagePath);
const fake = () => {
  const attrs = {};
  const props = {};
  return {props, style: {setProperty: (name, value) => { props[name] = value; }}, getAttribute: (name) => (name in attrs ? attrs[name] : null), setAttribute: (name, value) => { attrs[name] = value; }};
};
const entity = (id, x, y) => ({id, box: {x, y, w: 20, h: 20}, level: 0, tag: 0});
const entities = [entity("left", 0, 200), entity("right", viewport.w - 20, 200), entity("top", 185, 2), entity("off", -60, -40)];
const spots = new Map(entities.map((one) => [one.id, fake()]));
O.place(spots, entities, {cam: {x: viewport.w / 2, y: viewport.h / 2, scale: 1}, viewport, level: 0, lit: null});
console.log(JSON.stringify({
  rooms: Object.fromEntries(entities.map((one) => [one.id, O.tagRoom(O.spotBox(one, {x: viewport.w / 2, y: viewport.h / 2, scale: 1}, viewport), viewport)])),
  props: Object.fromEntries([...spots].map(([id, node]) => [id, node.props])),
}));
"""


def probed() -> dict:
    """Returns:
        Per spot at the stage's left edge, right edge, top and half off its top left corner, tagRoom() of its box and the
        custom properties place() wrote on it, the camera showing the stage at scale 1.
    """
    done = subprocess.run(["node", "-e", PROBE, str(HARBOUR / "view" / "camera.js"), str(HARBOUR / "ui" / "overlay.js"), json.dumps(STAGE)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestHarbourTagRoom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = probed()

    def test_a_spot_at_an_edge_leaves_its_label_only_the_room_up_to_that_edge(self):
        rooms = self.found["rooms"]
        self.assertEqual((rooms["left"]["left"], rooms["left"]["right"]), (10, STAGE["w"] - 10))
        self.assertEqual((rooms["right"]["left"], rooms["right"]["right"]), (STAGE["w"] - 10, 10))
        self.assertEqual(rooms["top"]["top"], 2)

    def test_a_spot_past_the_stage_edge_leaves_no_negative_room(self):
        self.assertEqual(self.found["rooms"]["off"], {"left": 0, "right": STAGE["w"] + 50, "top": 0})

    def test_place_hands_every_spot_its_room_as_the_custom_properties_the_style_clamps_with(self):
        for spot, room in self.found["rooms"].items():
            with self.subTest(spot=spot):
                self.assertEqual(self.found["props"][spot], {f"--tag-{side}": f"{room[side]:.1f}px" for side in ("left", "right", "top")})


if __name__ == "__main__":
    unittest.main()
