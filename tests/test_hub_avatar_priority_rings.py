from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import BADGE_PAGES, HUB, QUEUE_PAGES, template_files

TEMPLATES = HUB / "templates"
LIBRARY = HUB / "vendor" / "rank" / "agent-rank-insignia.mjs"
PAGES = (*BADGE_PAGES, "page-hierarchy.js", *QUEUE_PAGES)
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const {pathToFileURL} = require("node:url");
const [dir, folder, library, pages] = process.argv.slice(1);
const document = {createElement: (tag) => new Node(tag), createElementNS: (ns, tag) => new Node(tag)};
class Node {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, children: [], dataset: {}, className: "", ownerDocument: document});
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
const CLAIMS = [{office: "identity/oidc", kind: "line", dimension: "identity", line: "oidc", agent: "Stage", session: "s2", work: "-", beat: null}];
const ORDER = ["Stage", "Docs"];
const sandbox = {
  console, JSON, Math, Object, Array, String, Number, Boolean, Promise, Set, Map, Date, Node, document, NS: "svg", HUMAN: "Operator", DAY: 86400, WEEKDAYS: [], revealed: String,
  QueueTab: require(`${dir}/queuetab.js`), QueueClock: require(`${dir}/queueclock.js`), AvatarRings: require(`${dir}/avatarrings.js`), AvatarBadge: require(`${dir}/avatarbadge.js`), AgentOrder: require(`${dir}/agentorder.js`), HumanAgents: require(`${dir}/humanagents.js`), Rank,
  relative: {format: () => "ago"}, absolute: {format: () => "at"}, Faces: require(`${dir}/faces.js`), speech: {current: null}, look: {hidden: new Set()}, PRESENCE: {}, STATUS: {},
  CLASSES: {}, PILLS: {}, KINDS: [], KIND_TONES: {}, ACTIVE_BEAT: 60, CSS: {escape: String}, near: () => () => null, openAgent: () => null,
  chip: (name, label) => new Node("span"), stored: (key, fallback) => fallback, keep: () => true, ui: {offline: false, order: null},
  state: {people: {}, belts: {Docs: {belt: "Blue", pool: "agents", override: true}}, agent_order: ORDER, claims: CLAIMS, graph: {nodes: []}, now: 100, inbox: [], messages: [], radio: [], queue_jobs: [], jobs: [], runner_down: false},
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
const rings = (root) => walk(root, []).filter((item) => item.className === "avatar-rings").map((box) => ({
  priority: box.attrs["data-priority"], isolation: box.attrs["data-isolation"], belt: box.attrs["data-belt"] || null, tip: box.attrs["data-tip"] || null, face: walk(box, []).filter((part) => part.attrs && part.attrs["data-face"]).map((part) => part.attrs["data-face"]),
  label: box.attrs["aria-label"] || null, role: box.attrs.role || null,
}));
const shown = (root) => ({
  modes: walk(root, []).filter((item) => item.className === "avatar-rings").map((box) => [box.attrs["data-isolation"], box.attrs["data-tip"] || null]),
  badges: walk(root, []).filter((item) => item.attrs && item.attrs.class === "mode-badge").length,
});
const avatars = (root) => walk(root, []).filter((item) => item.attrs && item.attrs.class === "agent-avatar").map((box) => {
  const [face, slot] = box.children;
  if (slot.attrs.class === "rank-stroke") {
    return {parts: [face.className || face.attrs.class, slot.attrs.class], place: box.attrs["data-rank-place"], tip: face.attrs["data-tip"] ?? null, colour: slot.children[0].attrs.fill};
  }
  return {parts: [face.className || face.attrs.class, slot.attrs.class], count: box.children.length, place: box.attrs["data-rank-place"], agent: slot.attrs["data-agent"], role: slot.attrs.role ?? null, hidden: slot.attrs["aria-hidden"] ?? null, tip: slot.attrs["data-tip"] ?? null, label: slot.attrs["aria-label"] ?? null, svg: slot.children.map((art) => art.markup)};
});
const each = (pick) => Object.fromEntries(Object.entries(sandbox.views).map(([name, root]) => [name, pick(root)]));
const RENAMED = ["Old"];
import(pathToFileURL(library).href).then((lib) => {
  sandbox.RankLib = lib;
  vm.runInNewContext(`${code}
state.agent_modes = {agents: [{agent: "Stage", session: "s2", mode: "guarded", probe: "blocked", tone: "green", isolation: "sandbox"}], worst: "green"};
queueTab.at = Infinity;
queueTab.priority = [{agent: "Stage", mode: "flexible"}, {agent: "Docs", mode: "absolute"}];
globalThis.pending = {big: ringedFace("Stage", true), small: ringedFace("Stage", false, {px: AvatarBadge.SIZES.small - 1})};
rankDrain(RankLib);
globalThis.views = {list: agentLink("Stage"), card: agentFace("Stage"), hierarchy: holderLine({office: "line", session: "s2", agent: "Stage", now: "Stage", beat: null, work: "-"}), absolute: agentLink("Docs"), human: agentLink("Operator"), detail: ringedFace("Stage", true, {badge: AvatarBadge.CONTEXTS.detail}), quiet: ringedFace("Stage", false, {named: false, px: AvatarBadge.SIZES.small - 1}), nobody: agentLink("-")};
state.people = {sx: {now: "Xnow", name: "Xnow", names: ["Old", "Xnow"]}, sy: {now: "Old", name: "Old", names: ["Old"]}};
state.agent_order = ${JSON.stringify(RENAMED)};
globalThis.renamed = {x: ringedFace("sx", false, {px: AvatarBadge.SIZES.small - 1}), y: ringedFace("sy", false, {px: AvatarBadge.SIZES.small - 1})};`, sandbox);
  const model = (agent, shape, order) => {
    const input = {claims: CLAIMS, order, agent, parent: ""};
    return {title: Rank.of(lib, input, order.length).title, svg: Rank.quiet(Rank.badge(lib, Rank.place(input), shape, order.length)).svg};
  };
  const expected = {Stage: model("Stage", "", ORDER), Docs: model("Docs", "", ORDER), Operator: model(Rank.OPERATOR, "", ORDER), Xnow: model("Xnow", "", RENAMED), Old: model("Old", "", RENAMED)};
  const renamed = {x: rings(sandbox.renamed.x), y: rings(sandbox.renamed.y)};
  const pending = {big: avatars(sandbox.pending.big), small: rings(sandbox.pending.small)};
  const colours = {Stage: Rank.place({claims: CLAIMS, order: ORDER, agent: "Stage", parent: ""}).colour};
  console.log(JSON.stringify({rings: each(rings), modes: each(shown), avatars: each(avatars), pending, renamed, expected, colours}));
});
"""
FLEXIBLE = [{"priority": "flexible", "isolation": "sandbox", "belt": None, "face": ["Stage"]}]
TIP = "Priority: flexible · Isolation: sandbox (bubblewrap), probe blocked · Belt: not known yet"


def run(folder: Path = TEMPLATES, probe: str = PROBE) -> dict:
    """Args:
        folder: where the page templates come from.
        probe: the node script that reads them, PROBE or PROBE with another state.

    Returns:
        Per view the rings and the avatar components probe finds, and the badges the rank model draws for them.
    """
    done = subprocess.run(["node", "-e", probe, str(TEMPLATES), str(folder), str(LIBRARY), json.dumps(PAGES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def holder(text: str) -> str:
    """Args:
        text: a text exactly one page script of the hub holds.

    Returns:
        That script's name relative to TEMPLATES, as template_files() lists it.
    """
    [name] = [name for name, path in template_files(TEMPLATES, ".js") if text in path.read_text(encoding="utf-8")]
    return name


def run_mutated(old: str, new: str) -> dict:
    """Args:
        old: a text one of PAGES holds, the one holder() names.
        new: what replaces old.

    Returns:
        What run() gives for PAGES with that one change in that page.
    """
    page = holder(old)
    with tempfile.TemporaryDirectory() as scratch:
        for name in PAGES:
            source = (TEMPLATES / name).read_text(encoding="utf-8")
            if name == page:
                assert old in source, old
                source = source.replace(old, new)
            target = Path(scratch) / name
            target.parent.mkdir(exist_ok=True)
            target.write_text(source, encoding="utf-8")
        return run(Path(scratch))


class TestAvatarPriorityRings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = run()

    def test_a_flexible_agent_wears_the_dashed_blue_ring_in_the_list_on_the_queue_card_and_in_the_hierarchy(self):
        for view in ("list", "card", "hierarchy"):
            with self.subTest(view=view):
                self.assertEqual([{key: value for key, value in ring.items() if key not in ("tip", "label", "role")} for ring in self.data["rings"][view]], FLEXIBLE)

    def test_an_absolute_agent_wears_the_solid_gold_ring_and_an_unreported_one_the_grey_isolation(self):
        [docs] = self.data["rings"]["absolute"]
        self.assertEqual({key: docs[key] for key in ("priority", "isolation", "face")}, {"priority": "absolute", "isolation": "unknown", "face": ["Docs"]})

    def test_the_belt_is_the_outer_ring_and_an_override_ends_the_tooltip(self):
        [docs] = self.data["rings"]["absolute"]
        self.assertEqual(docs["belt"], "blue")
        self.assertTrue(docs["tip"].endswith("Belt: Blue (override)"), docs)

    def test_a_belt_computed_while_commits_were_unknown_ends_the_tooltip_last_known(self):
        for held, tail in (("override: false, partial: true}", "Belt: Blue (last known)"), ("override: false}", "Belt: Blue")):
            [docs] = run(probe=PROBE.replace("override: true}", held))["rings"]["absolute"]
            with self.subTest(held=held):
                self.assertTrue(docs["tip"].endswith(tail), docs)

    def test_negative_control_a_belt_read_under_another_key_leaves_the_ring_grey(self):
        data = run_mutated("    const held = node ? state.belts[node.person.belt.key] : state.belts[nameOf(key)];\n", "    const held = state.belts[`github:${nameOf(key)}`];\n")
        self.assertIsNone(data["rings"]["absolute"][0]["belt"])

    def test_the_operator_wears_the_three_rings_absolute_first(self):
        self.assertEqual([(ring["priority"], ring["isolation"]) for ring in self.data["rings"]["human"]], [("absolute", "unknown")])

    def test_the_isolation_ring_carries_its_words_in_the_tooltip_and_no_shield_badge_sits_beside_it(self):
        for view in ("list", "card", "hierarchy"):
            with self.subTest(view=view):
                self.assertEqual(self.data["modes"][view], {"modes": [["sandbox", TIP]], "badges": 0})

    def test_negative_control_a_tooltip_without_the_probe_result_is_caught(self):
        data = run_mutated('probe: mode ? mode.probe : "",', 'probe: "",')
        self.assertEqual(data["modes"]["list"]["modes"], [["sandbox", TIP.replace(", probe blocked", "")]])

    def test_negative_control_a_bypassed_helper_leaves_every_avatar_bare(self):
        data = run_mutated("    return AvatarRings.wrap(plain, principalRings(who), look.named !== false);\n", "    return plain;\n")
        for view in ("list", "card", "hierarchy"):
            with self.subTest(view=view):
                self.assertEqual(data["rings"][view], [])

    def test_negative_control_a_shield_badge_beside_a_ringed_face_is_caught(self):
        data = run_mutated('ringedFace(name, big, look), h("span", {class: cls || "agent-name"}', 'ringedFace(name, big), h("span", {class: "mode-badge"}), h("span", {class: cls || "agent-name"}')
        self.assertEqual(data["modes"]["list"]["badges"], 1)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAvatarComponent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = run()

    def title(self, agent: str) -> str:
        return self.data["expected"][agent]["title"]

    def drawn(self, place: str, svg: str, agent: str = "Stage") -> list[dict]:
        title = self.title(agent)
        return [{"parts": ["avatar-rings", "rank-badge-slot"], "count": 2, "place": place, "agent": agent, "role": "img", "hidden": None, "tip": title, "label": title, "svg": [svg]}]

    def test_a_face_of_the_default_size_wears_the_plate_naming_its_rank_and_keeps_its_rings_words(self):
        for view, agent in (("list", "Stage"), ("card", "Stage"), ("hierarchy", "Stage"), ("absolute", "Docs"), ("human", "Operator")):
            with self.subTest(view=view):
                [ring] = self.data["rings"][view]
                self.assertEqual(self.data["avatars"][view], self.drawn("plate", self.data["expected"][agent]["svg"], agent))
                self.assertTrue(ring["tip"].startswith("Priority: "), ring)
        self.assertEqual((self.data["avatars"]["nobody"], self.data["rings"]["nobody"]), ([], []))

    def test_a_face_below_the_small_size_wears_the_stroke_in_its_rank_colour_and_its_tooltip_names_its_rank_ahead_of_its_rings(self):
        [stroke] = self.data["avatars"]["quiet"]
        self.assertEqual((stroke["place"], stroke["parts"], stroke["colour"]), ("stroke", ["avatar-rings", "rank-stroke"], self.data["colours"]["Stage"]))
        self.assertEqual(stroke["tip"], self.title("Stage"))

    def test_negative_control_a_stroked_face_left_untipped_shows_its_rings_only(self):
        data = run_mutated("rankTip(box, who, look.parent), rankStroke", "box, rankStroke")
        self.assertEqual(data["avatars"]["quiet"][0]["tip"], None)

    def test_the_agent_detail_wears_the_plate(self):
        self.assertEqual(self.data["avatars"]["detail"], self.drawn("plate", self.data["expected"]["Stage"]["svg"]))

    def test_negative_control_a_view_bypassing_the_component_shows_no_rank(self):
        listed = run_mutated('ringedFace(name, big, look), h("span", {class: cls || "agent-name"}', 'face(name, big), h("span", {class: cls || "agent-name"}')
        self.assertEqual(listed["rings"]["list"], [])
        self.assertEqual(listed["rings"]["card"], self.data["rings"]["card"])
        held = run_mutated("ringedFace(who, false), who)", "face(who, false), who)")
        self.assertEqual(held["rings"]["hierarchy"], [])

    def test_a_holder_that_names_a_stroked_face_gets_its_rank_as_the_quiet_tooltip_only(self):
        [quiet] = self.data["rings"]["quiet"]
        self.assertEqual((quiet["tip"], quiet["label"], quiet["role"]), (self.title("Stage"), None, None))

    def test_a_face_built_while_the_library_loads_gets_its_rank_when_it_arrives_outside_the_document_too(self):
        self.assertEqual(self.data["pending"]["big"], self.drawn("plate", self.data["expected"]["Stage"]["svg"]))
        self.assertEqual(self.data["pending"]["small"][0]["tip"], f"{self.title('Stage')} · {TIP}")

    def test_negative_control_a_face_left_out_of_the_waiting_set_stays_without_its_rank(self):
        slot = run_mutated("    rankBook.waiting.add(slot);\n", "")
        self.assertEqual([(one["svg"], one["tip"]) for one in slot["pending"]["big"]], [([], None)])
        tip = run_mutated("    rankBook.waiting.add(box);\n", "")
        self.assertEqual(tip["pending"]["small"][0]["tip"], TIP)

    def test_an_agent_whose_former_name_another_agent_now_holds_keeps_its_own_number(self):
        x, y = self.data["renamed"]["x"][0]["tip"], self.data["renamed"]["y"][0]["tip"]
        self.assertTrue(x.startswith(f"{self.title('Xnow')} · "), x)
        self.assertTrue(y.startswith(f"{self.title('Old')} · "), y)
        self.assertNotEqual(self.title("Xnow"), self.title("Old"))

    def test_negative_control_matching_former_names_hands_the_order_place_of_the_new_holder_to_the_old_one(self):
        data = run_mutated("    const at = agentRank(...known);\n", "    const at = AgentOrder.rank(state.agent_order, known.flatMap((who) => [who, nameOf(agentKey(who)), ...(people()[agentKey(who)] || {names: []}).names]));\n")
        x, y = (data["renamed"][key][0]["tip"].split(" · ", 1)[0] for key in ("x", "y"))
        self.assertEqual(x, y)


if __name__ == "__main__":
    unittest.main()
