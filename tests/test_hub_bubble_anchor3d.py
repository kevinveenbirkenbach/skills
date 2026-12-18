from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

GRAPH3D = HUB / "templates" / "graph3d" / "page.js"
NAMES = ("seen3d", "anchor3d")
PROBE = r"""
const vm = require("vm");
const host = {isConnected: true, contains: (node) => node.inHost === true, querySelector: () => ({getBoundingClientRect: () => sandbox.box})};
const sandbox = {
  box: {left: 100, top: 100, right: 500, bottom: 400, width: 400, height: 300},
  stack: [{inHost: true, closest: () => null}],
  out: {},
};
sandbox.document = {elementsFromPoint: () => sandbox.stack};
sandbox.g3 = {host, graph: {graphData: () => ({nodes: [{id: "Skills", x: 1, y: 2, z: 3}]}), graph2ScreenCoords: () => ({x: 50, y: 60})}};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext(`
  out.shown = anchor3d("Skills")();
  stack = [{inHost: false, closest: () => null}];
  out.covered = anchor3d("Skills")();
  stack = [{inHost: false, closest: () => ({})}, {inHost: true, closest: () => null}];
  out.underBubble = anchor3d("Skills")();
  stack = [{inHost: false, closest: (selector) => (selector.split(", ").includes("#popup") ? {} : null)}, {inHost: true, closest: () => null}];
  out.underPopup = anchor3d("Skills")();
  stack = [{inHost: true, closest: () => null}];
  box = {left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0};
  out.hidden = anchor3d("Skills")();
  out.unknown = anchor3d("Nobody")();
`, sandbox);
console.log(JSON.stringify(sandbox.out));
"""


def extracted(source: str) -> str:
    pointers = re.search(r"^  const POINTERS = .*;$", source, re.MULTILINE)
    if pointers is None:
        raise AssertionError(f"POINTERS not found in {GRAPH3D}")
    parts = [pointers.group(0)]
    for name in NAMES:
        found = re.search(rf"^  function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {GRAPH3D}")
        parts.append(found.group(0))
    return "\n".join(parts)


def probed(source: str) -> dict:
    done = subprocess.run(["node", "-e", PROBE, extracted(source)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestAnchor3d(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed(GRAPH3D.read_text(encoding="utf-8"))

    def test_a_visible_node_anchors_its_bubble(self):
        self.assertEqual(self.data["shown"], {"left": 142, "top": 152, "width": 16, "height": 16})

    def test_a_covered_or_hidden_graph_anchors_nothing(self):
        self.assertEqual((self.data["covered"], self.data["hidden"], self.data["unknown"]), (None, None, None))

    def test_a_bubble_over_the_node_does_not_count_as_cover(self):
        self.assertEqual(self.data["underBubble"], {"left": 142, "top": 152, "width": 16, "height": 16})

    def test_the_popup_whose_leader_points_at_the_node_does_not_count_as_cover(self):
        self.assertEqual(self.data["underPopup"], {"left": 142, "top": 152, "width": 16, "height": 16})

    def test_negative_control_without_the_popup_in_pointers_the_popup_covers_the_node(self):
        source = GRAPH3D.read_text(encoding="utf-8").replace('"#bubbles, #popup"', '"#bubbles"')
        self.assertIsNone(probed(source)["underPopup"])

    def test_negative_control_without_the_visibility_check_a_hidden_graph_still_anchors(self):
        source = GRAPH3D.read_text(encoding="utf-8").replace("|| !seen3d(x, y)", "").replace("!(x >= box.left && x <= box.right && y >= box.top && y <= box.bottom)", "false")
        self.assertIsNotNone(probed(source)["hidden"])


if __name__ == "__main__":
    unittest.main()
