from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
T = 1_800_000_000
TOP_MHZ = 4600
ROWS = [
    {"t": T, "cpu": 40, "ram": 50, "swap": 0, "clock_mhz": 3449, "clock_max_mhz": TOP_MHZ, "temp_c": 86, "throughput_pct": 37.4},
    {"t": T + 60, "cpu": 45, "ram": 50, "swap": 0},
    {"t": T + 120, "cpu": 50, "ram": 50, "swap": 0, "clock_mhz": 1200, "clock_max_mhz": TOP_MHZ, "temp_c": 55, "throughput_pct": 12},
]
SCALELESS = [{"t": T, "clock_mhz": 3000, "temp_c": 50}, {"t": T + 60, "clock_mhz": 3100, "clock_max_mhz": 0}]
UNREAD = [{"t": T, "cpu": 40}, {"t": T + 60, "temp_c": "hot", "clock_mhz": None}]
GAUGES = """
const Panel = require(process.argv[1]);
const Resources = require(process.argv[2]);
const [rows, scaleless, unread] = JSON.parse(process.argv[3]);
const gauge = (id) => Panel.GAUGES.find((entry) => entry.id === id);
console.log(JSON.stringify({
  clock: Panel.reading(gauge("clock"), {clock_mhz: 3449, clock_max_mhz: 4600}),
  unscaled: Panel.reading(gauge("clock"), {clock_mhz: 3449}),
  throughput: Panel.reading(gauge("throughput"), {throughput_pct: 37.4}),
  unread: [Panel.reading(gauge("clock"), {}), Panel.reading(gauge("clock"), {clock_mhz: "3449", clock_max_mhz: 4600}), Panel.reading(gauge("throughput"), {throughput_pct: null})],
  tips: Object.fromEntries(Panel.GAUGES.map((entry) => [entry.id, entry.tip])),
  hottest: gauge("temp").max,
  lines: Panel.lines(rows),
  scaleless: Panel.lines(scaleless).map((line) => line.key),
  none: Panel.lines(unread),
  charted: Resources.machine(rows).map((line) => line.key),
  hardware: [...new Set(Resources.hardware(rows).map((line) => line.kind))],
}));
"""
TOGGLE = """
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const [dir, raw] = process.argv.slice(1);
const load = (name) => require(path.join(dir, name));
const make = (tag, attrs, ...children) => {
  const node = {tag, attrs: {}, children: children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false), append(...items) { this.children.push(...items); }};
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value !== null && value !== undefined && value !== false) {
      node.attrs[key] = String(value);
    }
  }
  return node;
};
const context = {
  Resources: load("resources.js"), Limits: load("limits.js"), ViewStore: load("view-store.js"), s: make, h: make,
  fixed: (value) => value.toFixed(1), dash: (value) => (value === null ? "–" : value), DAY: 86400, absolute: {format: () => "d"}, clock: {format: () => "c"},
  stampOf: (t) => new Date(t * 1000), limitLines: () => null, samples: JSON.parse(raw).rows, span: JSON.parse(raw).span,
};
vm.runInNewContext(`${fs.readFileSync(path.join(dir, "page-resources.js"), "utf8")}
const series = hardwareSeries(samples);
const walk = (node, found) => {
  found.push(node);
  node.children.filter((child) => child && typeof child === "object").forEach((child) => walk(child, found));
  return found;
};
const drawn = (hidden) => {
  const chart = hardwareChart({kind: "hardware", label: "Hardware"}, {hardware: series, hidden: new Set(hidden), marks: []}, span, {width: 800, height: 200});
  return [...new Set(walk(chart.svg, []).filter((node) => node.tag === "path" && String(node.attrs.class).split(" ").includes("res-line")).map((node) => node.attrs["data-id"]))];
};
const hostIds = Resources.hardware(samples).map((line) => ViewStore.id(line.kind, line.name));
const machineIds = Resources.machine(samples).map((line) => ViewStore.id(line.kind, line.key));
const clockId = machineIds[Resources.machine(samples).findIndex((line) => line.key === "clock")];
const cpuId = hostIds[Resources.hardware(samples).findIndex((line) => line.name === "CPU")];
result = {series: series.map((line) => [line.id, line.tone, line.label]), hostIds, machineIds, clockId, cpuId, shown: drawn([]), clock: drawn([clockId]), cpu: drawn([cpuId])};`, context);
console.log(JSON.stringify(context.result));
"""


def node(source: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", source, *args], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestClockGauges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(GAUGES, str(TEMPLATES / "machine.js"), str(TEMPLATES / "resources.js"), json.dumps([ROWS, SCALELESS, UNREAD]))

    def test_the_clock_gauge_reads_ghz_with_one_decimal_full_at_the_hosts_largest_maximum_and_throughput_whole_percent(self):
        self.assertEqual((self.data["clock"]["text"], self.data["clock"]["value"]), ("3.4 GHz", 3449))
        self.assertAlmostEqual(self.data["clock"]["share"], 3449 / 4600)
        self.assertEqual(self.data["throughput"]["text"], "37 %")
        self.assertAlmostEqual(self.data["throughput"]["share"], 0.374)

    def test_a_clock_without_a_full_scale_shows_its_reading_over_an_empty_gauge(self):
        self.assertEqual((self.data["unscaled"]["text"], self.data["unscaled"]["value"], self.data["unscaled"]["share"]), ("3.4 GHz", 3449, 0))

    def test_a_missing_or_non_number_reading_shows_a_dash_and_an_empty_gauge(self):
        self.assertEqual([(found["text"], found["share"], found["value"]) for found in self.data["unread"]], [("–", 0, None)] * 3)

    def test_the_chart_lines_stand_where_the_gauges_fill_and_label_the_newest_reading(self):
        lines = {line["key"]: line for line in self.data["lines"]}
        self.assertEqual(list(lines), ["temp", "clock", "throughput"])
        self.assertEqual(self.data["charted"], list(lines))
        hottest = self.data["hottest"]
        expected = {
            "temp": [86 / hottest * 100, None, 55 / hottest * 100],
            "clock": [3449 / TOP_MHZ * 100, None, 1200 / TOP_MHZ * 100],
            "throughput": [37.4, None, 12.0],
        }
        for key, line in lines.items():
            with self.subTest(line=key):
                self.assertEqual([point[0] for point in line["points"]], [row["t"] for row in ROWS])
                for got, want in zip([point[1] for point in line["points"]], expected[key], strict=True):
                    if want is None:
                        self.assertIsNone(got)
                    else:
                        self.assertAlmostEqual(got, want)
        self.assertEqual([line["label"].rsplit(" ", 2)[1:] for line in lines.values()], [["55", "°C"], ["1.2", "GHz"], ["12", "%"]])

    def test_each_line_says_it_is_a_share_of_its_own_full_scale_and_names_that_scale(self):
        full = {"temp": f"{self.data['hottest']} °C", "clock": f"{TOP_MHZ / 1000:.1f} GHz", "throughput": "100 %"}
        for line in self.data["lines"]:
            with self.subTest(line=line["key"]):
                tip = self.data["tips"][line["key"]]
                self.assertTrue(line["meaning"].startswith(f"{tip}; "), line["meaning"])
                self.assertTrue(line["meaning"].endswith(f" {full[line['key']]}"), line["meaning"])
                self.assertIn("k-machine", line["tone"].split())

    def test_a_clock_never_read_with_a_positive_full_scale_draws_no_line_while_the_temperature_still_does(self):
        self.assertEqual(self.data["scaleless"], ["temp"])

    def test_without_a_reading_no_line_is_offered_and_the_hardware_lines_stay_apart(self):
        self.assertEqual(self.data["none"], [])
        self.assertNotIn("machine", self.data["hardware"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLineToggle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(TOGGLE, str(TEMPLATES), json.dumps({"rows": ROWS, "span": {"from": T, "to": T + 600}}))

    def test_the_hardware_series_offer_a_chip_per_line_after_cpu_ram_and_swap(self):
        host, machine = self.data["hostIds"], self.data["machineIds"]
        self.assertEqual((len(host), len(machine)), (3, 3))
        self.assertEqual([entry[0] for entry in self.data["series"]], [*host, *machine])
        self.assertEqual(len({entry[0] for entry in self.data["series"]}), len(self.data["series"]))
        self.assertEqual(len({entry[1] for entry in self.data["series"]}), len(self.data["series"]))

    def test_hiding_the_clock_drops_only_its_line(self):
        self.assertIn(self.data["clockId"], self.data["shown"])
        self.assertEqual(self.data["clock"], [line for line in self.data["shown"] if line != self.data["clockId"]])

    def test_hiding_another_line_keeps_the_clock(self):
        self.assertIn(self.data["clockId"], self.data["cpu"])
        self.assertNotIn(self.data["cpuId"], self.data["cpu"])


if __name__ == "__main__":
    unittest.main()
