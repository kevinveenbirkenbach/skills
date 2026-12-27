from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hub_case import HubCase
from hub_support import HUB, signing
from kvb_orchestrator import belts as belt_module
from kvb_orchestrator import humans
from kvb_orchestrator.belts import (
    AGENTS,
    BELTS,
    HUMANS,
    BeltBook,
    Member,
    agent_key,
    belts,
    standing,
)
from test_hub_avatar_rings import ring_edges

TEMPLATES = HUB / "templates"
RINGS = TEMPLATES / "avatarrings.js"
STYLE = TEMPLATES / "style-agentmode.css"
NAMES = list(BELTS)
FACTS = [
    {"priority": {"label": "Absolute", "at": 1, "of": 3, "rank": 3, "ranks": 14}, "isolation": {"isolation": "sandbox", "probe": ""},
     "belt": {"held": {"belt": "Brown", "pool": "agents", "score": 1120, "override": False, "below": 10, "members": 14, "next": "Red", "above": 1400}, "names": NAMES}},
    {"priority": {"label": "Background", "at": 3, "of": 4, "rank": 0, "ranks": 5}, "isolation": {"isolation": "vm", "probe": "blocked"},
     "belt": {"held": {"belt": "Black", "pool": "agents", "score": 12.5, "override": True, "below": 4, "members": 5, "next": None, "above": None}, "names": NAMES}},
    {"priority": {"label": "Normal", "at": 0, "of": 3, "rank": 1, "ranks": 1}, "isolation": {"isolation": "external", "probe": ""}, "belt": {"held": None, "names": NAMES}},
    {"priority": {"label": "Flexible", "at": 2, "of": 3, "rank": 2, "ranks": 2}, "isolation": {"isolation": "bogus", "probe": ""},
     "belt": {"held": {"belt": "Blue", "pool": "agents", "score": None, "override": True}, "names": NAMES}},
    {"priority": {"label": "Normal", "at": 3, "of": 3, "rank": 2, "ranks": 2}, "isolation": {"isolation": "partly", "probe": "writable"},
     "belt": {"held": {"belt": "White", "pool": "agents", "score": 3, "override": False, "partial": True, "below": 0, "members": 1, "next": None, "above": None}, "names": NAMES}},
]
TIPS = [
    ["Priority Absolute, profile 1 of 3 · rank 3 of 14", "Isolation orange: sandbox (bubblewrap); yellow needs an own VM or container", "Belt Brown, 7 of 9 · top 29 % of 14 agents · 1120 points, Red above 1400"],
    ["Priority Background, profile 3 of 4 · not ranked", "Isolation yellow: own VM or container, probe blocked; green needs a run outside this host", "Belt Black (override), 9 of 9 · top 20 % of 5 agents · 12.5 points, the top belt"],
    ["Priority Normal · rank 1 of 1", "Isolation green: external; no level above green", "Belt not known yet"],
    ["Priority Flexible, profile 2 of 3 · rank 2 of 2", "Isolation grey: not reported; its hook reports it at the agent's next stop", "Belt Blue (override), 5 of 9 · not ranked by score"],
    ["Priority Normal, profile 3 of 3 · rank 2 of 2", "Isolation red: partly guarded, one free path reaches the host, probe writable; orange needs a sandbox (bubblewrap)", "Belt White (last known), 1 of 9 · alone among the agents · 3 points"],
]
PROBE = r"""
const R = require(process.argv[1]);
class El {
  constructor(tag) { Object.assign(this, {tag, attrs: {}, kids: [], className: "", ownerDocument: doc, style: {setProperty() {}}}); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  append(...kids) { this.kids.push(...kids); }
  prepend(...kids) { this.kids.unshift(...kids); }
}
const doc = {createElement: (tag) => new El(tag)};
const face = new El("span");
const box = R.hits(R.wrap(face, {priority: "absolute"}), ["one", "two", "three"], "Alpha");
console.log(JSON.stringify({
  tips: JSON.parse(process.argv[2]).map((facts) => R.tips(facts)),
  rings: R.RINGS,
  hits: box.kids.slice(0, -1).map((kid) => ({cls: kid.className, attrs: kid.attrs})),
  last: box.kids[box.kids.length - 1] === face,
}));
"""


def probed(rings: Path = RINGS) -> dict:
    """Args:
        rings: avatarrings.js, or a changed copy for a negative control.

    Returns:
        What PROBE reads from it: the ring tooltips of FACTS and the hit discs hits() lays into a wrapped avatar.
    """
    done = subprocess.run(["node", "-e", PROBE, str(rings), json.dumps(FACTS)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def mutated(old: str, new: str) -> dict:
    """Returns:
        probed() over avatarrings.js with old replaced by new, which must occur in it.
    """
    source = RINGS.read_text(encoding="utf-8")
    assert old in source, old
    with tempfile.TemporaryDirectory() as scratch:
        copy = Path(scratch) / "avatarrings.js"
        copy.write_text(source.replace(old, new, 1), encoding="utf-8")
        return probed(copy)


def hit_reach(style: str) -> dict[str, float]:
    """Returns:
        The radius of each ring's hit disc in avatar diameters, from the inset of its .ring-hit rule.
    """
    found = {}
    for ring in ("priority", "isolation", "belt"):
        rule = style.split(f'.avatar-rings > .ring-hit[data-avatar-ring="{ring}"] {{ inset: -', 1)[1]
        found[ring] = 0.5 + float(rule.split("%", 1)[0]) / 100
    return found


def ring_at(style: str, order: list[str], distance: float) -> str:
    """Args:
        style: the text of style-agentmode.css, real or mutated.
        order: the rings' hit discs in document order, the first painted lowest, as hits() lays them.
        distance: a point's distance from the avatar's centre in avatar diameters.

    Returns:
        Which ring a point of the agent dialog's avatar hits: "face" inside the avatar's own disc, which sits above
        every hit disc, else the topmost hit disc reaching the point, "" past them all.
    """
    if distance < 0.5:
        return "face"
    reach = hit_reach(style)
    covering = [ring for ring in order if distance <= reach[ring]]
    return covering[-1] if covering else ""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestRingTips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_each_ring_names_its_meaning_value_and_standing_from_the_fixture(self):
        self.assertEqual(self.data["tips"], TIPS)

    def test_negative_control_a_ladder_without_the_step_above_yellow_is_caught(self):
        data = mutated('vm: ["yellow", "external"]', 'vm: ["yellow", ""]')
        self.assertNotEqual(data["tips"][1][1], TIPS[1][1])

    def test_negative_control_a_belt_tip_without_its_override_mark_is_caught(self):
        data = mutated('held.override ? " (override)"', 'false ? " (override)"')
        self.assertNotIn("(override)", data["tips"][1][2])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestRingHits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()
        cls.style = STYLE.read_text(encoding="utf-8")

    def order(self, data: dict) -> list[str]:
        return [hit["attrs"]["data-avatar-ring"] for hit in data["hits"]]

    def test_hits_lays_one_quiet_disc_per_ring_outermost_first_before_the_avatar(self):
        self.assertEqual(self.order(self.data), ["belt", "isolation", "priority"])
        self.assertTrue(self.data["last"])
        tips = {"priority": "one", "isolation": "two", "belt": "three"}
        for hit in self.data["hits"]:
            with self.subTest(ring=hit["attrs"]["data-avatar-ring"]):
                self.assertEqual(hit["cls"], "ring-hit")
                self.assertEqual(hit["attrs"], {"data-avatar-ring": hit["attrs"]["data-avatar-ring"], "data-ring-agent": "Alpha", "data-tip": tips[hit["attrs"]["data-avatar-ring"]], "aria-hidden": "true"})

    def test_a_point_hits_the_ring_whose_drawn_band_holds_it_the_face_inside_and_nothing_outside(self):
        for size in (52, 96):
            face, *edges = ring_edges(self.style, size)
            bands = list(zip(edges[::2], edges[1::2], strict=True))
            with self.subTest(size=size):
                self.assertEqual(ring_at(self.style, self.order(self.data), (face - 1) / size), "face")
                for ring, (start, end) in zip(self.data["rings"], bands, strict=True):
                    for radius in (start + 0.25, (start + end) / 2, end - 0.25):
                        self.assertEqual(ring_at(self.style, self.order(self.data), radius / size), ring, (ring, radius))
                self.assertEqual(ring_at(self.style, self.order(self.data), (bands[-1][1] + 0.25) / size), "")

    def test_negative_control_discs_laid_innermost_first_hand_every_band_to_ring_three(self):
        data = mutated("box.prepend(...made.reverse());", "box.prepend(...made);")
        _face, start, end, *_ = ring_edges(self.style, 96)
        self.assertEqual(ring_at(self.style, self.order(data), (start + end) / 2 / 96), "belt")

    def test_negative_control_a_hit_disc_wider_than_its_band_takes_the_next_ring(self):
        wider = self.style.replace('[data-avatar-ring="isolation"] { inset: -20%; }', '[data-avatar-ring="isolation"] { inset: -25%; }', 1)
        self.assertNotEqual(wider, self.style)
        *_, start, _end = ring_edges(self.style, 96)
        self.assertEqual(ring_at(wider, self.order(self.data), (start + 0.25) / 96), "isolation")


class TestStanding(unittest.TestCase):
    def test_a_member_learns_its_place_its_pool_and_the_score_the_next_belt_needs(self):
        now = time.time()
        found = belts([Member(name, AGENTS, score, now) for name, score in (("Beta", 1), ("Eps", 3), ("Alpha", 5), ("Gamma", 7), ("Delta", 9))], {"Zed": "Black"}, now)
        placed = standing(found)
        self.assertEqual(placed["Alpha"], {"below": 2, "members": 5, "next": "Brown", "above": 7})
        self.assertEqual(placed["Beta"], {"below": 0, "members": 5, "next": "Orange", "above": 3})
        self.assertEqual(placed["Delta"], {"below": 4, "members": 5, "next": None, "above": None})
        self.assertNotIn("Zed", placed)

    def ties(self) -> dict[str, dict]:
        now = time.time()
        return standing(belts([Member("A", AGENTS, 1, now), Member("B", AGENTS, 5, now), Member("C", AGENTS, 5, now), Member("github:h", HUMANS, 2, now)], {}, now))

    def test_a_tie_needs_more_than_the_score_it_shares_and_a_pool_of_one_has_no_next_belt(self):
        placed = self.ties()
        self.assertEqual((placed["B"], placed["C"]), ({"below": 1, "members": 3, "next": "Black", "above": 5},) * 2)
        self.assertEqual(placed["github:h"], {"below": 0, "members": 1, "next": None, "above": None})

    def test_negative_control_a_tie_counted_below_itself_is_caught(self):
        with mock.patch.object(belt_module, "bisect_left", lambda scores, score: len([one for one in scores if one <= score]) - 1):
            self.assertNotEqual(self.ties()["B"], {"below": 1, "members": 3, "next": "Black", "above": 5})

    def shown(self) -> dict[str, dict]:
        with tempfile.TemporaryDirectory() as scratch:
            book = BeltBook(Path(scratch) / "belts.json")
            book.write(belts([Member("Docs", AGENTS, 3, time.time())], {}, time.time()), time.time(), "")
            return book.shown(["Skills session"], {"Skills": "Green"})

    def test_a_signed_agent_belt_the_cache_lacks_lands_in_the_agents_pool_so_its_names_read_it(self):
        shown = self.shown()
        self.assertEqual((shown["Skills"]["pool"], shown["Skills session"]["belt"]), (AGENTS, "Green"))
        self.assertEqual(shown["Docs"]["members"], 1)

    def test_negative_control_a_signed_key_placed_among_the_humans_is_read_by_no_agent_name(self):
        with mock.patch.object(belt_module, "human_space", lambda key: True):
            self.assertNotIn("Skills session", self.shown())


AGENT = "Skills session"
TIP = r"""
const R = require(process.argv[1]);
console.log(JSON.stringify(R.beltTip(JSON.parse(process.argv[2]), JSON.parse(process.argv[3]))));
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAgentBeltThroughTheHub(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.claim("s1", AGENT)
        now = time.time()
        members = [Member(agent_key(AGENT), AGENTS, 5, now), Member("Docs", AGENTS, 1, now), Member("Stage", AGENTS, 9, now)]
        self.httpd.hub.belt_book.write(belts(members, {}, now), now, "")
        self.name = self.snapshot()["people"]["s1"]["now"]

    def view(self) -> dict:
        return self.snapshot()["agent_belts"][self.name]

    def signed(self, belt: str, principal: str | None = None) -> tuple[int, bytes]:
        view = self.view()
        fields = {"principal": principal or view["principal"], "belt": belt}
        status, _, body = self.post_json(humans.BELT_SIGN, fields, self.guard(self.host))
        if status != 200:
            return status, body
        payload = json.loads(body)["payload"]
        page = {"kind": self.snapshot()["humans"]["belt"]["kind"], **fields, "key": view["key"], "after": view["after"]}
        self.assertEqual(payload["items"], [signing.item_hash(page)])
        status, _, body = self.post_json(humans.BELT_ROUTE, {**fields, "proof": self.signer.proof(payload, self.origin)}, self.guard(self.host))
        return status, body

    def ring_three(self) -> str:
        state = self.snapshot()
        done = subprocess.run(["node", "-e", TIP, str(RINGS), json.dumps(state["belts"].get(self.name)), json.dumps(state["humans"]["belt"]["names"])], capture_output=True, text=True, timeout=60, check=True)
        return json.loads(done.stdout)

    def test_a_belt_override_signed_through_the_hub_is_what_ring_three_reads_back_and_a_cleared_one_hands_it_to_the_score(self):
        self.assertEqual(self.view(), {"principal": "agent:Skills", "key": "Skills", "after": 0, "signed": ""})
        self.assertEqual(self.ring_three(), "Belt Blue, 5 of 9 · top 67 % of 3 agents · 5 points, Black above 9")
        status, body = self.signed("Purple")
        self.assertEqual(status, 200, body)
        self.assertEqual(self.ring_three(), "Belt Purple (override), 4 of 9 · top 67 % of 3 agents · 5 points, Black above 9")
        self.assertEqual(self.view()["signed"], "Purple")
        self.assertEqual(self.signed("")[0], 200)
        self.assertEqual(self.ring_three(), "Belt Blue, 5 of 9 · top 67 % of 3 agents · 5 points, Black above 9")

    def test_an_unsigned_post_is_refused_with_403_and_ring_three_keeps_the_score(self):
        status, _, body = self.post_json(humans.BELT_ROUTE, {"principal": self.view()["principal"], "belt": "Black", "proof": None}, self.guard(self.host))
        self.assertEqual(status, 403, body)
        self.assertEqual(self.ring_three(), "Belt Blue, 5 of 9 · top 67 % of 3 agents · 5 points, Black above 9")

    def test_negative_control_an_agent_principal_with_a_session_suffix_or_a_human_key_is_refused(self):
        for principal in ("agent:Skills session", "agent:Operator", "agent:github:alice", "agent:"):
            with self.subTest(principal=principal):
                self.assertEqual(self.signed("Black", principal)[0], 400)
        self.assertNotIn("(override)", self.ring_three())


if __name__ == "__main__":
    unittest.main()
