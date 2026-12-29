from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "orchestrator" / "templates" / "deckdots.js"
PROBE = """
const D = require(process.argv[1]);
const card = (id, kind, extra) => ({id, kind, title: `t-${id}`, agent: `agent-${id}`, ...extra});
const deal = [card("a", "commit"), card("b", "command", {blocked: "waits"}), card("c", "ask", {stale: true}), card("d", "rule")];
const name = (one) => one.kind.toUpperCase();
const done = [{card: card("x", "commit"), verdict: "accept"}, {card: card("y", "ask"), verdict: "reject"}, {card: card("z", "command"), verdict: "drop"}];
const many = Array.from({length: 45}, (_, i) => card(`m${i}`, "decision"));
const tokens = (found) => [...found.done, ...(found.current ? [found.current] : []), ...found.coming].map((one) => [one.id, one.ring, one.key, one.turn]);
const strip = D.strip(deal, ["c", "release", "d", "a", "b"], done, name, "release", 3, D.SIDE);
const glides = {
  fresh: D.glide(undefined, {x: 50, current: false}, 0, 400),
  stays: D.glide({x: 50, current: false}, {x: 50.4, current: false}, 0, 400),
  moves: D.glide({x: 200, current: true}, {x: 140, current: false}, 0, 400),
  skipped: D.glide({x: 200, current: true}, {x: 330, current: false}, 0, 400),
  pushed: D.glide({x: 260, current: false}, {x: 300, current: false}, 0, 400),
  exit: D.exit(300, 20),
};
console.log(JSON.stringify({
  strip, tokens: tokens(strip),
  front: D.strip(deal, ["a", "b", "c", "d"], [], name, "release", 0, D.SIDE),
  keyFront: D.strip(deal, ["release", "a", "b"], done.slice(0, 1), name, "release", 1, D.SIDE),
  many: D.strip(many, many.map((one) => one.id), [], name, "release", 0, D.SIDE),
  every: D.strip(many, many.map((one) => one.id), many.map((one) => ({card: one, verdict: "accept"})), name, "release", 0, Infinity),
  empty: D.strip([], [], [], name, "release", 0, D.SIDE),
  glides,
}));
"""


STRIP = MODULE.parent / "page-deckstrip.js"
GHOST_PROBE = r"""
const vm = require("vm");
const appended = [];
const removed = [];
const animated = [];
const rect = (left, top, width) => ({left, top, width, right: left + width, height: width, bottom: top + width});
const side ={getBoundingClientRect: () => ({left: 10, right: 410, top: 0, bottom: 30, width: 400, height: 30})};
const token = (card, left, top = 4) => ({dataset: {card}, closest: () => side, getBoundingClientRect: () => rect(left, top, 20), getAttribute: () => null, animate: (frames) => animated.push([card, frames])});
const ghostOf = (card) => ({card, attrs: {}, classes: [], style: {}, tabIndex: 0,
  classList: {add(name) { this.owner.classes.push(name); }}, removeAttribute(name) { this.attrs[name] = null; }, setAttribute(name, value) { this.attrs[name] = value; },
  animate(frames) { this.frames = frames; return {finished: Promise.resolve()}; }, remove() { removed.push(this.card); }});
const node = (card) => ({cloneNode: () => {
  const ghost = ghostOf(card);
  ghost.classList.owner = ghost;
  return ghost;
}});
const strip = {isConnected: true, animate: () => null, getBoundingClientRect: () => rect(10, 0, 400), querySelectorAll: () => [token("b", 150), token("c", 300), token("a", 60, 60)], append: (ghost) => appended.push(ghost)};
const spot = (card, left) => [card, {x: left + 10, current: false, box: rect(left, 4, 20), node: node(card)}];
const was = new Map([spot("a", 40), spot("b", 180), spot("c", 330), spot("d", 360)]);
const sandbox = {DeckDots: require(process.argv[2]), calm: {matches: false}, strip, was, vanish: (el) => el.remove()};
vm.runInNewContext(process.argv[1], sandbox);
vm.runInNewContext("glideStrip(strip, was)", sandbox);
setTimeout(() => console.log(JSON.stringify({
  ghosts: appended.map((ghost) => ({card: ghost.card, classes: ghost.classes, left: ghost.style.left, top: ghost.style.top, hidden: ghost.attrs["aria-hidden"], frames: ghost.frames})),
  removed, slid: animated.map(([card]) => card), exit: sandbox.DeckDots.exit(50, 10).frames,
})), 0);
"""


def ghosts(strip: str) -> dict:
    """Args:
        strip: the text of page-deckstrip.js, real or mutated.

    Returns:
        What glideStrip() did with a strip whose token d left from the right half and whose token a, from the left
        half, now sits on the side's hidden wrapped row (393).
    """
    found = "\n".join(re.search(rf"^  function {name}\(.*?^  }}$", strip, re.MULTILINE | re.DOTALL).group(0) for name in ("stripShown", "glideStrip"))
    done = subprocess.run(["node", "-e", GHOST_PROBE, found, str(MODULE)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def exit_end(data: dict) -> int:
    """Args:
        data: what PROBE found.

    Returns:
        Where the token of DeckDots.exit(300, 20) ends up, its centre x plus the last frame's shift.
    """
    return 300 + int(re.fullmatch(r"translateX\((-?\d+)px\)", data["glides"]["exit"]["frames"][-1]["transform"]).group(1))


def probe(module: Path) -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(module)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestDeckStrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe(MODULE)

    def test_tokens_run_decided_left_current_centre_coming_and_the_key_right_with_rings_by_verdict(self):
        self.assertEqual(self.data["tokens"], [
            ["x", "accepted", False, -1], ["y", "rejected", False, -1], ["z", "rejected", False, -1],
            ["c", "open", False, 0], ["release", "open", True, 1], ["d", "open", False, 2], ["a", "open", False, 3], ["b", "open", False, 4],
        ])
        self.assertTrue(self.data["strip"]["current"]["current"])
        self.assertEqual(self.data["strip"]["current"]["agent"], "agent-c")

    def test_blocked_and_stale_cards_are_marked_and_labelled(self):
        coming = {one["id"]: one for one in self.data["strip"]["coming"]}
        self.assertTrue(coming["b"]["blocked"])
        self.assertEqual(coming["b"]["label"], "t-b · agent-b · COMMAND: waits")
        self.assertTrue(self.data["strip"]["current"]["blocked"])
        self.assertEqual(self.data["strip"]["done"][0]["label"], "Accepted: t-x · agent-x · COMMIT")
        self.assertEqual(coming["release"]["label"], "Release card: 3 decisions wait for the release")

    def test_the_counts_live_only_in_the_tooltip_and_cards_behind_the_key_count_as_skipped(self):
        self.assertEqual(self.data["strip"]["counts"], {"accepted": 1, "rejected": 2, "skipped": 3, "coming": 0})
        self.assertEqual(self.data["strip"]["tip"], "1 accepted · 2 rejected · 3 skipped · 0 coming")
        self.assertEqual(self.data["front"]["counts"], {"accepted": 0, "rejected": 0, "skipped": 0, "coming": 3})

    def test_the_release_card_in_front_is_the_current_key_token(self):
        current = self.data["keyFront"]["current"]
        self.assertEqual((current["id"], current["key"], current["turn"], current["label"]), ("release", True, 0, "Release card: 1 decision waits for the release"))
        self.assertEqual([one["id"] for one in self.data["keyFront"]["coming"]], ["a", "b"])

    def test_negative_control_a_deck_without_the_release_card_has_no_key_token(self):
        found = self.data["front"]
        self.assertFalse(any(one["key"] for one in [found["current"], *found["coming"], *found["done"]]))
        self.assertEqual(found["current"]["id"], "a")

    def test_each_side_keeps_at_most_side_tokens_and_an_empty_deck_has_none(self):
        self.assertEqual((len(self.data["many"]["coming"]), self.data["many"]["current"]["id"]), (24, "m0"))
        self.assertEqual((self.data["empty"]["current"], self.data["empty"]["coming"], self.data["empty"]["done"]), (None, [], []))

    def test_a_side_without_a_limit_keeps_every_token(self):
        every = self.data["every"]
        self.assertEqual((len(every["done"]), len(every["coming"])), (45, 44))

    def test_a_skipped_card_wraps_out_left_and_back_in_from_the_right_while_others_slide(self):
        glides = self.data["glides"]
        self.assertEqual(glides["fresh"]["frames"][0]["opacity"], 0)
        self.assertIsNone(glides["stays"])
        self.assertEqual(glides["moves"]["frames"], [{"transform": "translateX(60px)"}, {"transform": "none"}])
        skipped = glides["skipped"]["frames"]
        self.assertEqual([frame["opacity"] for frame in skipped], [1, 0, 0, 1])
        self.assertEqual((skipped[1]["transform"], skipped[2]["transform"]), ("translateX(-370px)", "translateX(110px)"))
        self.assertEqual(glides["pushed"]["frames"], [{"transform": "translateX(-40px)"}, {"transform": "none"}])

    def test_a_leaving_token_slides_from_its_place_past_the_left_edge_and_fades_out(self):
        first, last = self.data["glides"]["exit"]["frames"]
        self.assertEqual(first, {"opacity": 1, "transform": "none"})
        self.assertEqual(last["opacity"], 0)
        self.assertLess(exit_end(self.data), 20)

    def test_negative_control_an_exit_that_stops_short_of_the_edge_leaves_the_token_inside(self):
        source = MODULE.read_text(encoding="utf-8")
        reach = "left - x - 40"
        self.assertIn(reach, source)
        with tempfile.TemporaryDirectory() as scratch:
            mutated = Path(scratch) / "deckdots.js"
            mutated.write_text(source.replace(reach, "left - x + 40", 1), encoding="utf-8")
            found = probe(mutated)
        self.assertGreaterEqual(exit_end(found), 20)

    def test_negative_control_without_the_current_check_a_pushed_token_would_wrap(self):
        source = MODULE.read_text(encoding="utf-8")
        guard = "if (was.current && !now.current && shift < 0) {"
        self.assertIn(guard, source)
        with tempfile.TemporaryDirectory() as scratch:
            mutated = Path(scratch) / "deckdots.js"
            mutated.write_text(source.replace(guard, "if (shift < 0) {", 1), encoding="utf-8")
            found = probe(mutated)
        self.assertEqual(len(found["glides"]["pushed"]["frames"]), 4)

    def test_negative_control_a_reject_ring_for_every_verdict_breaks_the_green_accept(self):
        source = MODULE.read_text(encoding="utf-8")
        rings = 'const RINGS = {accept: "accepted", reject: "rejected", drop: "rejected"};'
        self.assertIn(rings, source)
        with tempfile.TemporaryDirectory() as scratch:
            mutated = Path(scratch) / "deckdots.js"
            mutated.write_text(source.replace(rings, re.sub(r'"accepted"', '"rejected"', rings), 1), encoding="utf-8")
            found = probe(mutated)
        self.assertNotEqual(found["tokens"][0], ["x", "accepted", False, -1])


TOKEN_PROBE = r"""
const vm = require("vm");
const made = [];
const h = (tag, attrs, ...kids) => ({tag, attrs: attrs || {}, kids});
const ringedFace = (agent, big, look) => {
  made.push(look);
  return {tag: "face", getAttribute: () => null, querySelector: () => null};
};
const sandbox = {h, ringedFace, AvatarBadge: {SIZES: {small: 26}}, revealed: (text) => text, toFront: () => null, drawMatch: () => null, MATCH_KINDS: {}, GitHubInbox: {KINDS: {}}, RELEASE: "release"};
vm.runInNewContext(process.argv[1] + "; out = [deckToken({id: 'a', agent: 'x', ring: 'accepted', turn: -1, label: 'Accepted: t'}), deckToken({id: 'b', agent: 'y', ring: 'open', turn: 2, label: 't'})]", sandbox);
console.log(JSON.stringify({made, out: sandbox.out.map((one) => ({ring: one.attrs["data-ring"], label: one.attrs["aria-label"]}))}));
"""


def tokens(strip: str) -> dict:
    """Args:
        strip: the text of page-deckstrip.js, real or mutated.

    Returns:
        The rings every agent token asked ringedFace() for, and the ring and label of the two tokens built.
    """
    found = re.search(r"^  function deckToken\(.*?^  }$", strip, re.MULTILINE | re.DOTALL).group(0)
    done = subprocess.run(["node", "-e", TOKEN_PROBE, found], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStripNoVerdictDot(unittest.TestCase):
    def test_strip_avatars_ask_for_no_verdict_dot_and_keep_the_ring_and_the_verdict_label(self):
        found = tokens(STRIP.read_text(encoding="utf-8"))
        self.assertTrue(all("rings" not in look for look in found["made"]), found)
        self.assertEqual(found["out"], [{"ring": "accepted", "label": "Accepted: t"}, {"ring": "open", "label": "t"}])

    def test_strip_avatars_ask_for_the_plate_size(self):
        found = tokens(STRIP.read_text(encoding="utf-8"))
        self.assertEqual([look["px"] for look in found["made"]], [26, 26])

    def test_negative_control_a_strip_avatar_without_the_plate_size_is_caught(self):
        source = STRIP.read_text(encoding="utf-8").replace("{named: false, px: AvatarBadge.SIZES.small}", "{named: false}", 1)
        self.assertNotEqual(source, STRIP.read_text(encoding="utf-8"))
        self.assertNotIn("px", tokens(source)["made"][0])

    def test_negative_control_the_verdict_rings_of_the_base_bring_the_dot_back(self):
        source = STRIP.read_text(encoding="utf-8").replace("{named: false, px", "{rings: {verdict: one.ring}, named: false, px", 1)
        found = tokens(source)
        self.assertTrue(any("rings" in look for look in found["made"]), found)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStripExit(unittest.TestCase):
    def test_a_token_wrapped_out_of_view_from_the_left_half_leaves_past_the_left_edge_as_a_copy_and_never_slides(self):
        found = ghosts(STRIP.read_text(encoding="utf-8"))
        self.assertEqual([(ghost["card"], ghost["left"], ghost["top"], ghost["hidden"]) for ghost in found["ghosts"]], [("a", "30px", "4px", "true")])
        self.assertIn("match-deck-ghost", found["ghosts"][0]["classes"])
        self.assertEqual(found["ghosts"][0]["frames"], found["exit"])
        self.assertEqual(found["removed"], ["a"])
        self.assertEqual(found["slid"], ["b", "c"])

    def test_negative_control_without_the_shown_check_a_wrapped_token_slides_on_its_hidden_row(self):
        source = STRIP.read_text(encoding="utf-8")
        shown = '[...strip.querySelectorAll(".match-deck-token")].filter(stripShown).forEach'
        self.assertIn(shown, source)
        found = ghosts(source.replace(shown, 'strip.querySelectorAll(".match-deck-token").forEach', 1))
        self.assertEqual((found["ghosts"], found["slid"]), ([], ["b", "c", "a"]))

    def test_negative_control_without_the_exit_a_leaving_token_just_vanishes(self):
        source = STRIP.read_text(encoding="utf-8")
        guard = "!kept.has(id) && spot.node && spot.x < edge.left + edge.width / 2"
        self.assertIn(guard, source)
        self.assertEqual(ghosts(source.replace(guard, "false", 1))["ghosts"], [])


if __name__ == "__main__":
    unittest.main()
