from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

FACES = HUB / "templates" / "faces.js"
PROBE = r"""
const Faces = require(process.argv[1]);
console.log(JSON.stringify(Array.from({length: 400}, (_, index) => Faces.of(`id-${index}`)).map((face) => ({view: face.view, back: face.parts[0], head: face.parts[2]}))));
"""
SHARE = 0.85
EXTENT = r"""
const Faces = require(process.argv[1]);
const nums = (d) => (d.match(/-?\d+(?:\.\d+)?/g) || []).map(Number);
const corners = ([tag, at]) => {
  if (tag === "ellipse") {
    return [[at.cx - at.rx, at.cy - at.ry], [at.cx + at.rx, at.cy + at.ry]];
  }
  if (tag === "rect") {
    return [[at.x, at.y], [at.x + at.width, at.y + at.height]];
  }
  const found = nums(at.d);
  return Array.from({length: found.length >> 1}, (_, index) => [found[2 * index], found[2 * index + 1]]);
};
const reach = Array.from({length: 20000}, (_, index) => Faces.of(`id-${index}`)).flatMap((face) => face.parts.slice(1).flatMap(corners));
const view = Faces.of("x").view.split(" ").map(Number);
console.log(JSON.stringify({view, half: reach.flat().reduce((far, value) => Math.max(far, Math.abs(value - 20)), 0)}));
"""


def probe(module: Path) -> list[dict]:
    """Args:
        module: the faces.js to load.

    Returns:
        The view box, backing disc and head part of 400 generated faces.
    """
    done = subprocess.run(["node", "-e", PROBE, str(module)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def extent(module: Path) -> dict:
    """Args:
        module: the faces.js to load.

    Returns:
        The view box of its faces and the largest distance from the disc centre of any art part (shadows included) over
        20000 generated faces, which show every variant of every attribute.
    """
    done = subprocess.run(["node", "-e", EXTENT, str(module)], capture_output=True, text=True, timeout=120, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def head_reach(face: dict) -> float:
    """Args:
        face: one probe() entry.

    Returns:
        The share of the view circle's radius the head reaches from its centre along the head's narrowest axis, 1 when the
        head fills the circle.
    """
    _, head = face["head"]
    _, _, width, _ = (float(part) for part in face["view"].split())
    narrow = min(head.get("rx", head.get("width", 0) / 2), head.get("ry", head.get("height", 0) / 2))
    return narrow / (width / 2)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestFaceFillsTheDisc(unittest.TestCase):
    def test_the_backing_disc_wears_the_head_colour_so_no_darker_band_shows_between_head_and_ring(self):
        for face in probe(FACES):
            with self.subTest(view=face["view"]):
                self.assertEqual(face["back"][1]["fill"], face["head"][1]["fill"])

    def test_the_view_box_trims_the_art_to_the_head_so_it_reaches_the_circle(self):
        shares = [head_reach(face) for face in probe(FACES)]
        self.assertGreaterEqual(max(shares), SHARE)
        self.assertTrue(all(share >= 0.35 for share in shares), min(shares))

    def test_the_view_box_is_the_smallest_centred_square_holding_every_part_of_every_face(self):
        found = extent(FACES)
        x, y, width, height = found["view"]
        self.assertEqual((x, width), (y, height))
        self.assertLessEqual(x, 20 - found["half"] + 0.05)
        self.assertGreaterEqual(x + width, 20 + found["half"] - 0.05)
        self.assertAlmostEqual(width / 2, found["half"], delta=0.05)

    def test_negative_control_the_old_tight_crop_clips_a_part_of_some_face(self):
        source = FACES.read_text(encoding="utf-8")
        tight = source.replace('const VIEW = "2.3 2.3 35.4 35.4";', 'const VIEW = "4 4 32 32";', 1)
        self.assertNotEqual(tight, source)
        with tempfile.TemporaryDirectory() as scratch:
            module = Path(scratch) / "faces.js"
            module.write_text(tight, encoding="utf-8")
            found = extent(module)
        self.assertGreater(found["half"], found["view"][2] / 2)

    def test_negative_control_a_darker_backing_disc_is_caught(self):
        source = FACES.read_text(encoding="utf-8")
        shaded = source.replace("fill: COLOURS[pick.colour]}],\n      ...raised", 'fill: "#000000"}],\n      ...raised', 1)
        self.assertNotEqual(shaded, source)
        with tempfile.TemporaryDirectory() as scratch:
            module = Path(scratch) / "faces.js"
            module.write_text(shaded, encoding="utf-8")
            self.assertTrue(any(face["back"][1]["fill"] != face["head"][1]["fill"] for face in probe(module)))

    def test_negative_control_the_old_wide_view_box_leaves_the_heads_short_of_the_circle(self):
        source = FACES.read_text(encoding="utf-8")
        wide = source.replace('const VIEW = "2.3 2.3 35.4 35.4";', 'const VIEW = "1 1 38 38";', 1)
        self.assertNotEqual(wide, source)
        with tempfile.TemporaryDirectory() as scratch:
            module = Path(scratch) / "faces.js"
            module.write_text(wide, encoding="utf-8")
            self.assertLess(max(head_reach(face) for face in probe(module)), SHARE)


if __name__ == "__main__":
    unittest.main()
