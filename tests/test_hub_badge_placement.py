from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import AVATAR_BADGE, BADGE_PAGES, HUB, QUEUE_PAGES

TEMPLATES = HUB / "templates"
LIBRARY = HUB / "vendor" / "rank" / "agent-rank-insignia.mjs"
PAGES = (*BADGE_PAGES, *QUEUE_PAGES)
PLACES = r"""
const AvatarBadge = require(process.argv[1]);
const {SIZES, CONTEXTS} = AvatarBadge;
const at = (context, big, px) => AvatarBadge.place(context, AvatarBadge.sizeOf(context, big, px));
const published = {};
AvatarBadge.publish({style: {setProperty: (key, value) => {
  published[key] = value;
}}});
console.log(JSON.stringify({
  sizes: SIZES,
  edge: [at("", false, SIZES.small - 1), at("", false, SIZES.small)],
  column: [at(CONTEXTS.column, false), at(CONTEXTS.column, true), at(CONTEXTS.column, false, SIZES.big * 2)],
  detail: [at(CONTEXTS.detail, true), at(CONTEXTS.detail, false, SIZES.small - 1)],
  plate: [26, 40, 64, 96].map((diameter) => ({diameter, ...AvatarBadge.plate(diameter)})),
  stamp: [at(CONTEXTS.stamp, false), AvatarBadge.sizeOf(CONTEXTS.stamp, false)],
  plain: [at("", true), at("", false)],
  published,
}));
"""
PAGE = r"""
const fs = require("fs");
const vm = require("vm");
const {pathToFileURL} = require("node:url");
const [dir, folder, library, pages] = process.argv.slice(1);
const document = {createElement: (tag) => new Node(tag), createElementNS: (ns, tag) => new Node(tag)};
class Node {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, children: [], dataset: {}, className: "", ownerDocument: document, style: {setProperty(name, value) { this[name] = value; }}});
  }
  setAttribute(key, value) {
    this.attrs[key] = value;
  }
  getAttribute(key) {
    return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null;
  }
  addEventListener() {}
  append(...kids) {
    this.children.push(...kids);
  }
  replaceChildren(...kids) {
    this.children = kids;
  }
}
const Rank = require(`${dir}/rank.js`);
const sandbox = {
  console, JSON, Math, Object, Array, String, Number, Boolean, Promise, Set, Map, Date, Node, document, NS: "svg", HUMAN: "Operator", DAY: 86400, WEEKDAYS: [], revealed: String,
  QueueTab: require(`${dir}/queuetab.js`), QueueClock: require(`${dir}/queueclock.js`), AvatarRings: require(`${dir}/avatarrings.js`), AvatarBadge: require(`${dir}/avatarbadge.js`), AgentOrder: require(`${dir}/agentorder.js`), HumanAgents: require(`${dir}/humanagents.js`), Rank,
  relative: {format: () => "ago"}, absolute: {format: () => "at"}, clock: {format: String}, Faces: {of: () => ({parts: []}), SIZE: 10}, speech: {current: null}, look: {hidden: new Set()}, PRESENCE: {}, STATUS: {},
  CLASSES: {}, PILLS: {}, KINDS: [], KIND_TONES: {}, ACTIVE_BEAT: 60, CSS: {escape: String}, near: () => () => null, openAgent: () => null,
  chip: () => new Node("span"), stored: (key, fallback) => fallback, keep: () => true, ui: {offline: false, order: null},
  state: {people: {}, belts: {}, agent_order: ["Stage", "Docs"], claims: [], graph: {nodes: []}, now: 100, inbox: [], messages: [], radio: [], queue_jobs: [], jobs: [], runner_down: false},
  SignItems: {items: {queue: (argv) => ({kind: "queue", argv})}}, proofFor: async () => null, sendJson: async () => ({ok: false}), toast: () => null, fail: () => [], load: async () => null,
  drawAgentOrder: () => null, fetch: async () => ({ok: false}), window: {setTimeout: () => 0, clearTimeout: () => null, requestAnimationFrame: () => 0},
  nonced: (svg) => Object.assign(new Node("svg"), {markup: svg}),
};
const code = [`${dir}/agentmode.js`, ...JSON.parse(pages).map((name) => `${folder}/${name}`)].map((file) => fs.readFileSync(file, "utf8")).join("\n");
const walk = (item, found) => {
  if (item && typeof item === "object") {
    found.push(item);
    (item.children || []).forEach((child) => walk(child, found));
  }
  return found;
};
const avatars = (root) => walk(root, []).filter((item) => item.attrs && item.attrs.class === "agent-avatar").map((box) => {
  const slot = box.children.find((kid) => kid.attrs && kid.attrs.class === "rank-badge-slot");
  if (!slot) {
    const stroke = box.children.find((kid) => kid.attrs && kid.attrs.class === "rank-stroke");
    return {place: box.attrs["data-rank-place"], stroke: Boolean(stroke), tipped: box.children[0].attrs["data-rank-agent"] ?? null};
  }
  return {place: box.attrs["data-rank-place"], shape: slot.attrs["data-shape"] ?? null, named: slot.attrs["data-named"] ?? null, drawn: slot.children.length};
});
const tips = (roots) => roots.map((root) => walk(root, []).find((item) => item.attrs && item.attrs.class === "rank-badge-slot").attrs["data-tip"]);
const headed = (card) => {
  if (card.error) {
    return card;
  }
  const face = walk(card, []).find((item) => item.attrs && item.attrs["data-mini"] === "face");
  return {face: face.children.map((kid) => kid.attrs.class), avatars: avatars(face)};
};
import(pathToFileURL(library).href).then((lib) => {
  sandbox.RankLib = lib;
  vm.runInNewContext(`${code}
queueTab.at = Infinity;
queueTab.priority = [{agent: "Stage", mode: "flexible"}];
rankDrain(RankLib);
globalThis.contexts = {
  detail: ringedFace("Stage", true, {badge: AvatarBadge.CONTEXTS.detail}), column: prioritySwitch("Stage"), stamp: stampFace("Stage", ringedFace), overlay: ringedFace("Stage", true), none: agentLink("Stage"),
  edge: ringedFace("Stage", false, {px: AvatarBadge.SIZES.small}), below: ringedFace("Stage", false, {px: AvatarBadge.SIZES.small - 1}),
};
try {
  const job = {id: "q-1", kind: "test", agent: "Stage", task: "work/a", title: "Gate", cmd: "make test", class: "feature", override: false, enqueued: 1000, start_eta_s: 60, run_s: 600, eta_source: "own", status: "active", granted: 1100, reason: ""};
  globalThis.badgeCard = queueCard(QueueTab.cards([job])[0], job, 0);
} catch (error) {
  globalThis.badgeCard = {error: String(error.stack || error)};
}
const badgeRoster = (count) => Array.from({length: count}, (_, at) => "A" + String(at + 1).padStart(2, "0"));
state.agent_order = badgeRoster(20);
globalThis.few = state.agent_order.map((name) => ringedFace(name, true));
state.agent_order = badgeRoster(36);
globalThis.many = state.agent_order.map((name) => ringedFace(name, true));`, sandbox);
  const contexts = Object.fromEntries(Object.entries(sandbox.contexts).map(([key, root]) => [key, {root: root.attrs.class || root.className, avatars: avatars(root)}]));
  console.log(JSON.stringify({shapes: Rank.SHAPES, places: Object.values(sandbox.AvatarBadge.PLACES), contexts, card: headed(sandbox.badgeCard), few: tips(sandbox.few), many: tips(sandbox.many)}));
});
"""


def node(source: str, *args: str) -> dict:
    """Args:
        source: a node probe printing JSON.
        args: its arguments.

    Returns:
        What the probe printed.
    """
    done = subprocess.run(["node", "-e", source, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def mutated(path: Path, old: str, new: str) -> str:
    """Args:
        path: a template.
        old: a text it holds.
        new: what replaces old.

    Returns:
        Its text with that one change.
    """
    source = path.read_text(encoding="utf-8")
    assert old in source, old
    return source.replace(old, new)


def run(folder: Path = TEMPLATES) -> dict:
    """Args:
        folder: where PAGES come from.

    Returns:
        What PAGE found: the rank shapes, per context the root and avatar components, the queue card's face, and the
        badge tooltips of 20 and then 36 agents.
    """
    return node(PAGE, str(TEMPLATES), str(folder), str(LIBRARY), json.dumps(PAGES))


def run_mutated(old: str, new: str, page: str) -> dict:
    """Args:
        old: a text page holds.
        new: what replaces old.
        page: one of PAGES.

    Returns:
        What run() gives for PAGES with that one change in page.
    """
    with tempfile.TemporaryDirectory() as scratch:
        for name in PAGES:
            target = Path(scratch) / name
            target.parent.mkdir(exist_ok=True)
            target.write_text(mutated(TEMPLATES / name, old, new) if name == page else (TEMPLATES / name).read_text(encoding="utf-8"), encoding="utf-8")
        return run(Path(scratch))


def labels(tips: list[str]) -> list[str]:
    return [re.search(r"displayed as (\S+) in base", tip).group(1) for tip in tips]


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAvatarBadgePlace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(PLACES, str(AVATAR_BADGE))

    def test_an_avatar_below_the_small_size_wears_the_stroke_and_the_small_size_itself_the_plate(self):
        self.assertEqual(self.data["edge"], ["stroke", "plate"])

    def test_negative_control_a_threshold_that_drops_the_small_size_to_the_stroke_is_caught(self):
        with tempfile.TemporaryDirectory() as scratch:
            module = Path(scratch) / AVATAR_BADGE.name
            module.write_text(mutated(AVATAR_BADGE, "px >= SIZES.small ?", "px > SIZES.small ?"), encoding="utf-8")
            self.assertEqual(node(PLACES, str(module))["edge"], ["stroke", "stroke"])

    def test_the_priority_list_keeps_its_badge_column_at_any_size(self):
        self.assertEqual(self.data["column"], ["column", "column", "column"])

    def test_the_detail_and_a_plain_big_face_wear_the_plate_a_small_face_the_stroke_and_a_stamp_renders_at_the_stamp_size(self):
        self.assertEqual(self.data["detail"], ["plate", "stroke"])
        self.assertEqual(self.data["stamp"], ["plate", self.data["sizes"]["stamp"]])
        self.assertEqual(self.data["plain"], ["plate", "plate"])

    def test_the_plate_is_at_most_one_tenth_wider_than_the_circle_as_high_as_the_ring_band_and_starts_at_the_face_bottom(self):
        reach = float(re.search(r"--avatar-ring-reach:\s*([\d.]+)", (TEMPLATES / "style-avatarbadge.css").read_text(encoding="utf-8")).group(1))
        for plate in self.data["plate"]:
            diameter = plate["diameter"]
            with self.subTest(diameter=diameter):
                self.assertEqual(plate["top"], diameter)
                self.assertEqual(plate["height"], max(8, round(diameter * reach, 2)))
                self.assertEqual(plate["maxWidth"], round(diameter * 1.1, 2))

    def test_the_stylesheets_get_every_size_and_the_plate_geometry_from_the_one_table(self):
        sizes = {f"--avatar-{name}": f"{px}px" for name, px in self.data["sizes"].items()}
        self.assertEqual(self.data["published"], {**sizes, "--plate-width": "1.1", "--plate-height": "0.3", "--plate-top": "1", "--plate-min": "8px"})


@unittest.skipUnless(shutil.which("node"), "no node")
class TestBadgePlacement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = run()

    def drawn(self, place: str, shape: str, named: str | None = None) -> list[dict]:
        return [{"place": place, "shape": self.data["shapes"][shape], "named": named, "drawn": 1}]

    def stroked(self, place: str = "stroke") -> list[dict]:
        return [{"place": place, "stroke": True, "tipped": "Stage"}]

    def test_one_component_call_draws_the_plate_or_the_column_by_the_views_context_and_never_the_old_places(self):
        contexts = self.data["contexts"]
        self.assertEqual(contexts["detail"]["avatars"], self.drawn("plate", "avatar"))
        self.assertEqual(contexts["column"]["avatars"], self.drawn("column", "avatar", "false"))
        self.assertEqual(contexts["overlay"]["avatars"], self.drawn("plate", "avatar"))
        self.assertEqual(contexts["none"]["avatars"], self.drawn("plate", "avatar"))
        self.assertEqual(self.data["places"], ["plate", "stroke", "column"])

    def test_a_face_below_the_small_size_wears_the_stroke_with_the_rank_tooltip_and_the_small_size_the_plate(self):
        contexts = self.data["contexts"]
        self.assertEqual((contexts["below"]["avatars"], contexts["edge"]["avatars"]), (self.stroked(), self.drawn("plate", "avatar")))

    def test_negative_control_a_context_flag_ignored_loses_the_column(self):
        contexts = run_mutated("AvatarBadge.place(look.badge, AvatarBadge.sizeOf(look.badge, big, look.px))", 'AvatarBadge.place("", AvatarBadge.sizeOf("", big, look.px))', "page-badge.js")["contexts"]
        self.assertNotEqual(contexts["column"]["avatars"], self.drawn("column", "avatar", "false"))

    def test_the_stamp_holds_the_face_with_its_plate(self):
        stamp = self.data["contexts"]["stamp"]
        self.assertEqual((stamp["root"], stamp["avatars"]), ("avatar-stamp", self.drawn("plate", "avatar")))

    def test_a_queue_card_heads_with_the_stamp(self):
        card = self.data["card"]
        self.assertNotIn("error", card, card)
        self.assertEqual((card["face"], card["avatars"]), (["avatar-stamp"], self.drawn("plate", "avatar")))

    def test_negative_control_a_queue_card_with_the_plain_face_has_no_stamp(self):
        card = run_mutated("stampFace(parts.face, agentFace)", "agentFace(parts.face, false)", "queue/card.js")["card"]
        self.assertNotIn("error", card, card)
        self.assertEqual(card["face"], ["agent-face"])

    def test_twenty_agents_show_one_character_and_a_thirty_sixth_widens_every_label_to_two_at_the_next_render(self):
        few, many = labels(self.data["few"]), labels(self.data["many"])
        self.assertEqual((len(few), len(many)), (20, 36))
        self.assertEqual(({len(label) for label in few}, {len(label) for label in many}), ({1}, {2}))

    def test_negative_control_digits_sized_without_the_highest_rank_mix_the_label_lengths(self):
        data = run_mutated("    return rankTops.top;\n", "    return 0;\n", "page-badge.js")
        self.assertEqual({len(label) for label in labels(data["many"])}, {1, 2})


if __name__ == "__main__":
    unittest.main()
