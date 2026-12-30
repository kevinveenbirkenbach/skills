from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB, QUEUE_PAGES

TEMPLATES = HUB / "templates"
PAGE_FILES = ["page-constants.js", "page-reveal.js", "page-dom.js", "page-face.js", "fulltext.js", "queueshares.js", "queuetab.js", "queueclock.js", *QUEUE_PAGES]
FIREWALL_CSS = TEMPLATES / "style-firewall.css"
UI_CSS = TEMPLATES / "style-ui.css"
MINI = ["face", "title", "dot", "bar", "reason", "start"]
LEARNING = {"values": {"cpu": {"learned": 40, "effective": 40}, "ram": {"learned": 20, "effective": 20}, "disk": {"learned": 3, "effective": 3}, "slots": {"learned": 2, "effective": 2}}}
BASE = {"kind": "test", "agent": "Stage", "task": "work/a", "title": "Gate wt1", "cmd": "make test", "class": "feature", "override": False, "enqueued": 1000, "start_eta_s": 60, "run_s": 600, "eta_source": "own"}
JOBS = [
    {**BASE, "id": "w-1", "status": "waiting", "position": 1, "reason": "waits in line behind deploy-1", "learning": LEARNING, "priority": {"mode": "absolute", "rule": "job"}},
    {**BASE, "id": "r-1", "status": "active", "granted": 1100, "reason": ""},
    {**BASE, "id": "w-2", "status": "waiting", "position": 2, "reason": "", "class": "docs"},
]
PAGE = r"""const fs = require("fs");
const [dir, given] = [process.argv[2], JSON.parse(fs.readFileSync(process.argv[3], "utf8"))];
const source = given.files.map((name) => {
  const text = fs.readFileSync(`${dir}/${name}`, "utf8");
  return given.changes[name] ? text.replace(given.changes[name][0], given.changes[name][1]) : text;
}).join("\n");
class FakeNode {
  constructor(tag) { Object.assign(this, {tag, attrs: {}, nodes: [], parent: null, listeners: {}, hidden: false, style: {setProperty(name, value) { this[name] = value; }}, dataset: {}, connected: false}); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return key in this.attrs ? this.attrs[key] : null; }
  hasAttribute(key) { return key in this.attrs; }
  removeAttribute(key) { delete this.attrs[key]; }
  append(...kids) { for (const kid of kids) { if (kid instanceof FakeNode) { kid.parent = this; } this.nodes.push(kid); } }
  replaceChildren(...kids) { this.nodes = []; this.append(...kids); }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
  focus() {}
  closest(selector) {
    const tests = selector.split(",").map((one) => one.trim());
    for (let at = this; at; at = at.parent) {
      if (tests.some((one) => (one.startsWith(".") ? at.className.split(" ").includes(one.slice(1)) : at.tag === one))) {
        return at;
      }
    }
    return null;
  }
  querySelectorAll(selector) {
    const name = /^\[([\w-]+)\]$/.exec(selector)[1];
    return walk(this).slice(1).filter((node) => node.hasAttribute(name));
  }
  get isConnected() { return this.connected; }
  get children() { return this.nodes.filter((kid) => kid instanceof FakeNode); }
  get textContent() { return this.nodes.map((kid) => (kid instanceof FakeNode ? kid.textContent : String(kid))).join(""); }
  get className() { return this.attrs.class || ""; }
  get classList() { return {add: () => null, remove: () => null, toggle: () => null, contains: (name) => this.className.split(" ").includes(name)}; }
}
const walk = (node) => (node instanceof FakeNode ? [node, ...node.nodes.flatMap(walk)] : []);
const sheet = new FakeNode("div");
sheet.hidden = true;
const clock = {now: 1e9, reduce: false, off: []};
Date.now = () => clock.now;
const stub = new Proxy(function () {}, {get: (target, key) => (key === Symbol.toPrimitive ? () => "" : key === Symbol.iterator ? [][Symbol.iterator].bind([]) : stub), apply: () => stub});
const provided = {
  document: {createElement: (tag) => new FakeNode(tag), createElementNS: (ns, tag) => new FakeNode(tag), getElementById: (id) => (id === "emoji-bases" ? {textContent: "[]"} : sheet), querySelectorAll: () => [], addEventListener() {}},
  window: new Proxy({matchMedia: () => ({get matches() { return clock.reduce; }}), requestAnimationFrame: () => 0, setTimeout: () => 0, clearTimeout: () => null}, {get: (target, key) => (key in target ? target[key] : stub)}),
  Node: FakeNode, state: {people: {}, queue_jobs: given.jobs}, speech: {}, Faces: {SIZE: 24, of: () => ({parts: []})}, nowSeconds: () => 1200,
  queueJobShown: (job) => !clock.off.includes(job.class), agentRowShown: () => true,
};
const scope = new Proxy({}, {has: (target, key) => typeof key === "string" && (key in provided || !(key in globalThis)), get: (target, key) => (key === Symbol.unscopables ? undefined : key in provided ? provided[key] : stub)});
const P = new Function("scope", `with (scope) {\n${source}\nreturn {queueCard, queueNow, homeQueue, queueMoving, queueRow, queueTab, QueueTab};\n}`)(scope);
const classed = (name) => (node) => node.className.split(" ").includes(name);
const FORBIDDEN = ["queue-slider", "queue-eta", "queue-ring", "cmd-chip", "queue-badge", "queue-priority", "queue-pick", "queue-card-foot"];
const look = (card) => ({
  parts: walk(card).filter((node) => node.getAttribute("data-mini")).map((node) => node.getAttribute("data-mini")),
  forbidden: walk(card).filter((node) => FORBIDDEN.some((name) => classed(name)(node)) || node.getAttribute("type") === "range" || node.getAttribute("data-row")).map((node) => node.className || node.tag),
});
const jobOf = (id) => given.jobs.find((job) => job.id === id);
const cardOf = (id) => P.QueueTab.cards(given.jobs).find((card) => card.id === id);
const fire = (target, type) => {
  const event = {type, target, stopped: false, stopPropagation() { this.stopped = true; }, preventDefault() {}};
  for (let at = target; at && !event.stopped; at = at.parent) {
    event.currentTarget = at;
    (at.listeners[type] || []).forEach((run) => run(event));
  }
};
const out = {};
const waiting = P.queueCard(cardOf("w-1"), jobOf("w-1"), 2);
const running = P.queueCard(cardOf("r-1"), jobOf("r-1"), 2);
const done = P.queueCard({...cardOf("w-2"), status: "done"}, {...jobOf("w-2"), status: "done"}, 2);
out.cards = {waiting: look(waiting), running: look(running), done: look(done)};
const reason = walk(waiting).find(classed("queue-reason"));
out.reason = {text: reason.textContent, title: reason.getAttribute("title")};
out.tip = waiting.getAttribute("title").split("\n");
out.dot = walk(waiting).find(classed("queue-dot")).attrs;
fire(reason, "click");
out.sheet = {open: !sheet.hidden, sliders: walk(sheet).filter(classed("queue-slider")).map((node) => node.getAttribute("data-slider")), times: walk(sheet).filter((node) => node.getAttribute("data-time")).map((node) => node.getAttribute("data-time")),
  actions: walk(sheet).filter((node) => node.getAttribute("data-action")).map((node) => node.getAttribute("data-action"))};

const strip = (node) => ({area: node.getAttribute("data-area"), areas: walk(node).slice(1).filter((one) => one.getAttribute("data-area")).map((one) => one.getAttribute("data-area")),
  head: walk(node).some(classed("queue-head-strip")), batch: walk(node).some(classed("queue-batch")), menu: walk(node).some(classed("queue-menu")), headings: walk(node).filter((one) => ["h3", "h4", "form"].includes(one.tag)).length,
  cards: walk(node).filter(classed("queue-card")).map((one) => one.getAttribute("data-job"))});
out.page = strip(P.queueNow());
const home = P.homeQueue();
out.home = strip(home);
out.homeShown = [P.queueTab.home.isConnected];
(walk(home).find((node) => node.getAttribute("data-area") === "Queue cards") || {}).connected = true;
out.homeShown.push(P.queueTab.home.isConnected);
clock.off = ["docs"];
P.queueRow.motion.page = null;
out.filtered = strip(P.queueNow()).cards;
clock.off = [];
const docs = given.jobs.filter((job) => job.id === "w-2");
given.jobs.length = 0;
P.queueRow.motion.page = null;
out.empty = strip(P.queueNow());
const words = () => walk(P.queueNow()).find(classed("queue-none"))?.textContent;
out.words = [words()];
scope.state.queue_jobs = null;
out.words.push(words());
scope.state.queue_jobs = docs;
clock.off = ["docs"];
out.words.push(words());
clock.off = [];
scope.state.queue_jobs = given.jobs;

const entries = (ids) => ids.map((id) => ({...BASE_JOB, id, status: "waiting", position: ids.indexOf(id) + 1}));
const BASE_JOB = {kind: "test", agent: "Stage", title: "", cmd: "", class: "feature", reason: "", override: false};
const row = (ids) => {
  const jobs = entries(ids);
  return P.queueMoving(P.QueueTab.cards(jobs), jobs, "page").map((node) => [node.getAttribute("data-job"), node.className, node.style["--played"] || null, node.hasAttribute("inert"), node.getAttribute("tabindex")]);
};
P.queueRow.motion.page = null;
out.motion = {first: row(["a", "b", "c"])};
clock.now += 100;
out.motion.change = row(["a", "c", "d"]);
clock.now += 400;
out.motion.later = row(["a", "c", "d"]);
clock.now += 600;
out.motion.settled = row(["a", "c", "d"]);
clock.reduce = true;
clock.now += 100;
out.motion.calm = row(["a", "e"]);
console.log(JSON.stringify(out));
"""


def page_probe(changes: dict[str, tuple[str, str]] | None = None) -> dict:
    """Args:
        changes: per page file an (old, new) replaced once, for a negative control.

    Returns:
        What PAGE found rendering mini cards, their sheet, the Queue and Home strips and the strip's motion.
    """
    for name, (old, _) in (changes or {}).items():
        if old not in (TEMPLATES / name).read_text(encoding="utf-8"):
            raise AssertionError(f"{name} lost {old!r}")
    with tempfile.TemporaryDirectory() as scratch:
        harness, given = Path(scratch) / "harness.js", Path(scratch) / "given.json"
        harness.write_text(PAGE, encoding="utf-8")
        given.write_text(json.dumps({"files": PAGE_FILES, "changes": changes or {}, "jobs": JOBS}), encoding="utf-8")
        done = subprocess.run(["node", str(harness), str(TEMPLATES), str(given)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[-3000:])
    return json.loads(done.stdout)


MOTION_PROBE = r"""
const Q = require(process.argv[1]);
const e = (ids) => ids.map((id) => ({id}));
const steps = [];
let memo = null;
for (const [ms, ids, calm] of JSON.parse(process.argv[2])) {
  const found = Q.motion(memo, e(ids), ms, calm);
  memo = found.memo;
  steps.push({arrive: found.arrive, leave: found.leave.map((gone) => [gone.entry.id, gone.index, gone.played])});
}
const job = {id: "w", status: "waiting", kind: "test", agent: "Stage", title: "T", cmd: "make x", position: 2, reason: "waits in line behind d-1", learning: {values: {cpu: {learned: 9}}}, priority: {mode: "flexible", rule: "job"}};
const card = Q.cards([job])[0];
console.log(JSON.stringify({steps, ms: Q.MOTION_MS, mini: Object.keys(Q.mini(card, job, 100, 3)), keys: Q.MINI, areas: Q.AREAS,
  dot: Q.mini(card, job, 100, 3).dot, start: [Q.mini(card, job, 100, 3).start, Q.mini({...card, status: "active"}, {...job, status: "active"}, 100, 0).start]}));
"""


def motion_probe(steps: list) -> dict:
    """Args:
        steps: [ms, ids, calm] of each render handed to QueueTab.motion() in order.

    Returns:
        What MOTION_PROBE found: per render its arrive map and leave list, and the mini parts of one waiting card.
    """
    done = subprocess.run(["node", "-e", MOTION_PROBE, str(TEMPLATES / "queuetab.js"), json.dumps(steps)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


def keyframes(css: str, name: str) -> list[tuple[str, dict[str, str]]]:
    """Args:
        css: a stylesheet.
        name: an @keyframes name.

    Returns:
        Its steps in order as (selector, {property: value}).
    """
    body = re.search(rf"@keyframes {name} \{{(.*?)\n\}}", css, re.DOTALL).group(1)
    return [(sel.strip(), {key.strip(): value.strip() for key, value in (decl.split(":", 1) for decl in block.split(";") if ":" in decl)}) for sel, block in re.findall(r"([^{}]+)\{([^}]*)\}", body)]


def contained(frames: list[tuple[str, dict[str, str]]]) -> bool:
    """Args:
        frames: keyframes() of a pulse.

    Returns:
        Whether it glows only inside the border box: every box-shadow inset, no transform.
    """
    shadows = [step["box-shadow"] for _, step in frames if "box-shadow" in step]
    return bool(shadows) and all(shadow.startswith("inset ") for shadow in shadows) and not any("transform" in step for _, step in frames)


def leaves(frames: list[tuple[str, dict[str, str]]]) -> bool:
    """Args:
        frames: keyframes() of a card motion.

    Returns:
        Whether it ends faded out, slid left and closed up: opacity 0, translateX(-…), no width and the gap taken back.
    """
    end = frames[-1][1]
    return end.get("opacity") == "0" and end.get("transform", "").startswith("translateX(-") and end.get("flex-basis") == "0px" and end.get("margin-inline-end", "").startswith("-")


def arrives(frames: list[tuple[str, dict[str, str]]]) -> bool:
    """Args:
        frames: keyframes() of a card motion.

    Returns:
        Whether it starts right of its slot, faint, grey and low in contrast, and ends whole in its slot.
    """
    start, end = frames[0][1], frames[-1][1]
    shift = re.fullmatch(r"translateX\((\d[\w.]*)\)", start.get("transform", ""))
    return (start.get("opacity") == "0" and shift is not None and "grayscale(1)" in start.get("filter", "") and "contrast(." in start.get("filter", "")
            and (end.get("opacity"), end.get("transform"), end.get("filter")) == ("1", "none", "none"))


def rule(css: str, selector: str) -> str:
    """Args:
        css: a stylesheet.
        selector: a rule's whole selector.

    Returns:
        The declarations of its first rule.
    """
    return re.search(rf"^{re.escape(selector)} \{{([^}}]*)\}}", css, re.MULTILINE).group(1)


def one_line(declarations: str) -> bool:
    """Args:
        declarations: a rule body.

    Returns:
        Whether it cuts its text to one line with an ellipsis.
    """
    return all(part in declarations for part in ("white-space: nowrap", "text-overflow: ellipsis", "overflow: hidden"))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMiniCard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page_probe()

    def test_a_waiting_card_holds_the_six_parts_and_running_and_finished_ones_all_but_start_now(self):
        cards = self.data["cards"]
        self.assertEqual(cards["waiting"]["parts"], MINI)
        self.assertEqual(cards["running"]["parts"], MINI[:-1])
        self.assertEqual(cards["done"]["parts"], MINI[:-1])

    def test_a_job_with_learned_values_shows_no_slider_value_time_or_chip_on_its_card(self):
        for name, card in self.data["cards"].items():
            with self.subTest(card=name):
                self.assertEqual(card["forbidden"], [])

    def test_negative_control_a_slider_put_back_on_the_card_is_caught(self):
        data = page_probe({"queue/card.js": ('h("div", {class: "queue-part", "data-mini": "bar"}, queueTimeBar(job, now))', 'h("div", {class: "queue-part", "data-part": "bar"}, queueTimeBar(job, now), ...queueSliders(job, "cpu"))')})
        self.assertIn("queue-slider", data["cards"]["waiting"]["forbidden"])

    def test_the_reason_is_one_line_with_the_whole_reason_as_its_tooltip(self):
        self.assertEqual(self.data["reason"], {"text": "Waits its turn behind deploy-1", "title": "Waits its turn behind deploy-1: waits in line behind deploy-1"})
        self.assertTrue(one_line(rule(FIREWALL_CSS.read_text(encoding="utf-8"), ".queue-card-line .queue-reason")))

    def test_negative_control_the_old_two_line_clamp_is_not_one_line(self):
        self.assertFalse(one_line("display: -webkit-box; -webkit-line-clamp: 2; overflow: hidden; line-height: 1.25rem;"))

    def test_the_card_tooltip_carries_the_details_the_card_leaves_out(self):
        tip = self.data["tip"]
        self.assertEqual(tip[:4], ["Gate wt1", "make test", "Position 1 of 2 in the queue · Absolute priority, decided by its own Start now", "Kind test · Task work/a · Agent Stage"])
        self.assertTrue(tip[4].startswith("Queued ") and " · ETA " in tip[4])
        self.assertEqual(self.data["dot"]["data-priority"], "absolute")

    def test_a_click_opens_the_sheet_with_the_sliders_the_times_and_the_other_actions(self):
        sheet = self.data["sheet"]
        self.assertTrue(sheet["open"])
        self.assertEqual(sheet["sliders"], ["cpu", "ram", "disk", "slots"])
        self.assertEqual(sheet["times"], ["queued", "since", "eta"])
        self.assertEqual(sheet["actions"], ["jump", "barrier"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestQueueStrips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page_probe()

    def test_the_queue_page_strip_and_its_card_row_are_pin_areas(self):
        page = self.data["page"]
        self.assertEqual((page["area"], page["areas"][:1]), ("Queue strip", ["Queue cards"]))
        self.assertTrue(page["head"])

    def test_the_home_widget_holds_only_the_cards_strip(self):
        home = self.data["home"]
        self.assertEqual((home["area"], home["areas"][:1]), ("Queue strip", ["Queue cards"]))
        self.assertEqual((home["head"], home["batch"], home["menu"], home["headings"]), (False, False, False, 0))
        self.assertEqual(home["cards"], ["r-1", "w-1", "w-2"])

    def test_negative_control_a_home_strip_built_like_the_page_shows_the_head_strip(self):
        data = page_probe({"queue/row.js": ("...(home ? [queuePauseBadge()] : [queueHeadStrip", "...(false ? [queuePauseBadge()] : [queueHeadStrip")})
        self.assertTrue(data["home"]["head"])

    def test_a_pinned_card_row_counts_as_the_shown_home_widget(self):
        self.assertEqual(self.data["homeShown"], [False, True])

    def test_an_empty_strip_keeps_both_pin_areas(self):
        self.assertEqual((self.data["empty"]["area"], self.data["empty"]["areas"]), ("Queue strip", ["Queue cards"]))

    def test_an_empty_queue_a_silent_one_and_hidden_jobs_read_differently(self):
        self.assertEqual(len(set(self.data["words"])), 3, self.data["words"])

    def test_the_one_filter_hides_the_cards_of_a_hidden_kind(self):
        self.assertEqual(self.data["filtered"], ["r-1", "w-1"])

    def test_negative_control_without_the_filter_the_hidden_kind_shows(self):
        data = page_probe({"queue/row.js": (" && queueJobShown(job));", ");")})
        self.assertEqual(data["filtered"], ["r-1", "w-1", "w-2"])

    def test_negative_control_a_card_row_without_its_mark_is_no_pin_area(self):
        data = page_probe({"queue/row.js": ('h("div", {class: "queue-row queue-lane", "data-area": QueueTab.AREAS.cards}', 'h("div", {class: "queue-row queue-lane"}')})
        self.assertNotIn("Queue cards", data["page"]["areas"])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestStripMotion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = page_probe()["motion"]

    def test_the_first_render_moves_nothing(self):
        self.assertEqual([[job, cls] for job, cls, *_ in self.data["first"]], [["a", "queue-card"], ["b", "queue-card"], ["c", "queue-card"]])

    def test_a_card_that_left_slides_out_at_its_old_place_inert_and_a_new_one_slides_in(self):
        self.assertEqual(self.data["change"], [["a", "queue-card", None, False, "0"], ["b", "queue-card is-leaving", "-0ms", True, "-1"],
                                               ["c", "queue-card", None, False, "0"], ["d", "queue-card is-arriving", "-0ms", False, "0"]])

    def test_a_re_render_mid_motion_continues_where_it_was(self):
        self.assertEqual([[job, style] for job, _, style, *_ in self.data["later"]], [["a", None], ["b", "-400ms"], ["c", None], ["d", "-400ms"]])

    def test_once_the_motion_ran_the_row_is_plain_again(self):
        self.assertEqual([[job, cls] for job, cls, *_ in self.data["settled"]], [["a", "queue-card"], ["c", "queue-card"], ["d", "queue-card"]])

    def test_reduced_motion_drops_and_adds_cards_at_once(self):
        self.assertEqual([[job, cls] for job, cls, *_ in self.data["calm"]], [["a", "queue-card"], ["e", "queue-card"]])

    def test_negative_control_a_motion_that_ignores_reduced_motion_slides(self):
        data = page_probe({"queuetab.js": ("if (!memo || calm || nowMs", "if (!memo || nowMs")})["motion"]
        self.assertIn("queue-card is-leaving", [cls for _, cls, *_ in data["calm"]])


@unittest.skipUnless(shutil.which("node"), "no node")
class TestMotionModel(unittest.TestCase):
    def test_arrivals_and_leaves_live_for_the_motion_time_and_a_stale_memo_starts_over(self):
        data = motion_probe([[0, ["a", "b"], False], [10, ["b", "c"], False], [500, ["b", "c"], False], [950, ["b", "c"], False], [100000, ["d"], False]])
        self.assertEqual(data["ms"], 900)
        self.assertEqual(data["steps"], [
            {"arrive": {}, "leave": []},
            {"arrive": {"c": 0}, "leave": [["a", 0, 0]]},
            {"arrive": {"c": 490}, "leave": [["a", 0, 490]]},
            {"arrive": {}, "leave": []},
            {"arrive": {}, "leave": []},
        ])

    def test_negative_control_a_fresh_memo_slides_the_next_change(self):
        data = motion_probe([[0, ["a"], False], [61000, ["b"], False], [61100, ["c"], False]])
        self.assertEqual(data["steps"][2], {"arrive": {"c": 0}, "leave": [["b", 0, 0]]})

    def test_the_mini_parts_and_the_pin_area_names(self):
        data = motion_probe([])
        self.assertEqual((data["mini"], data["keys"]), (MINI, MINI))
        self.assertEqual(data["areas"], {"strip": "Queue strip", "cards": "Queue cards"})
        self.assertEqual(data["dot"], {"state": "waiting", "label": "Waiting: Position 2 of 3 in the queue", "priority": "flexible"})
        self.assertEqual(data["start"], [True, False])


class TestCardMotionCss(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = FIREWALL_CSS.read_text(encoding="utf-8")

    def test_the_running_pulse_glows_only_inside_the_card(self):
        self.assertNotIn("animation-name", rule(self.css, ".queue-card.is-working"))
        self.assertTrue(contained(keyframes(UI_CSS.read_text(encoding="utf-8"), "lub-dub-glow")))

    def test_negative_control_an_outer_shadow_spills_over_the_border(self):
        self.assertFalse(contained(keyframes("@keyframes x {\n  10% { box-shadow: 0 0 12px 3px red; }\n}", "x")))

    def test_a_leaving_card_fades_slides_left_and_closes_its_gap(self):
        self.assertIn("animation: queue-leave", rule(self.css, ".queue-card.is-leaving"))
        self.assertTrue(leaves(keyframes(self.css, "queue-leave")))

    def test_negative_control_the_arrival_is_no_leave(self):
        self.assertFalse(leaves(keyframes(self.css, "queue-arrive")))

    def test_an_arriving_card_slides_in_from_the_right_from_grey_to_full_colour(self):
        self.assertIn("animation: queue-arrive", rule(self.css, ".queue-card.is-arriving"))
        self.assertTrue(arrives(keyframes(self.css, "queue-arrive")))

    def test_negative_control_the_leave_is_no_arrival(self):
        self.assertFalse(arrives(keyframes(self.css, "queue-leave")))

    def test_a_running_card_that_arrives_keeps_its_pulse_and_reduced_motion_stills_both_motions(self):
        both = rule(self.css, ".queue-card.is-working.is-arriving")
        self.assertIn("queue-arrive", both)
        self.assertIn("lub-dub-glow", both)
        self.assertIn(":where(.calm) { .queue-card.is-arriving, .queue-card.is-leaving { animation-name: none; } }", self.css)


if __name__ == "__main__":
    unittest.main()
