from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import exchange, vendorfiles

FOLDER = HUB / "vendor" / "rank"
LIBRARY = FOLDER / "agent-rank-insignia.mjs"
RANK = HUB / "templates" / "rank.js"
SVG = "{http://www.w3.org/2000/svg}"
PROBE = """
const {pathToFileURL} = require("node:url");
const Rank = require(process.argv[1]);
const claim = (office, kind, agent) => {
  const [dimension, line] = kind === "line" ? office.split("/") : ["", ""];
  return {office, kind, dimension, line, agent, session: `s-${agent}`, work: "-", beat: null};
};
const claims = [
  claim("chair", "chair", "Skills"),
  claim("identity/ldap", "line", "Skills"),
  claim("cluster/web", "cluster", "Main"),
  claim("stack-architecture", "other", "Production"),
  claim("network/mail", "line", "Production"),
  claim("release", "other", "Docs"),
  claim("identity/oidc", "line", "Stage"),
  claim("network/dns", "line", "Net"),
  claim("work/s3", "work", "Experiment"),
  claim("identity/sso", "line", "Iam"),
  claim("work/s9", "work", ""),
];
const order = ["Stage", "Production", "Skills", "Net", "Main", "Experiment", "Docs", "Iam", "Alpha", "Unassigned", "Beta", "Gamma", "Delta"];
const agents = ["Operator", "Skills", "Production", "Main", "Docs", "Stage", "Net", "Experiment", "Iam", "Alpha", "Beta", "Gamma", "Delta", "Stranger", "Unassigned", ""];
const swap = (list, a, b) => list.map((name) => (name === a ? b : name === b ? a : name));
const [FEW, MANY] = [20, 36];
const long = Array.from({length: MANY}, (_, at) => `A${at + 1}`);
const failure = (run) => {
  try {
    run();
    return "";
  } catch (error) {
    return error.name;
  }
};
import(pathToFileURL(process.argv[2]).href).then((lib) => {
  const of = (some, sorted, agent, parent, top) => Rank.of(lib, {claims: some, order: sorted, agent, parent}, top);
  const table = (some, sorted, top) => Object.fromEntries(agents.map((agent) => {
    const found = of(some, sorted, agent, "", top);
    return [agent, [found.level, found.label]];
  }));
  const colours = (some) => Object.fromEntries(agents.map((agent) => [agent, of(some, order, agent, "", FEW).colour]));
  const stage = of(claims, order, "Stage", "", FEW);
  const theme = (svg) => /data-theme="([^"]*)"/.exec(svg)[1];
  console.log(JSON.stringify({
    table: table(claims, order, FEW),
    many: table(claims, order, MANY),
    flat: table([], order, FEW),
    swapped: table(claims, swap(order, "Stage", "Production"), FEW),
    others: table(claims, swap(order, "Net", "Main"), FEW),
    operator: of(claims, order, "Operator", "", FEW),
    subagent: of(claims, order, "Explore", "Stage", FEW),
    stage,
    colours: colours(claims),
    reloaded: colours([...claims].reverse()),
    fixed: Rank.COLOURS,
    palette: Rank.PALETTE,
    badges: {rounded: Rank.badge(lib, stage, "", FEW), shield: Rank.badge(lib, stage, Rank.SHAPES.detail, FEW)},
    quiet: Rank.quiet(Rank.badge(lib, stage, Rank.SHAPES.detail, FEW)),
    digits: [35, 36, 1295, 1296].map((top) => Rank.digits(top)),
    themes: Array.from({length: 26}, (_, at) => ["", Rank.SHAPES.detail].map((shape) => theme(Rank.badge(lib, {level: at + 1, number: at, colour: Rank.PALETTE[0]}, shape, FEW)))).flat(),
    beyond: [of([], long, "A35", "", 1).label, of([], long, "A36", "", 1).label],
    untopped: failure(() => Rank.badge(lib, stage, "", undefined)),
  }));
});
"""
TABLE = {
    "Operator": [1, "0"],
    "Skills": [2, "3"],
    "Production": [3, "2"],
    "Main": [4, "5"],
    "Docs": [4, "7"],
    "Stage": [5, "1"],
    "Net": [6, "4"],
    "Experiment": [7, "6"],
    "Iam": [7, "8"],
    "Alpha": [9, "9"],
    "Beta": [10, "B"],
    "Gamma": [11, "C"],
    "Delta": [11, "D"],
    "Stranger": [11, "E"],
    "Unassigned": [26, "A"],
    "": [26, "E"],
}
NAIVE_DIGITS = "return Math.max(1, Math.ceil(Math.log(top) / Math.log(FORMAT.base)));"
EXACT_DIGITS = "return top.toString(FORMAT.base).length;"


def pin_breaks(folder: Path) -> list[str]:
    """Args:
        folder: a vendor/rank folder holding PIN.json and the files it names.

    Returns:
        the files whose sha256 differs from PIN.json, empty when every one matches.
    """
    pin = json.loads((folder / "PIN.json").read_text(encoding="utf-8"))
    return [name for name, digest in pin["files"].items() if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest]


class TestRankPin(unittest.TestCase):
    def test_the_vendored_library_matches_its_pin_at_rank_commit_8329576(self):
        self.assertEqual(pin_breaks(FOLDER), [])

    def test_negative_control_an_edited_copy_fails_the_pin(self):
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch)
            shutil.copytree(FOLDER, copy, dirs_exist_ok=True)
            (copy / LIBRARY.name).write_bytes(LIBRARY.read_bytes().replace(b'"General", "General"', b'"Generalissimo", "General"', 1))
            self.assertEqual(pin_breaks(copy), [LIBRARY.name])


class TestRankRoute(HubCase):
    def test_the_hub_serves_the_library_as_a_script_and_its_stylesheet_as_css(self):
        for name, kind in (("agent-rank-insignia.mjs", vendorfiles.SCRIPT_TYPE), ("agent-rank-insignia.css", vendorfiles.STYLE_TYPE)):
            with self.subTest(name=name):
                status, headers, body = self.get(f"/vendor/{name}")
                self.assertEqual((status, headers["content-type"], headers["content-security-policy"]), (200, kind, exchange.PLAIN_CSP))
                self.assertEqual(body, (FOLDER / name).read_bytes())

    def test_negative_control_the_pin_and_licence_are_not_served(self):
        for path in ("/vendor/PIN.json", "/vendor/LICENSE", "/vendor/rank", "/vendor/agent-rank-insignia.js"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path)[0], 404)


def model(old: str = "", new: str = "") -> dict:
    """Args:
        old: a text rank.js holds, "" to run it unchanged.
        new: what replaces old.

    Returns:
        What PROBE prints for rank.js with that change, run beside its organigram.js.
    """
    with tempfile.TemporaryDirectory() as scratch:
        source = RANK.read_text(encoding="utf-8")
        if old:
            assert old in source, old
            source = source.replace(old, new, 1)
        (Path(scratch) / RANK.name).write_text(source, encoding="utf-8")
        shutil.copy(RANK.with_name("organigram.js"), scratch)
        done = subprocess.run(["node", "-e", PROBE, str(Path(scratch) / RANK.name), str(LIBRARY)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestRankModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = model()

    def test_each_tier_owns_its_rank_group_and_the_agent_order_picks_the_level_inside_it(self):
        self.assertEqual(self.data["table"], TABLE)

    def test_twenty_agents_label_with_one_digit_and_thirty_six_with_two_on_every_badge(self):
        self.assertEqual({len(label) for _, label in self.data["table"].values()}, {1})
        self.assertEqual({len(label) for _, label in self.data["many"].values()}, {2})
        self.assertEqual({agent: level for agent, (level, _) in self.data["many"].items()}, {agent: level for agent, (level, _) in TABLE.items()})

    def test_the_digits_grow_at_36_and_1296_and_hold_at_35_and_1295(self):
        self.assertEqual(self.data["digits"], [1, 2, 2, 3])

    def test_negative_control_digits_from_the_rounded_up_logarithm_miss_a_boundary(self):
        with self.assertRaisesRegex(AssertionError, "RangeError: priority must be a non-negative integer that fits in 1 digit"):
            model(EXACT_DIGITS, NAIVE_DIGITS)

    def test_a_rank_beyond_the_given_top_widens_its_own_label_so_it_always_fits(self):
        self.assertEqual(self.data["beyond"], ["Z", "10"])

    def test_a_badge_without_a_top_fails_instead_of_guessing_its_digits(self):
        self.assertEqual(self.data["untopped"], "RangeError")

    def test_every_badge_of_every_level_and_shape_renders_in_the_legible_theme(self):
        self.assertEqual(set(self.data["themes"]), {"legible"})

    def test_negative_control_another_theme_is_caught(self):
        self.assertEqual(set(model('theme: "legible"', 'theme: "ceremonial"')["themes"]), {"ceremonial"})

    def test_negative_control_without_the_tiers_the_table_fails(self):
        flat = self.data["flat"]
        self.assertNotEqual(flat, TABLE)
        self.assertEqual([flat[agent][0] for agent in ("Skills", "Production", "Stage")], [11, 10, 9])

    def test_a_reorder_moves_the_label_and_keeps_the_level(self):
        swapped = self.data["swapped"]
        self.assertEqual((swapped["Stage"], swapped["Production"]), ([5, "2"], [3, "1"]))
        self.assertEqual({agent: level for agent, (level, _) in swapped.items()}, {agent: level for agent, (level, _) in TABLE.items()})

    def test_negative_control_a_reorder_of_two_others_leaves_the_label(self):
        others = self.data["others"]
        self.assertEqual(others["Stage"], TABLE["Stage"])
        self.assertEqual((others["Net"][1], others["Main"][1]), ("5", "4"))

    def test_the_operator_renders_0_at_level_1(self):
        operator = self.data["operator"]
        self.assertEqual((operator["level"], operator["number"], operator["label"]), (1, 0, "0"))
        self.assertEqual(operator["title"], "Level 1, General, priority 0, displayed as 0 in base 36")
        self.assertEqual(operator["colour"], self.data["fixed"]["operator"])

    def test_a_subagent_is_a_senior_sergeant_with_its_parents_number_and_colour(self):
        subagent, stage = self.data["subagent"], self.data["stage"]
        self.assertEqual((subagent["level"], subagent["label"], subagent["colour"]), (15, stage["label"], stage["colour"]))
        self.assertEqual(subagent["title"], "Level 15, Senior Sergeant, priority 1, displayed as 1 in base 36")

    def test_domains_keep_one_colour_each_across_a_reload_and_differ_from_each_other(self):
        colours, fixed = self.data["colours"], self.data["fixed"]
        self.assertEqual(colours, self.data["reloaded"])
        self.assertEqual(colours["Stage"], colours["Iam"])
        self.assertEqual(len({colours["Stage"], colours["Net"], colours["Experiment"]}), 3)
        self.assertTrue({colours["Stage"], colours["Net"], colours["Experiment"]} <= set(self.data["palette"]))
        self.assertEqual((colours["Skills"], colours["Production"], colours["Main"], colours["Alpha"], colours["Stranger"]), (fixed["chair"], fixed["staff"], fixed["staff"], fixed["none"], fixed["none"]))
        self.assertFalse(set(fixed.values()) & set(self.data["palette"]))

    def test_the_badge_is_an_svg_carrying_the_title_as_aria_label_rounded_by_default_and_a_shield_on_request(self):
        title = self.data["stage"]["title"]
        self.assertEqual(title, "Level 5, Colonel, priority 1, displayed as 1 in base 36")
        for shape, outline in (("rounded", f"{SVG}rect"), ("shield", f"{SVG}path")):
            with self.subTest(shape=shape):
                svg = ET.fromstring(self.data["badges"][shape])
                self.assertEqual(svg.tag, f"{SVG}svg")
                self.assertEqual((svg.get("aria-label"), svg.get("role"), svg.get("data-theme"), svg.get("data-base")), (title, "img", "legible", "36"))
                self.assertEqual(svg.find(f"{SVG}title").text, title)
                body = svg.find(f"{SVG}g[@class='rank-badge__body']")
                self.assertEqual((body.get("fill"), body[0].tag), (self.data["stage"]["colour"], outline))

    def test_a_quiet_badge_hands_its_title_to_its_holder_and_keeps_no_native_tooltip(self):
        quiet, loud = self.data["quiet"], ET.fromstring(self.data["badges"]["shield"])
        svg = ET.fromstring(quiet["svg"])
        self.assertEqual(quiet["title"], self.data["stage"]["title"])
        self.assertEqual((svg.find(f"{SVG}title"), svg.get("role"), svg.get("aria-label"), svg.get("aria-hidden")), (None, None, None, "true"))
        loud.remove(loud.find(f"{SVG}title"))
        for key in ("role", "aria-label"):
            loud.attrib.pop(key)
        svg.attrib.pop("aria-hidden")
        svg.attrib.pop("focusable")
        self.assertEqual(ET.tostring(svg), ET.tostring(loud))


if __name__ == "__main__":
    unittest.main()
