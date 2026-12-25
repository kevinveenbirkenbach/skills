from __future__ import annotations

import itertools
import json
import math
import re
import subprocess
import unittest
from pathlib import Path

from hub_support import HUB
from test_hub_bubbles import PAGE_HEAD

BUBBLES = HUB / "templates" / "bubbles.js"
SPEECH = HUB / "templates" / "page-speech.js"
LAYER = HUB / "templates" / "page-bubbles.js"
STYLE = HUB / "templates" / "style-bubbles.css"
RAISED = '.speech-bubble[data-state="speaking"]:not(.leaving)'
WINDOWS = ((1920, 1080), (1366, 768), (390, 844))
REACH = 34
FACE = 26
GEOMETRY_PROBE = """
const B = require(process.argv[1]);
const windows = JSON.parse(process.argv[2]);
const [reach, face] = JSON.parse(process.argv[3]);
const front = reach + face;
const avatar = (middle) => ({left: middle.x - face / 2, top: middle.y + front - face / 2, width: face, height: face});
const sizes = [{width: 120, height: 40}, {width: 280, height: 150}];
console.log(JSON.stringify({
  rings: Array.from({length: 8}, (_, index) => B.ring(index + 1, reach)),
  rows: Array.from({length: 8}, (_, index) => B.row(index + 1, face + 6, front)),
  tail: B.TAIL,
  edge: B.EDGE,
  windows: windows.map(([width, height]) => {
    const viewport = {width, height};
    return [width - 180, width - 34].map((left) => {
      const middle = B.orbit({left, top: 8, width: 32, height: 32}, reach + face / 2, viewport);
      const anchor = avatar(middle);
      return {width, height, middle, anchor, spots: sizes.map((size) => ({size, spot: B.place(anchor, size, viewport)}))};
    });
  }).flat(),
  refused: {
    none: B.place(null, sizes[0], {width: 1366, height: 768}),
    flat: B.place({left: 100, top: 100, width: 0, height: 0}, sizes[0], {width: 1366, height: 768}),
    low: B.place({left: 100, top: 740, width: 26, height: 26}, sizes[0], {width: 1366, height: 768}),
    icon: B.orbit({left: 0, top: 0, width: 0, height: 0}, reach, {width: 1366, height: 768}),
    gone: B.orbit(null, reach, {width: 1366, height: 768}),
  },
}));
"""
PAGE_PROBE = PAGE_HEAD + """
const settle = async () => {
  for (let round = 0; round < 8; round += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
};
const part = () => ({gain: {value: 0, setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {}}, frequency: {}, Q: {}, connect: (next) => next});
function page(still, drawn) {
  const layer = orbitLayer();
  const toggle = new Node({});
  toggle.getBoundingClientRect = () => (drawn ? {left: 1186, top: 8, width: 32, height: 32} : {left: 0, top: 0, width: 0, height: 0});
  const out = {stops: 0, made: []};
  const audio = {
    sampleRate: 8000, currentTime: 0, destination: {},
    createBuffer: (channels, frames) => ({getChannelData: () => new Float32Array(frames)}), createBiquadFilter: part, createGain: part,
    createBufferSource: () => ({...part(), addEventListener: () => null, start: () => null, stop: (when) => {
      if (when === undefined) {
        out.stops += 1;
      }
    }}),
  };
  const context = {
    Bubbles, out, settings: {bubbles: true}, radioSet: {}, SPEECH_QUEUE: 9, SPEECH_QUIET: 0, SOUND_SLACK: 2, Date, calm: {matches: still},
    speech: {pending: [], busy: false, current: null, loading: null, item: null, source: null, timer: 0, warned: 0},
    document: {getElementById: (id) => (id === "bubbles" ? layer : toggle), querySelectorAll: () => [], fonts: {add: () => null}},
    window: {innerWidth: 1366, innerHeight: 768, requestAnimationFrame: () => 1, cancelAnimationFrame: () => null, setTimeout: () => 0, clearTimeout: () => null},
    performance: {now: () => 1000},
    showText: (node, text) => { node.textContent = text; },
    h: (tag, attrs, ...children) => {
      const node = new Node(attrs);
      node.append(...children);
      if (node.classes.has("speech-bubble")) {
        out.made.push(node);
      }
      return node;
    },
    face: (who) => new Node({class: "avatar", "data-face": who}), ringedFace: (who) => new Node({class: "avatar", "data-face": who}), notice: (spec) => noticeStub(context)(spec), vanish: (node) => node.remove(),
    nameOf: (key) => `Agent ${key}`, fixed: (value) => value.toFixed(1), FontFace: class {}, toast: () => null, context: () => audio, duck: () => null, drawSpeaker: () => null,
    Voice: {fresh: (pending) => pending, enqueue: (pending, next) => [...pending, next], loudness: () => 1}, state: {now: 0},
    RadioSet: {KEYED: ["morse", "gibberlink"], FALLBACKS: ["gibberlink", "morse", "burst"], burst: (gain) => ({gain, seconds: 0.6, frequency: 1800, q: 0.9})},
  };
  vm.createContext(context);
  vm.runInContext(code, context);
  const run = (script) => vm.runInContext(script, context);
  const faces = () => layer.querySelectorAll(".orbit-face").filter((node) => !node.classes.has("leaving"));
  const ring = () => faces().map((node) => ({
    who: node.dataset.who, front: node.dataset.front, home: node.parentElement.classes.has("orbit-ring") ? "ring" : "front",
    x: parseFloat(node.style.props["--x"]), y: parseFloat(node.style.props["--y"]), label: node.attrs["aria-label"], tag: node.attrs.type,
  })).sort((one, two) => one.who.localeCompare(two.who));
  const live = () => out.made.filter((node) => node.parentElement && !node.classes.has("leaving") && !node.dataset.vanishing);
  const bubble = () => live().map((node) => ({
    who: node.dataset.who, state: node.dataset.state, anchored: node.dataset.anchored, words: Number(node.dataset.words), text: node.querySelector(".bubble-words").textContent,
    left: parseFloat(node.style.left), top: parseFloat(node.style.top), tail: parseFloat(node.style.props["--tail"]),
  }));
  const click = (who) => faces().find((node) => node.dataset.who === who).attrs.on.click();
  const close = (who) => live().find((node) => node.dataset.who === who).querySelector(".notice-close").run();
  const state = () => ({
    current: context.speech.current ? context.speech.current.who : null, pending: context.speech.pending.map((item) => item.who), stops: out.stops,
    quiet: run("bubbles.quiet.map((item) => item.who)"), waiting: run("bubbles.waiting.map((item) => item.who)"), hidden: layer.querySelector(".bubble-orbit").hidden,
  });
  return {context, run, ring, bubble, click, close, state};
}
const sounded = (who) => ({who, line: `${who} disk almost full`, words: [who, "disk", "almost", "full"], steps: [{kind: "burst"}], tone: "direct"});
const quiet = (who) => ({who, line: `${who} docs green`, words: [who, "docs", "green"], quiet: true});
async function scene(still, drawn) {
  const at = page(still, drawn);
  at.run(`quietBubbles([${JSON.stringify(quiet("D"))}], 0);`);
  at.context.say(sounded("A"), sounded("B"), sounded("C"));
  await settle();
  const first = {ring: at.ring(), bubbles: at.bubble(), state: at.state()};
  if (!drawn) {
    return {first};
  }
  at.click("B");
  const picked = {ring: at.ring(), bubbles: at.bubble(), state: at.state()};
  at.close("B");
  const closed = {ring: at.ring(), bubbles: at.bubble(), state: at.state()};
  at.click("D");
  const quietPick = {ring: at.ring(), bubbles: at.bubble(), state: at.state()};
  return {first, picked, closed, quietPick};
}
(async () => {
  console.log(JSON.stringify({moving: await scene(false, true), still: await scene(true, true), hidden: await scene(false, false)}));
})();
"""


def rules(style: Path = STYLE) -> dict[str, dict[str, str]]:
    """
    Args:
        style: the stylesheet to parse.

    Returns:
        Each selector's declarations outside @media blocks.
    """
    css = style.read_text(encoding="utf-8")
    top = re.sub(r"@media[^{]*\{.*?\n\}", "", css, flags=re.DOTALL)
    top = re.sub(r"@keyframes[^{]*\{[^{}]*\{[^{}]*\}\s*\}", "", top)
    found: dict[str, dict[str, str]] = {}
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", top):
        declarations = dict(tuple(part.strip() for part in line.split(":", 1)) for line in body.split(";") if ":" in line)
        for selector in selectors.split(","):
            found.setdefault(selector.strip(), {}).update(declarations)
    return found


def probe(script: str, *args: str) -> dict:
    """
    Args:
        script: the node probe to run.
        args: its arguments after the script.

    Returns:
        The JSON the probe printed.
    """
    done = subprocess.run(["node", "-e", script, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestSpeakingBubbleInFront(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = rules()

    def test_only_the_speaking_bubble_that_is_not_leaving_rises_above_the_others(self):
        raised = {selector: declared["z-index"] for selector, declared in self.rules.items() if ".speech-bubble" in selector and "z-index" in declared}
        self.assertEqual(raised, {RAISED: "1"})

    def test_the_tail_is_drawn_by_the_bubble_itself_at_its_top(self):
        self.assertEqual(self.rules[".speech-bubble"]["position"], "absolute")
        for tail in (".speech-bubble::before", ".speech-bubble::after"):
            with self.subTest(tail=tail):
                self.assertEqual((self.rules[tail]["content"], self.rules[tail]["bottom"]), ('""', "100%"))
                self.assertNotIn("z-index", self.rules[tail])

    def test_the_ring_and_the_bubble_share_the_one_stacking_context_of_the_layer_and_only_the_avatars_take_clicks(self):
        self.assertEqual((self.rules[".bubbles"]["position"], self.rules[".bubbles"]["z-index"], self.rules[".bubbles"]["pointer-events"]), ("fixed", "20", "none"))
        self.assertEqual(self.rules[".orbit-face"]["pointer-events"], "auto")
        self.assertEqual(self.rules[".orbit-face.leaving"]["pointer-events"], "none")
        self.assertEqual(self.rules['.speech-bubble[data-anchored="false"]']["visibility"], "hidden")


class TestOrbitGeometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe(GEOMETRY_PROBE, str(BUBBLES), json.dumps(WINDOWS), json.dumps([REACH, FACE]))

    def test_one_to_eight_speakers_stand_evenly_on_the_lower_half_ring_never_over_the_icon(self):
        for spots in self.data["rings"]:
            with self.subTest(count=len(spots)):
                for spot in spots:
                    self.assertAlmostEqual(math.hypot(spot["x"], spot["y"]), REACH, delta=0.1)
                    self.assertGreater(spot["y"], 0)
                turns = sorted(math.atan2(spot["x"], -spot["y"]) % (2 * math.pi) for spot in spots)
                gaps = [later - earlier for earlier, later in itertools.pairwise(turns)]
                for gap in gaps:
                    self.assertAlmostEqual(gap, gaps[0], delta=0.01)

    def test_under_reduced_motion_the_speakers_stand_still_in_one_row_without_overlap(self):
        for spots in self.data["rows"]:
            with self.subTest(count=len(spots)):
                self.assertEqual({spot["y"] for spot in spots}, {REACH + FACE})
                xs = [spot["x"] for spot in spots]
                self.assertEqual(xs, sorted(xs, reverse=True))
                self.assertTrue(all(earlier - later >= FACE for earlier, later in zip([0, *xs], xs)), xs)

    def test_the_ring_stays_inside_the_window_beside_an_icon_at_the_edge(self):
        for found in self.data["windows"]:
            with self.subTest(width=found["width"], middle=found["middle"]):
                for spot in self.data["rings"][-1]:
                    x, y = found["middle"]["x"] + spot["x"], found["middle"]["y"] + spot["y"]
                    self.assertTrue(0 <= x - FACE / 2 and x + FACE / 2 <= found["width"] and 0 <= y - FACE / 2, (x, y))

    def test_the_bubble_opens_below_its_avatar_with_the_tail_on_it_fully_inside_the_window(self):
        edge, tail = self.data["edge"], self.data["tail"]
        for found in self.data["windows"]:
            anchor = found["anchor"]
            for case in found["spots"]:
                spot, size = case["spot"], case["size"]
                with self.subTest(width=found["width"], size=size, middle=found["middle"]):
                    self.assertIsNotNone(spot)
                    self.assertTrue(edge <= spot["left"] and spot["left"] + size["width"] <= found["width"] - edge, spot)
                    self.assertTrue(0 <= spot["top"] and spot["top"] + size["height"] <= found["height"] - edge, spot)
                    self.assertAlmostEqual(spot["top"] - tail, anchor["top"] + anchor["height"], delta=0.1)
                    self.assertAlmostEqual(spot["left"] + spot["tail"], anchor["left"] + anchor["width"] / 2, delta=0.1)

    def test_negative_control_a_bubble_without_a_drawn_anchor_or_room_below_it_is_refused(self):
        self.assertEqual(self.data["refused"], {"none": None, "flat": None, "low": None, "icon": None, "gone": None})


class TestOrbitPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe(PAGE_PROBE, str(BUBBLES), str(SPEECH), str(LAYER))

    def test_every_waiting_speaker_circles_the_icon_once_and_the_speaker_stands_at_the_front(self):
        ring = self.data["moving"]["first"]["ring"]
        self.assertEqual([(face["who"], face["front"], face["home"]) for face in ring], [("A", "true", "front"), ("B", "false", "ring"), ("C", "false", "ring"), ("D", "false", "ring")])
        self.assertEqual((ring[0]["x"], ring[0]["y"]), (0, REACH + FACE))
        for face in ring[1:]:
            with self.subTest(who=face["who"]):
                self.assertAlmostEqual(math.hypot(face["x"], face["y"]), REACH, delta=0.1)
        for face in ring:
            with self.subTest(who=face["who"]):
                self.assertEqual((face["tag"], face["label"]), ("button", f"Agent {face['who']}: show the message"))

    def test_under_reduced_motion_the_waiting_speakers_stand_in_a_row(self):
        ring = self.data["still"]["first"]["ring"]
        self.assertEqual([(face["who"], face["y"]) for face in ring], [("A", REACH + FACE), ("B", REACH + FACE), ("C", REACH + FACE), ("D", REACH + FACE)])
        self.assertEqual([face["x"] for face in ring], [0, -(FACE + 6), -2 * (FACE + 6), -3 * (FACE + 6)])

    def test_one_bubble_shows_the_speaker_anchored_and_a_silent_bubble_waits_in_the_ring_while_a_row_sounds(self):
        first = self.data["moving"]["first"]
        self.assertEqual([(bubble["who"], bubble["state"], bubble["anchored"]) for bubble in first["bubbles"]], [("A", "speaking", "true")])
        self.assertEqual((first["state"]["quiet"], first["state"]["waiting"]), ([], ["D"]))
        bubble = first["bubbles"][0]
        self.assertGreaterEqual(bubble["left"], 8)
        self.assertEqual(bubble["top"], 8 + 32 + 10)

    def test_negative_control_without_a_drawn_icon_no_ring_shows_and_the_bubble_stays_unanchored(self):
        first = self.data["hidden"]["first"]
        self.assertTrue(first["state"]["hidden"])
        self.assertEqual([(bubble["who"], bubble["anchored"]) for bubble in first["bubbles"]], [("A", "false")])

    def test_a_click_on_a_queued_speaker_shows_its_whole_message_at_once_and_leaves_the_audio_queue_alone(self):
        picked = self.data["moving"]["picked"]
        self.assertEqual([(bubble["who"], bubble["state"], bubble["anchored"], bubble["words"], bubble["text"]) for bubble in picked["bubbles"]], [("B", "picked", "true", 4, "B disk almost full")])
        self.assertEqual((picked["state"]["current"], picked["state"]["pending"], picked["state"]["stops"]), ("A", ["B", "C"], 0))
        self.assertEqual([face["who"] for face in picked["ring"] if face["front"] == "true"], ["B"])

    def test_closing_a_picked_message_skips_it_and_the_speaker_returns_to_the_front(self):
        closed = self.data["moving"]["closed"]
        self.assertEqual((closed["state"]["current"], closed["state"]["pending"], closed["state"]["stops"]), ("A", ["C"], 0))
        self.assertEqual([(bubble["who"], bubble["state"]) for bubble in closed["bubbles"]], [("A", "speaking")])
        self.assertEqual([face["who"] for face in closed["ring"]], ["A", "C", "D"])

    def test_a_click_on_a_waiting_silent_bubble_starts_it_in_full_at_the_front(self):
        found = self.data["moving"]["quietPick"]
        self.assertEqual((found["state"]["quiet"], found["state"]["waiting"]), (["D"], []))
        self.assertEqual([(bubble["who"], bubble["state"], bubble["words"]) for bubble in found["bubbles"]], [("D", "quiet", 3)])


if __name__ == "__main__":
    unittest.main()
