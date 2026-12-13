from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import FACES
from kvb_orchestrator import belts

TEMPLATES = Path(__file__).resolve().parents[1] / "orchestrator" / "templates"
RINGS = TEMPLATES / "avatarrings.js"
MATCH = TEMPLATES / "page-match.js"
STYLE = TEMPLATES / "style-agentmode.css"
PROBE = r"""
const R = require(process.argv[1]);
const CardTint = require(process.argv[2]);
const Faces = require(process.argv[4]);
const vm = require("vm");
class El {
  constructor(tag) { this.tag = tag; this.attrs = {}; this.kids = []; this.className = ""; this.ownerDocument = doc; this.style = {props: {}, setProperty(key, value) { this.props[key] = value; }}; }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  append(kid) { this.kids.push(kid); }
}
const doc = {createElement: (tag) => new El(tag)};
const look = (rings) => {
  const found = R.of(rings);
  return [found.priority, found.isolation, found.belt, found.tip];
};
const avatar = new El("span");
const blue = {id: "blue", label: "Blue"};
const wrapped = R.wrap(avatar, {priority: "absolute", isolation: "sandbox", belt: blue});
const quiet = R.wrap(new El("span"), {verdict: "accepted"}, false);
const background = {colour: "#888888", style: "dotted"};
const profiled = R.wrap(new El("span"), {priority: "Background", look: background, isolation: "vm"});
const preset = R.wrap(new El("span"), {priority: "absolute", look: {colour: "#aa0000", style: "dashed"}}, false);
const sandbox = {CardTint, out: {}};
vm.runInNewContext(process.argv[3], sandbox);
console.log(JSON.stringify({
  priorities: ["absolute", "flexible", "normal", "", "bogus"].map((priority) => look({priority})),
  isolations: ["none", "partly", "sandbox", "vm", "external", "unknown", "", "guarded"].map((isolation) => look({isolation})),
  belt: look({belt: blue}),
  verdict: look({verdict: "rejected"}),
  none: look(undefined),
  wrapped: {cls: wrapped.className, attrs: wrapped.attrs, kept: wrapped.kids[0] === avatar},
  quiet: {attrs: quiet.attrs},
  profiles: [look({priority: "Background", look: background}), look({priority: "Background"}), look({priority: "normal", look: background}), look({priority: "Background", look: {colour: "red", style: "dotted"}})],
  profiled: {attrs: profiled.attrs, props: profiled.style.props},
  preset: {attrs: preset.attrs, props: preset.style.props},
  shapes: Array.from({length: 400}, (_, index) => Faces.of(`id-${index}`)).map((face) => [face.parts[0], face.view]),
  fades: [vm.runInNewContext('agentFade("Skills")', sandbox), vm.runInNewContext('agentFade("-")', sandbox), vm.runInNewContext('agentFade("")', sandbox)],
  hue: CardTint.hueOf("Skills"),
}));
"""


def fade_source(match: str) -> str:
    found = re.search(r"^  const agentFade = .*;$", match, re.MULTILINE)
    if found is None:
        raise AssertionError(f"agentFade not found in {MATCH}")
    return found.group(0).replace("const agentFade", "var agentFade", 1)


def probe(rings: Path, match: str, faces: Path) -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(rings), str(TEMPLATES / "cardtint.js"), fade_source(match), str(faces)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def ring_edges(style: str, size: float) -> list[float]:
    """Args:
        style: the text of style-agentmode.css, real or mutated.
        size: the avatar's diameter in px.

    Returns:
        The radii in px, from the avatar's centre, at which the face ends and rings 1, 2 and 3 start and end, as the
        ::before rule's inset and gradient stops draw them.
    """
    rule = re.search(r"\.avatar-rings::before, \.avatar-rings::after \{[^}]*inset: -([\d.]+)%", style)
    stops = re.search(r"\.avatar-rings::before \{ background: radial-gradient\(closest-side, transparent ([\d.]+)%, var\(--ring-priority\) ([\d.]+)% ([\d.]+)%, var\(--ring-isolation\) ([\d.]+)% ([\d.]+)%, var\(--ring-belt\) ([\d.]+)% ([\d.]+)%", style)
    radius = size / 2 + size * float(rule.group(1)) / 100
    return [radius * float(stop) / 100 for stop in stops.groups()]


def covered(tag: str, disc: dict, view: str) -> bool:
    """Args:
        tag: the SVG tag of a face's first part, its backing disc.
        disc: its attributes.
        view: a view box "x y width height".

    Returns:
        Whether the circle the view box inscribes lies inside the disc, an ellipse centred on it, so a round avatar
        shows face to its edge.
    """
    x, y, width, height = (float(part) for part in view.split())
    if tag != "ellipse" or width != height:
        return False
    return width / 2 <= min(disc["rx"], disc["ry"]) and (x + width / 2, y + height / 2) == (disc["cx"], disc["cy"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAvatarRings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.match = MATCH.read_text(encoding="utf-8")
        cls.data = probe(RINGS, cls.match, FACES)

    def test_ring_one_is_the_priority_normal_absolute_or_flexible(self):
        self.assertEqual([found[0] for found in self.data["priorities"]], ["absolute", "flexible", "normal", "normal", "normal"])

    def test_ring_two_is_the_isolation_and_anything_unreported_is_unknown(self):
        self.assertEqual([found[1] for found in self.data["isolations"]], ["none", "partly", "sandbox", "vm", "external", "unknown", "unknown", "unknown"])
        self.assertEqual(self.data["isolations"][1][3], "Priority: normal · Isolation: partly guarded, one free path reaches the host · Belt: not known yet")

    def test_ring_three_is_the_belt_and_the_tooltip_names_all_three(self):
        self.assertEqual(self.data["belt"][2:], ["blue", "Priority: normal · Isolation: not reported · Belt: Blue"])
        self.assertEqual(self.data["none"], ["normal", "unknown", "", "Priority: normal · Isolation: not reported · Belt: not known yet"])

    def test_a_deck_verdict_leads_the_tooltip(self):
        self.assertEqual(self.data["verdict"][3], "Rejected · Priority: normal · Isolation: not reported · Belt: not known yet")

    def test_wrap_keeps_the_avatar_and_names_the_three_rings_in_the_quiet_tooltip_and_aria(self):
        wrapped = self.data["wrapped"]
        tip = "Priority: absolute · Isolation: sandbox (bubblewrap) · Belt: Blue"
        self.assertEqual((wrapped["cls"], wrapped["kept"]), ("avatar-rings", True))
        self.assertEqual(wrapped["attrs"], {"data-priority": "absolute", "data-isolation": "sandbox", "data-belt": "blue", "role": "img", "aria-label": tip, "data-tip": tip})
        self.assertEqual(self.data["quiet"]["attrs"], {"data-priority": "normal", "data-isolation": "unknown", "data-verdict": "accepted"})

    def test_an_own_profile_with_its_look_rings_in_its_colour_and_style_and_without_a_look_reads_normal(self):
        own, unknown, normal, bad = self.data["profiles"]
        self.assertEqual(own[0], "profile")
        self.assertTrue(own[3].startswith("Priority: Background · "), own)
        self.assertEqual([unknown[0], normal[0], bad[0]], ["normal", "normal", "normal"])
        self.assertEqual(self.data["profiled"]["props"], {"--ring-profile": "#888888"})
        self.assertEqual((self.data["profiled"]["attrs"]["data-priority"], self.data["profiled"]["attrs"]["data-ring-style"]), ("profile", "dotted"))

    def test_a_preset_wears_the_look_queue_py_lists_for_it(self):
        self.assertEqual(self.data["preset"]["attrs"], {"data-priority": "absolute", "data-ring-style": "dashed", "data-isolation": "unknown"})
        self.assertEqual(self.data["preset"]["props"], {"--ring-profile": "#aa0000"})

    def test_negative_control_a_helper_without_partly_shows_it_unknown(self):
        source = RINGS.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as scratch:
            mutated = Path(scratch) / "avatarrings.js"
            mutated.write_text(source.replace(' partly: "partly guarded, one free path reaches the host",', "", 1), encoding="utf-8")
            found = probe(mutated, self.match, FACES)
        self.assertEqual(found["isolations"][1][1], "unknown")


@unittest.skipUnless(shutil.which("node"), "no node")
class TestFaceFillsItsDisc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.match = MATCH.read_text(encoding="utf-8")
        cls.data = probe(RINGS, cls.match, FACES)

    def test_the_view_box_is_a_circle_inside_the_backing_disc_so_no_background_shows(self):
        for [tag, disc], view in self.data["shapes"]:
            with self.subTest(view=view):
                self.assertTrue(covered(tag, disc, view), (tag, disc, view))

    def test_negative_control_a_backing_disc_smaller_than_the_view_circle_leaves_a_band_around_every_face(self):
        source = FACES.read_text(encoding="utf-8")
        shrunk = source.replace("rx: SIZE / 2, ry: SIZE / 2,", "rx: SIZE / 2 - 2, ry: SIZE / 2 - 2,", 1)
        self.assertNotEqual(shrunk, source)
        with tempfile.TemporaryDirectory() as scratch:
            mutated = Path(scratch) / "faces.js"
            mutated.write_text(shrunk, encoding="utf-8")
            found = probe(RINGS, self.match, mutated)
        self.assertFalse(any(covered(tag, disc, view) for [tag, disc], view in found["shapes"]))


class TestRingGeometry(unittest.TestCase):
    def test_the_rings_touch_each_other_and_the_face_at_every_size_and_stay_one_px_wide(self):
        style = STYLE.read_text(encoding="utf-8")
        for size in (20, 26, 52, 72):
            face, start1, end1, start2, end2, start3, end3 = ring_edges(style, size)
            with self.subTest(size=size):
                self.assertAlmostEqual(face, size / 2, delta=0.5)
                self.assertAlmostEqual(start1, face, delta=0.5)
                self.assertAlmostEqual(start2, end1, delta=0.5)
                self.assertAlmostEqual(start3, end2, delta=0.5)
                self.assertGreaterEqual(min(end1 - start1, end2 - start2, end3 - start3), 1)

    def test_negative_control_a_gap_before_ring_one_is_caught(self):
        style = STYLE.read_text(encoding="utf-8").replace("transparent 62.5%, var(--ring-priority) 62.5%", "transparent 68%, var(--ring-priority) 68%", 1)
        _, start1, *_ = ring_edges(style, 52)
        self.assertGreater(abs(start1 - 26), 0.5)


def meets(name: str, value: str | None, element: dict[str, str]) -> bool:
    """Args:
        name: the data attribute of one selector condition, without the data- prefix.
        value: the value the condition asks for; None or "" when it asks only that the attribute is there.
        element: the data attributes of an .avatar-rings element, without the data- prefix.

    Returns:
        True where element carries the attribute with that value.
    """
    return name in element and (not value or element[name] == value)


def matches(selector: str, element: dict[str, str]) -> bool:
    """Args:
        selector: one rule selector of style-agentmode.css.
        element: the data attributes of an .avatar-rings element, without the data- prefix.

    Returns:
        True where the selector is .avatar-rings plus attribute conditions or :is() lists of them that element meets.
    """
    rest = selector.strip()
    if not rest.startswith(".avatar-rings"):
        return False
    rest = rest[len(".avatar-rings"):]
    condition = r'\[data-([\w-]+)(?:="(\w+)")?\]'
    while rest:
        plain = re.match(condition, rest)
        group = re.match(r":is\(([^)]*)\)", rest)
        if plain and meets(*plain.groups(), element):
            rest = rest[plain.end():]
        elif group and any(meets(name, value, element) for name, value in re.findall(condition, group.group(1))):
            rest = rest[group.end():]
        else:
            return False
    return True


def resolved(style: str, ring: str, element: dict[str, str]) -> str:
    """Args:
        style: the text of style-agentmode.css, real or mutated.
        ring: the custom property of one ring, such as --ring-isolation.
        element: the data attributes of an .avatar-rings element, without the data- prefix.

    Returns:
        The value the last matching rule of the cascade gives ring on element; AssertionError where a rule sets ring
        inside a nested block such as @media or with !important, which this reader does not resolve.
    """
    value = ""
    for selectors, body in re.findall(r"([^{}]+)\{([^}]*)\}", style):
        if ring in body and ("{" in body or "!important" in body):
            raise AssertionError(f"{ring} is set in a nested block or with !important under {selectors.strip()}")
        if any(matches(selector, element) for selector in re.split(r",(?![^(]*\))", selectors)) and re.search(rf"(?:^|[\s;]){ring}:", body):
            value = re.search(rf"(?:^|[\s;]){ring}:\s*([^;]+)", body).group(1).strip()
    return value


def ring_colours(style: str, ring: str, attribute: str) -> dict[str, str]:
    """Args:
        style: the text of style-agentmode.css, real or mutated.
        ring: the custom property of one ring, such as --ring-isolation.
        attribute: the data attribute that picks its colour, such as isolation.

    Returns:
        {value: colour} with the colour an element carrying only that value of attribute resolves ring to, for every value
        a rule of style names, "" mapping to the element without attribute.
    """
    values = sorted(set(re.findall(rf'\[data-{attribute}="(\w+)"\]', style)))
    found = {"": resolved(style, ring, {})}
    found.update({value: resolved(style, ring, {attribute: value}) for value in values})
    return found


class TestRingColours(unittest.TestCase):
    def setUp(self):
        self.style = STYLE.read_text(encoding="utf-8")

    def test_ring_one_normal_absolute_and_flexible_differ(self):
        colours = ring_colours(self.style, "--ring-priority", "priority")
        self.assertEqual(len({colours[""], colours["absolute"], colours["flexible"]}), 3, colours)

    def test_ring_two_has_one_colour_per_isolation_partly_like_none_and_unknown_the_default(self):
        colours = ring_colours(self.style, "--ring-isolation", "isolation")
        self.assertEqual(colours["partly"], colours["none"])
        shown = [colours[key] for key in ("none", "sandbox", "vm", "external", "")]
        self.assertEqual(len(set(shown)), len(shown), colours)
        self.assertNotIn("guarded", colours)
        self.assertNotIn("unknown", colours)

    def test_negative_control_a_partly_guarded_rule_dropped_from_red_falls_to_the_default(self):
        mutated = self.style.replace(':is([data-isolation="none"], [data-isolation="partly"])', '[data-isolation="none"]', 1)
        self.assertNotEqual(mutated, self.style)
        partly, default, none = (resolved(mutated, "--ring-isolation", element) for element in ({"isolation": "partly"}, {}, {"isolation": "none"}))
        self.assertEqual((partly == default, partly == none), (True, False))

    def test_ring_three_has_its_own_colour_for_every_belt_of_311(self):
        colours = ring_colours(self.style, "--ring-belt", "belt")
        names = [belt.lower() for belt in belts.BELTS]
        self.assertEqual(sorted(set(colours) - {""}), sorted(names))
        self.assertEqual(len({colours[name] for name in names}), len(names), colours)

    def test_negative_control_a_belt_without_its_rule_is_caught(self):
        mutated = re.sub(r'\.avatar-rings\[data-belt="blue"\] \{[^}]*\}\n', "", self.style, count=1)
        self.assertNotIn("blue", ring_colours(mutated, "--ring-belt", "belt"))

    def test_a_ring_set_in_a_media_block_or_with_important_stops_the_reader_instead_of_going_unseen(self):
        for extra in ('@media (min-width: 1px) { .avatar-rings[data-belt="blue"] { --ring-belt: red; } }', '.avatar-rings[data-belt="blue"] { --ring-belt: red !important; }'):
            with self.subTest(extra=extra), self.assertRaises(AssertionError):
                ring_colours(self.style + extra, "--ring-belt", "belt")


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMatchHeadFade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.match = MATCH.read_text(encoding="utf-8")
        cls.data = probe(RINGS, cls.match, FACES)

    def test_the_fade_takes_the_agent_hue_of_card_tint(self):
        self.assertEqual(self.data["fades"][0], f"hsl({self.data['hue']} 70% 55% / 0.78)")

    def test_a_card_without_an_agent_falls_back_to_the_neutral_tint_never_transparent(self):
        self.assertEqual(self.data["fades"][1:], ["color-mix(in srgb, var(--muted) 45%, transparent)"] * 2)

    def test_negative_control_a_transparent_fallback_fails(self):
        mutated = self.match.replace('"color-mix(in srgb, var(--muted) 45%, transparent)")', '"transparent")', 1)
        self.assertNotEqual(mutated, self.match)
        found = probe(RINGS, mutated, FACES)
        self.assertNotEqual(found["fades"][1], "color-mix(in srgb, var(--muted) 45%, transparent)")


if __name__ == "__main__":
    unittest.main()
