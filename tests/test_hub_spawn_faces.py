from __future__ import annotations

import ast
import json
import operator
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import FACES, HUB, template_files

ANCESTRY = HUB / "templates" / "ancestry.js"
SPAWN = HUB / "templates" / "page-spawn.js"
PAGE = HUB / "templates" / "page-ancestry.js"
GRAPH3D = HUB / "templates" / "graph3d" / "page.js"
[DOM] = [path for _, path in template_files(HUB / "templates", ".js") if "\n  const nodeFace = " in path.read_text(encoding="utf-8")]
AGENTS = HUB / "templates" / "humanagents.js"
CONSTANTS = HUB / "templates" / "page-constants.js"
LAYOUT = HUB / "templates" / "page-graph-layout.js"
CHARTS = HUB / "templates" / "page-graph-charts.js"
STYLES = (HUB / "templates" / "style-base.css", HUB / "templates" / "style-ui.css")
FACED = {"Operator": "operator", "s1": "chair", "s2": "session"}
PLAIN = {"s2/x": "subagent", "s1/abc": "twig"}
SPAWN_PROBE = """
const fs = require("fs");
const vm = require("vm");
const [faces, ancestry, spawn, page, graph3d, dom] = process.argv.slice(1);
const Faces = require(faces);
const Ancestry = require(ancestry);
const helper = /^  const nodeFace = .*;$/m.exec(fs.readFileSync(dom, "utf8"))[0];
const code = [helper, ...[spawn, page].map((path) => fs.readFileSync(path, "utf8"))].join("\\n");
const TOP = vm.runInNewContext(`(${/const TOP = (\\{[^}]*\\});/.exec(fs.readFileSync(graph3d, "utf8"))[1]})`);
const s = (tag, attrs, ...children) => {
  const node = {tag, attrs: Object.fromEntries(Object.entries(attrs).filter(([key, value]) => key !== "on" && value !== null && value !== undefined)), children: []};
  node.append = (...kids) => node.children.push(...kids.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  node.append(...children);
  return node;
};
const entry = (id, kind, children) => ({id, kind, label: id, children: children || []});
const root = entry("Operator", "operator", [entry("s1", "chair", [entry("s2", "session", [entry("s2/x", "subagent")]), entry("s1/abc", "twig")])]);
const nodes = (tree) => (tree.attrs && String(tree.attrs.class || "").includes("ancestry-node") ? [tree] : (tree.children || []).filter((child) => typeof child === "object").flatMap(nodes));
const mark = (node) => {
  const fit = node.children.find((child) => child.attrs.class === "face-fit");
  const art = fit ? fit.children.find((child) => child.attrs.class === "face-art") : null;
  return {
    kind: node.attrs["data-kind"], cls: node.attrs.class, face: node.attrs["data-face"] ?? null, tags: node.children.map((child) => child.tag),
    r: node.children.find((child) => child.tag === "circle").attrs.r, label: node.children.find((child) => child.tag === "text").attrs.y,
    art: art ? {fit: fit.attrs["--node-r"] ?? null, transform: art.attrs.transform, parts: art.children.map((part) => [part.tag, part.attrs])} : null,
  };
};
const drawn = (on) => {
  const context = {
    Faces, Ancestry, TOP, s, h: s, root, look: {faces: on, hidden: new Set()}, NODE_KINDS: {operator: "Operator", chair: "Chair", session: "Session", subagent: "Subagent"},
    fixed: (value) => value.toFixed(1), short: (text) => text, faceParts: (key) => Faces.of(key).parts.map(([tag, attrs]) => s(tag, attrs)), document: {addEventListener() {}},
  };
  return Object.fromEntries(nodes(vm.runInNewContext(`${code}\\nagentAncestry(root);`, context)).map((node) => [node.attrs["data-agent"], mark(node)]));
};
const keys = ["Operator", "s1", "s2", "s2/x", "s1/abc"];
console.log(JSON.stringify({size: Faces.SIZE, on: drawn(true), off: drawn(false), faces: Object.fromEntries(keys.map((key) => [key, Faces.of(key).parts]))}));
"""
GRAPH_PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const [faces, agents, constants, layout, charts, dom] = process.argv.slice(1);
const Faces = require(faces);
const build = (tag, attrs, ...kids) => ({tag, attrs: Object.fromEntries(Object.entries(attrs || {}).filter(([key, value]) => key !== "on" && value !== null && value !== undefined)), children: kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false)});
const context = vm.createContext({h: build, s: build, Faces, HumanAgents: require(agents), talking: (id) => id === "s3", faceParts: (key) => Faces.of(key).parts.map(([tag, attrs]) => build(tag, attrs)), presenceGlyph: () => null,
  labelOf: (key) => key, fixed: (value) => value.toFixed(1), Shortcuts: {hint: (id, title) => title}, Nav: {viewsOf: () => []}, window: {}, document: {}, matchMedia: () => ({matches: false})});
const known = fs.readFileSync(constants, "utf8").match(/const (?:LEGEND|NODE_KINDS|RADIUS) = [^\n]*;/g).join("\n");
const helper = /^  const nodeFace = .*;$/m.exec(fs.readFileSync(dom, "utf8"))[0];
vm.runInContext(`${known}\n${helper}\n${fs.readFileSync(layout, "utf8")}\n${fs.readFileSync(charts, "utf8")}\nthis.nodeMark = nodeMark;`, context);
const claims = [{office: "work/s2", session: "s2", agent: "Stage"}];
const nodes = [{id: "Operator", kind: "operator"}, {id: "s1", kind: "chair", claims}, {id: "s2", kind: "session", claims}, {id: "s3", kind: "session"}, {id: "s4", kind: "session"}];
const mark = (node) => {
  const fit = node.children.find((child) => child.attrs.class === "face-fit");
  const art = fit ? fit.children.find((child) => child.attrs.class === "face-art") : null;
  return {cls: node.attrs.class, r: node.children.find((child) => child.tag === "circle").attrs.r, art: art ? {fit: fit.attrs["--node-r"] ?? null, transform: art.attrs.transform} : null};
};
console.log(JSON.stringify({size: Faces.SIZE, marks: nodes.map((node) => mark(context.nodeMark({claims: [], tasks: [], parent: null, label: node.id, ...node}, {x: 0, y: 0, angle: 0}, 24)))}));
"""
COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
TARGET = re.compile(r"svg \.node((?:\.[\w-]+)*)(?: (circle|\.face-fit))?")
PEAK = re.compile(r"@keyframes speaking-node \{\s*50% \{([^{}]*)\}")
REGISTERED = re.compile(r"@property --node-stroke \{([^{}]*)\}")
NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
VAR = re.compile(r"var\((--[\w-]+)\)")
SCALE = re.compile(r"scale\((.*)\)")
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def spawn(dom: Path) -> dict:
    """Args:
        dom: the page script whose nodeFace() draws the faces (DOM), real or mutated.

    Returns:
        SPAWN_PROBE's nodes of the spawn tree with faces on and off, the parts of every key's face, and Faces.SIZE.
    """
    done = subprocess.run(["node", "-e", SPAWN_PROBE, str(FACES), str(ANCESTRY), str(SPAWN), str(PAGE), str(GRAPH3D), str(dom)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def graph() -> dict:
    """Returns:
        GRAPH_PROBE's graph nodes of an operator, a claimed chair, a claimed session, a speaking session and an idle
        session, and Faces.SIZE.
    """
    done = subprocess.run(["node", "-e", GRAPH_PROBE, str(FACES), str(AGENTS), str(CONSTANTS), str(LAYOUT), str(CHARTS), str(DOM)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def declarations(body: str) -> dict[str, str]:
    """Args:
        body: the text between a CSS rule's braces.

    Returns:
        Its declarations, name to value.
    """
    return {name.strip(): value.strip() for name, _, value in (part.partition(":") for part in body.split(";")) if value.strip()}


def top_rules(css: str) -> list[tuple[str, str]]:
    """Args:
        css: stylesheets without comments.

    Returns:
        In source order every top-level rule without nested rules as (its selectors, the text between its braces).
    """
    found, depth, start, opened = [], 0, 0, 0
    for index, char in enumerate(css):
        if char == "{":
            if depth == 0:
                opened = index
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                if "{" not in css[opened + 1 : index]:
                    found.append((css[start:opened], css[opened + 1 : index]))
                start = index + 1
    return found


def node_rules(css: str) -> list[tuple[frozenset[str], str, dict[str, str]]]:
    """Args:
        css: stylesheets in bundle order.

    Returns:
        In source order every top-level rule on a graph node, its circle or its face fit, as (the node classes it
        requires beside node, "node", "circle" or "face-fit", its declarations).
    """
    found = []
    for selectors, body in top_rules(COMMENT.sub("", css)):
        for selector in selectors.split(","):
            hit = TARGET.fullmatch(" ".join(selector.split()))
            if hit:
                found.append((frozenset(hit.group(1).split(".")[1:]), (hit.group(2) or "node").lstrip("."), declarations(body)))
    return found


def cascade(rules: list[tuple[frozenset[str], str, dict[str, str]]], classes: frozenset[str], target: str, name: str) -> str | None:
    """Args:
        rules: node_rules().
        classes: a node's classes beside node.
        target: "node", "circle" or "face-fit".
        name: a property.

    Returns:
        The value the cascade gives target of such a node for name, the more specific rule first, then the later one;
        None when no rule sets it.
    """
    hits = [(len(own), index, found[name]) for index, (own, where, found) in enumerate(rules) if where == target and own <= classes and name in found]
    return max(hits)[2] if hits else None


def arithmetic(node: ast.AST) -> float:
    """Args:
        node: a parsed expression of numbers, + - * / and parentheses.

    Returns:
        Its value.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -arithmetic(node.operand)
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](arithmetic(node.left), arithmetic(node.right))
    raise ValueError(ast.dump(node))


def evaluate(value: str | None, names: dict[str, str | None], units: tuple[str, ...]) -> float | None:
    """Args:
        value: a CSS number, length or calc() of them with var() references; None when no rule sets it.
        names: the custom properties the element sees, None for one without a value.
        units: the units value may carry, () for a plain number such as the factor of scale().

    Returns:
        value as a number, in px for a length; None when it is None, names a var() without a value or carries a unit
        outside units, all of which CSS drops.
    """
    if value is None or any(names.get(name) is None for name in VAR.findall(value)):
        return None
    text = VAR.sub(lambda hit: f"({names[hit.group(1)]})", value).replace("calc", "")
    for unit in units:
        text = text.replace(unit, "")
    if re.search(r"[A-Za-z%]", text):
        return None
    return arithmetic(ast.parse(text, mode="eval").body)


def registered(css: str) -> str | None:
    """Args:
        css: stylesheets in bundle order.

    Returns:
        The initial value of --node-stroke when an @property registers it with the syntax <number>, else None.
    """
    block = REGISTERED.search(css)
    found = declarations(block.group(1)) if block else {}
    initial = found.get("initial-value", "")
    return initial if found.get("syntax") == '"<number>"' and NUMBER.fullmatch(initial) else None


def node_frame(css: str, classes: frozenset[str], pulse: bool, radius: str | None) -> tuple[float, float]:
    """Args:
        css: stylesheets in bundle order.
        classes: a graph node's classes beside node.
        pulse: whether to read the speaking pulse at its peak, for the elements it animates.
        radius: the --node-r of the node's face fit, None when it carries none.

    Returns:
        (the stroke width of the node's circle in px, the scale factor of its face fit, 1 where CSS drops the
        transform). --node-stroke counts only as the registered <number>: a declared value of another form falls back
        to the initial value, and without the registration it has no value.
    """
    rules = node_rules(css)
    initial = registered(css)
    declared = cascade(rules, classes, "node", "--node-stroke")
    steady = None if initial is None else declared if declared is not None and NUMBER.fullmatch(declared) else initial
    peak = PEAK.search(css)
    keyframe = declarations(peak.group(1)) if pulse and peak else {}
    circle, fit = ({**keyframe} if "speaking-node" in (cascade(rules, classes, target, "animation") or "") else {} for target in ("circle", "face-fit"))
    width = evaluate(circle.get("stroke-width") or cascade(rules, classes, "circle", "stroke-width"), {"--node-stroke": circle.get("--node-stroke", steady)}, ("px",))
    hit = SCALE.fullmatch(cascade(rules, classes, "face-fit", "transform") or "")
    factor = evaluate(hit.group(1), {"--node-stroke": fit.get("--node-stroke", steady), "--node-r": radius}, ()) if hit else None
    return (1.0 if width is None else width), (1.0 if factor is None else factor)


def stroke_clear(css: str, marks: list[dict], size: float) -> list[str]:
    """Args:
        css: style-base.css and style-ui.css in bundle order, real or mutated.
        marks: graph or spawn tree nodes as the probes give them: classes, circle radius and, for a face, the --node-r of
            its face fit and the transform of its face art.
        size: Faces.SIZE, the box the face art maps onto the circle.

    Returns:
        What this model of the cascade finds wrong: --node-stroke not registered as <number>; a faced node whose face
        does not end where the steady stroke of its circle begins, over it or more than 0.5 px short of it; a speaking
        node whose face moves with the pulse.
    """
    wrong = [] if registered(css) is not None else ["--node-stroke is not registered as <number>"]
    for mark in marks:
        if not mark["art"]:
            continue
        classes = frozenset(mark["cls"].split()) - {"node"}
        art = float(re.search(r"scale\(([\d.]+)\)", mark["art"]["transform"]).group(1)) * size / 2
        radius = None if mark["art"]["fit"] is None else str(mark["art"]["fit"])
        width, factor = node_frame(css, classes, False, radius)
        inner, face = mark["r"] - width / 2, art * factor
        if not -1e-6 <= inner - face <= 0.5:
            wrong.append(f"{mark['cls']}: steady stroke from {inner:.2f}, face to {face:.2f}")
        if "speaking" in classes and node_frame(css, classes, True, radius)[1] != factor:
            wrong.append(f"{mark['cls']}: the face moves with the pulse")
    return wrong


class TestSpawnAncestryFaces(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = spawn(DOM)

    def test_every_agent_of_the_spawn_tree_gets_one_node(self):
        for case in ("on", "off"):
            with self.subTest(case=case):
                self.assertEqual({key: node["kind"] for key, node in self.data[case].items()}, {**FACED, **PLAIN})

    def test_with_faces_on_operator_chair_and_sessions_wear_the_face_the_graph_and_3d_draw_for_their_key(self):
        for key in FACED:
            node = self.data["on"][key]
            with self.subTest(key=key):
                self.assertEqual(node["tags"], ["title", "circle", "g", "text"])
                self.assertEqual(node["art"]["parts"], self.data["faces"][key])
                self.assertEqual(node["face"], key)

    def test_the_face_fills_its_ring_and_the_label_moves_below_it(self):
        for key in FACED:
            node = self.data["on"][key]
            with self.subTest(key=key):
                self.assertEqual((node["r"], node["art"]["fit"], node["art"]["transform"], node["label"]), (13, 13, "translate(-13 -13) scale(0.65)", 30))

    def test_subagents_and_transcript_twigs_keep_the_plain_circle_as_in_the_graph_and_3d_views(self):
        for key in PLAIN:
            node = self.data["on"][key]
            with self.subTest(key=key):
                self.assertEqual((node["tags"], node["r"], node["label"], node["art"], node["face"]), (["title", "circle", "text"], 9, 26, None, None))

    def test_with_faces_off_every_node_is_the_plain_circle_with_the_label_below_it_as_before(self):
        for key, node in self.data["off"].items():
            with self.subTest(key=key):
                self.assertEqual((node["tags"], node["r"], node["label"], node["art"], node["face"]), (["title", "circle", "text"], 9, 26, None, None))


class TestStateStrokeCascadeModelChromiumProvesInBubbleFacesE2e(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = "\n".join(path.read_text(encoding="utf-8") for path in STYLES)
        cls.graph = graph()
        cls.spawn = spawn(DOM)

    def test_the_graph_probe_draws_faces_with_the_operator_chair_claimed_and_speaking_strokes(self):
        classes = [set(mark["cls"].split()) for mark in self.graph["marks"] if mark["art"]]
        for state in ("k-operator", "k-chair", "claimed", "speaking"):
            with self.subTest(state=state):
                self.assertTrue(any(state in found for found in classes), classes)

    def test_model_every_graph_face_ends_where_its_steady_stroke_begins_and_stays_still_while_the_pulse_widens_the_stroke(self):
        self.assertEqual(stroke_clear(self.css, self.graph["marks"], self.graph["size"]), [])

    def test_model_every_spawn_tree_face_ends_where_its_steady_stroke_begins(self):
        self.assertEqual(stroke_clear(self.css, list(self.spawn["on"].values()), self.spawn["size"]), [])

    def test_negative_control_an_operator_stroke_set_on_the_circle_alone_is_covered_by_the_face(self):
        dropped = self.css.replace("svg .node.k-operator { --node-stroke: 6; }\n", "", 1)
        css = dropped.replace("60%, var(--panel)); }", "60%, var(--panel)); stroke-width: 6; }", 1)
        self.assertNotEqual(dropped, self.css)
        self.assertNotEqual(css, dropped)
        found = stroke_clear(css, [*self.graph["marks"], *self.spawn["on"].values()], self.graph["size"])
        self.assertEqual(len([line for line in found if "k-operator" in line]), 2, found)

    def test_negative_control_a_pulse_on_the_face_fit_makes_the_face_breathe(self):
        animated = self.css.replace("svg .node.speaking circle { stroke: var(--ok); animation:", "svg .node.speaking circle, svg .node.speaking .face-fit { stroke: var(--ok); animation:", 1)
        css = animated.replace("50% { stroke-width: 10;", "50% { --node-stroke: 10;", 1)
        self.assertNotEqual(animated, self.css)
        self.assertNotEqual(css, animated)
        self.assertEqual(stroke_clear(css, self.graph["marks"], self.graph["size"]), ["node k-session speaking: the face moves with the pulse"])

    def test_negative_control_a_length_inside_scale_is_refused_so_every_face_fills_its_circle_under_the_stroke(self):
        css = self.css.replace("scale(calc(1 - var(--node-stroke) / (2 * var(--node-r))))", "scale(calc(1px - var(--node-stroke) * 1px / (2px * var(--node-r))))", 1)
        self.assertNotEqual(css, self.css)
        found = stroke_clear(css, self.graph["marks"], self.graph["size"])
        self.assertEqual(len(found), len([mark for mark in self.graph["marks"] if mark["art"]]), found)

    def test_negative_control_an_unregistered_node_stroke_is_refused(self):
        css = self.css.replace('syntax: "<number>"', 'syntax: "*"', 1)
        self.assertNotEqual(css, self.css)
        self.assertIn("--node-stroke is not registered as <number>", stroke_clear(css, self.graph["marks"], self.graph["size"]))

    def test_negative_control_a_face_fit_without_the_circle_radius_fills_the_circle_under_the_stroke(self):
        source = DOM.read_text(encoding="utf-8")
        mutated = source.replace('s("g", {class: "face-fit", "--node-r": r}, ', 's("g", {class: "face-fit"}, ', 1)
        self.assertNotEqual(mutated, source)
        with tempfile.TemporaryDirectory() as scratch:
            dom = Path(scratch) / DOM.name
            dom.write_text(mutated, encoding="utf-8")
            found = stroke_clear(self.css, list(spawn(dom)["on"].values()), self.spawn["size"])
        self.assertEqual(len(found), len(FACED), found)


if __name__ == "__main__":
    unittest.main()
