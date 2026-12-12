from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
HOUR = 3600
NOW = 1_800_000_000
PROBE = """
const fields = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
console.log(JSON.stringify({
  sentences: Object.fromEntries(Object.entries(cases.sentences).map(([key, [label, value, points, options]]) => [key, fields.sentence(label, value, points, options)])),
  readings: Object.fromEntries(Object.entries(cases.sentences).map(([key, [, , points, options]]) => [key, fields.reading(points, options)])),
  series: Object.fromEntries(Object.entries(cases.series).map(([id, samples]) => [id, fields.series(id, samples)])),
  places: cases.places.map(([anchor, size, view]) => fields.place(anchor, size, view)),
  spans: cases.spans.map(fields.spanText),
}));
"""


def line(values: list[float | None], step: int = 600) -> list[list[float | None]]:
    start = NOW - step * (len(values) - 1)
    return [[start + index * step, value] for index, value in enumerate(values)]


GAUGE = {"high": 90, "scale": 100}
COUNT = {"high": None, "scale": None}
SENTENCES = {
    "rising": ["CPU", "62 %", line([20, 22, 25, 30, 41, 55, 62]), GAUGE],
    "falling": ["RAM", "18 %", line([70, 66, 58, 40, 31, 22, 18]), GAUGE],
    "steady": ["Swap", "5 %", line([5, 6, 5, 4, 5, 6, 5]), GAUGE],
    "high": ["VRAM", "91 %", line([40, 50, 92, 95, 93, 94, 91], step=HOUR // 3), GAUGE],
    "long": ["Disk", "96 %", line([95.0] * 25, step=HOUR), GAUGE],
    "tokens": ["Tokens", "1.2M/h", line([100_000, 200_000, 400_000, 900_000, 1_200_000], step=HOUR), COUNT],
    "flat": ["CPU", "40 %", line([40.0] * 50), GAUGE],
    "flatcount": ["Tokens", "5k/h", line([5000] * 12, step=HOUR), COUNT],
    "gap": ["CPU", "30 %", line([None, None, 30, None, 30]), GAUGE],
    "empty": ["CPU", "n/a", [], GAUGE],
}
SAMPLES = [
    {"t": NOW - 60, "cpu": 10.0, "ram": 50.0, "swap": 1.0, "gpus": [{"name": "a", "vram_used": 2, "vram_total": 8}, {"name": "b", "vram_used": 6, "vram_total": 8}, {"name": "c", "asleep": True, "vram_used": 8, "vram_total": 8}], "disks": [{"mount": "/", "used": 40, "total": 100}, {"mount": "/data", "used": 90, "total": 100}]},
    {"t": NOW - 120, "cpu": "bad", "ram": None, "gpus": [], "disks": []},
    {"t": NOW, "cpu": 30.0, "ram": 60.0, "swap": 2.0, "gpus": [{"name": "a", "asleep": True}], "disks": [{"mount": "/", "used": 0, "total": 0}]},
]
SERIES = {key: SAMPLES for key in ("cpu", "ram", "vram", "disk", "tasks")}
BAR = 40
PLACES = [
    [{"left": 1700, "top": 1080 - BAR, "width": 70, "height": 28}, {"width": 240, "height": 150}, {"width": 1920, "height": 1080}],
    [{"left": 1300, "top": 768 - BAR, "width": 66, "height": 28}, {"width": 240, "height": 150}, {"width": 1366, "height": 768}],
    [{"left": 1340, "top": 768 - BAR, "width": 26, "height": 28}, {"width": 240, "height": 150}, {"width": 1366, "height": 768}],
    [{"left": 300, "top": 768 - BAR, "width": 66, "height": 28}, {"width": 240, "height": 150}, {"width": 1366, "height": 768}],
    [{"left": 1300, "top": 60, "width": 66, "height": 28}, {"width": 240, "height": 150}, {"width": 1366, "height": 768}],
    [{"left": 300, "top": 844 - BAR, "width": 60, "height": 28}, {"width": 600, "height": 1200}, {"width": 390, "height": 844}],
]


def run() -> dict:
    cases = {"sentences": SENTENCES, "series": SERIES, "places": PLACES, "spans": [30, 59, 60, 5400, 7200, 86400, 3 * 86400]}
    done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "stripfields.js"), json.dumps(cases)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStripSentence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.found = run()

    def test_the_sentence_reads_rising_falling_and_steady_from_the_samples(self):
        sentences = self.found["sentences"]
        self.assertEqual(sentences["rising"], "CPU 62 %, rising")
        self.assertEqual(sentences["falling"], "RAM 18 %, falling")
        self.assertEqual(sentences["steady"], "Swap 5 %, steady")
        self.assertEqual(sentences["tokens"], "Tokens 1.2M/h, rising")

    def test_a_high_last_value_reads_high_for_the_length_of_its_trailing_run(self):
        self.assertEqual(self.found["sentences"]["high"], "VRAM 91 %, high for 1 h")
        self.assertEqual(self.found["readings"]["high"], {"phrase": "high for 1 h", "high": True, "since": 4 * HOUR / 3})
        self.assertEqual(self.found["sentences"]["long"], "Disk 96 %, high for 1 d")

    def test_negative_control_a_flat_series_never_reads_rising(self):
        for key in ("flat", "flatcount", "gap"):
            with self.subTest(key=key):
                self.assertNotIn("rising", self.found["sentences"][key])
                self.assertEqual(self.found["readings"][key]["phrase"], "steady")

    def test_no_samples_say_so_instead_of_a_trend(self):
        self.assertEqual(self.found["sentences"]["empty"], "CPU n/a, no samples in the last 24 h")

    def test_spans_round_into_the_largest_unit_and_never_below_a_minute(self):
        self.assertEqual(self.found["spans"], ["1 min", "1 min", "1 min", "2 h", "2 h", "1 d", "3 d"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStripSeries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.series = run()["series"]

    def test_gauges_read_the_way_the_rates_do_vram_over_awake_gpus_and_the_fullest_disk(self):
        self.assertEqual(self.series["cpu"], [[NOW - 60, 10.0], [NOW, 30.0]])
        self.assertEqual(self.series["ram"], [[NOW - 60, 50.0], [NOW, 60.0]])
        self.assertEqual(self.series["vram"], [[NOW - 60, 50.0]])
        self.assertEqual(self.series["disk"], [[NOW - 60, 90.0]])

    def test_a_count_the_sampler_does_not_keep_has_no_samples(self):
        self.assertEqual(self.series["tasks"], [])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPopoverPlace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.places = run()["places"]

    def inside(self, at: dict, size: dict, view: dict) -> bool:
        width = at["width"] if at["width"] is not None else size["width"]
        height = at["height"] if at["height"] is not None else size["height"]
        return at["left"] >= 8 and at["top"] >= 8 and at["left"] + width <= view["width"] - 8 and at["top"] + height <= view["height"] - 8

    def test_the_popover_stays_inside_the_window_at_every_width(self):
        for (anchor, size, view), at in zip(PLACES, self.places, strict=True):
            with self.subTest(view=view, anchor=anchor):
                self.assertTrue(self.inside(at, size, view), at)

    def test_a_field_of_the_bottom_bar_opens_its_popover_upward_toward_the_free_side(self):
        for (anchor, _, _), at in zip(PLACES[:3], self.places[:3], strict=True):
            with self.subTest(anchor=anchor):
                self.assertEqual((at["up"], at["end"]), (True, True))
                self.assertLessEqual(at["top"] + 150, anchor["top"])
        self.assertEqual(self.places[0]["left"] + 240, PLACES[0][0]["left"] + 70)
        self.assertEqual(self.places[2]["left"] + 240, 1366 - 8)

    def test_negative_control_a_field_in_the_left_half_or_near_the_top_opens_the_other_way(self):
        self.assertEqual((self.places[3]["up"], self.places[3]["end"], self.places[3]["left"]), (True, False, 300))
        self.assertEqual((self.places[4]["up"], self.places[4]["end"]), (False, True))
        self.assertGreaterEqual(self.places[4]["top"], 60 + 28)

    def test_a_popover_larger_than_the_window_is_capped_to_it(self):
        self.assertEqual((self.places[5]["width"], self.places[5]["height"]), (390 - 16, 844 - 16))


class TestStripMarkup(unittest.TestCase):

    def test_negative_control_the_markup_check_finds_a_field_folded_back_into_one(self):
        merged = '<div class="strip-fields" id="strip-fields">\n<span class="updated" id="updated"></span>\n<div class="rates" id="rates"></div>\n</div>\n  </div>'
        fields = re.search(r'<div class="strip-fields" id="strip-fields">(.*?)</div>\n  </div>', merged, re.DOTALL).group(1)
        self.assertNotEqual(re.findall(r'\bid="([^"]+)"', fields), ["updated", "strip-date", "sky-note", "rates"])


if __name__ == "__main__":
    unittest.main()
