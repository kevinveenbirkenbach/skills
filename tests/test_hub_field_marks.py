"""Exercise requirement 109: a mirror behind every slash-picker field marks skills, agents and tasks by their state."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import hub_support
from kvb_orchestrator.skillindex import SKILLS_INDEX, served

TEMPLATES = hub_support.HUB / "templates"
TABLE = [
    ("skill", "valid", "blue tint"),
    ("skill", "renamed", "orange dashed underline"),
    ("skill", "unknown", "red wavy underline"),
    ("agent", "live", "green tint"),
    ("agent", "suspended", "orange dotted underline"),
    ("agent", "offline", "grey dashed underline"),
    ("agent", "unknown", "red wavy underline"),
    ("task", "running", "blue tint"),
    ("task", "queued", "neutral"),
    ("task", "blocked", "orange dotted underline"),
    ("task", "done", "grey line-through"),
    ("task", "stopped", "grey dashed underline"),
    ("task", "unknown", "red wavy underline"),
]
LOOKS = {
    "blue tint": ("background", "--info"),
    "green tint": ("background", "--ok"),
    "orange dashed underline": ("underline", "dashed", "--warn"),
    "orange dotted underline": ("underline", "dotted", "--warn"),
    "red wavy underline": ("underline", "wavy", "--bad"),
    "grey dashed underline": ("underline", "dashed", "--muted"),
    "grey line-through": ("line-through", "solid", "--muted"),
}
WORLD = {
    "skills": [
        {"name": "kvb-check-gate", "description": "Prove 90/5", "source": "~/.claude/skills"},
        {"name": "kvb-old-gate", "description": "", "source": "~/.claude/skills", "successor": "kvb-check-gate"},
        {"name": "twice", "description": "", "source": "/repo", "successor": "kvb-check-gate"},
        {"name": "twice", "description": "current", "source": "~/.claude/skills"},
    ],
    "people": {
        "s-main": {"name": "Main 2.0", "now": "Main 2.0"}, "s-idle": {"name": "Idle", "now": "Idle"}, "s-night": {"name": "Night", "now": "Night"},
        "s-sus": {"name": "Sus", "now": "Sus"}, "s-dead": {"name": "Dead", "now": "Dead"}, "s-gone": {"name": "Gone", "now": "Gone"},
        "s-silent": {"name": "Silent", "now": "Silent"}, "Operator": {"name": "Operator", "now": "Operator"},
    },
    "presence": {"s-main": "working", "s-idle": "alive", "s-night": "sleeping", "s-sus": "suspending", "s-dead": "dead", "s-gone": "unreachable"},
    "parts": {"s-night": "drain"},
    "mode": "suspend",
    "human": "Operator",
    "tasks": [
        {"task": "iam-rbac", "title": "IAM roles", "status": "running"},
        {"task": "store-i18n", "title": "Store", "status": "queued"},
        {"task": "queue/j1", "title": "make test", "status": "awaiting"},
        {"task": "work/feature", "title": "Flow", "status": "blocked"},
        {"task": "old-iam", "title": "", "status": "done"},
        {"task": "dropped", "title": "Dropped", "status": "stopped"},
        {"task": "odd", "title": "Odd", "status": "paused"},
    ],
}
TEXT = (
    "run /kvb-check-gate, /kvb-old-gate and /no-such. /twice but not /tmp/x or a/b. "
    "@s-main @s-idle @s-night @s-sus @s-dead @s-gone @s-silent @nobody @Operator mail a@s-main.com "
    "#iam-rbac #store-i18n #queue/j1 #work/feature #old-iam. #dropped #odd #nope"
)
UNIT = r"""
const Mentions = require(process.argv[2]);
const FieldMarks = require(process.argv[1]);
const world = JSON.parse(process.argv[3]);
const text = process.argv[4];
const row = (token) => [token.kind, token.id, token.state, token.cls, token.hint];
console.log(JSON.stringify({
  tokens: Mentions.marked(text, []).map((token) => [token.kind, token.id, text.slice(token.start, token.end)]),
  picked: Mentions.marked("ask @Main 2.0 to run /kvb-check-gate", [{shown: "@Main 2.0", wire: "@s-main"}]).map((token) => [token.kind, token.id]),
  overlap: Mentions.marked("#work/feature /x", []).map((token) => [token.kind, token.id]),
  marks: FieldMarks.marks(text, [], world).map(row),
  unloaded: FieldMarks.marks(text, [], {...world, skills: null}).map((token) => token.kind).filter((kind) => kind === "skill").length,
  legend: FieldMarks.legend("").map((entry) => [entry.kind, entry.state, entry.look, entry.cls]),
  legendFiltered: FieldMarks.legend("WAVY").map((entry) => entry.cls),
  legendNone: FieldMarks.legend("zzz-none"),
}));
"""
PAGE = r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const world = JSON.parse(process.argv[2]);
class El {
  constructor(tag, attrs, kids) {
    Object.assign(this, {tagName: tag.toUpperCase(), attrs: {}, kids: [], parentElement: null, listeners: {}, props: {}, dataset: {}, hidden: false, isConnected: true, rects: []});
    this.classes = new Set();
    this.classList = {add: (name) => this.classes.add(name), contains: (name) => this.classes.has(name)};
    this.style = {setProperty: (key, value) => { this.props[key] = value; }};
    for (const [key, value] of Object.entries(attrs || {})) {
      this.setAttribute(key, value);
    }
    this.replaceChildren(...(kids || []));
  }
  setAttribute(key, value) {
    const text = value === true ? "" : String(value);
    this.attrs[key] = text;
    if (key === "class") {
      text.split(" ").forEach((name) => this.classes.add(name));
    } else if (key.startsWith("data-")) {
      this.dataset[key.slice(5)] = text;
    } else if (key === "hidden") {
      this.hidden = true;
    } else if (key === "title") {
      this.title = text;
    }
  }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  removeAttribute(key) { delete this.attrs[key]; delete this.title; }
  replaceChildren(...kids) {
    this.kids = kids;
    kids.filter((kid) => kid instanceof El).forEach((kid) => { kid.parentElement = this; });
  }
  append(kid) { this.replaceChildren(...this.kids, kid); }
  before(node) {
    const siblings = this.parentElement.kids.filter((kid) => kid !== node);
    siblings.splice(siblings.indexOf(this), 0, node);
    this.parentElement.replaceChildren(...siblings);
  }
  get nextSibling() {
    const siblings = this.parentElement ? this.parentElement.kids : [];
    return siblings[siblings.indexOf(this) + 1] || null;
  }
  addEventListener(name, run) { (this.listeners[name] = this.listeners[name] || []).push(run); }
  fire(name, event) { (this.listeners[name] || []).forEach((run) => run(event || {})); }
  all(test) { return this.kids.filter((kid) => kid instanceof El).flatMap((kid) => [...(test(kid) ? [kid] : []), ...kid.all(test)]); }
  querySelectorAll(selector) {
    const scoped = selector.startsWith(":scope > ");
    const name = selector.replace(":scope > ", "").slice(1);
    return scoped ? this.kids.filter((kid) => kid instanceof El && kid.classes.has(name)) : this.all((kid) => kid.classes.has(name));
  }
  getClientRects() { return this.rects; }
}
const text = (node) => (typeof node === "string" ? node : node.kids.map(text).join(""));
const h = (tag, attrs, ...kids) => new El(tag, attrs, kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false));
const timers = [];
const opened = [];
const observed = [];
let sizes = null;
const looks = {paddingTop: "8px", paddingRight: "10px", paddingBottom: "8px", paddingLeft: "10px", borderRadius: "9px", fontFamily: "Inter", fontSize: "14px", fontWeight: "400", letterSpacing: "normal", lineHeight: "20px"};
const context = {
  FieldMarks: require(`${dir}/field-marks.js`), h, revealed: String, HUMAN: "Operator", SLASH_FIELDS: "textarea[data-skills]", MENTION_HOVER_MS: 400,
  slash: {fetched: 1, skills: world.skills, loading: null}, slashLoad: () => {}, state: {presence: world.presence, night_parts: world.parts, night: world.mode, tasks: world.tasks},
  people: () => world.people, mentionHover: {timer: 0}, mentionPicksOf: () => [{shown: "@Main 2.0", wire: "@s-main"}], mentionOpen: (node) => opened.push([node.dataset.mention, node.dataset.id]),
  micFramed: (field) => Boolean(field.parentElement && field.parentElement.classList.contains("mic-frame")),
  ResizeObserver: class { constructor(run) { sizes = run; } observe(node) { observed.push(node.tagName); } },
  window: {getComputedStyle: () => looks, setTimeout: (run, ms) => { timers.push([run, ms]); return timers.length; }, clearTimeout: () => {}},
};
const fields = [];
context.document = {querySelectorAll: () => fields};
vm.runInNewContext(`${fs.readFileSync(`${dir}/page-field-marks.js`, "utf8")}\nglobalThis.probe = {fieldMarkBind, fieldMarkFollow, fieldMarksAll};`, context);
const {fieldMarkBind, fieldMarkFollow, fieldMarksAll} = context.probe;
const field = h("textarea", {title: "Message"});
Object.assign(field, {value: "", offsetLeft: 10, offsetTop: 30, clientLeft: 1, clientTop: 1, clientWidth: 300, clientHeight: 90, scrollLeft: 0, scrollTop: 0});
fields.push(field);
const form = h("form", {}, field);
const out = {};
fieldMarkBind(field);
const mirror = () => form.all((node) => node.classes.has("field-marks"))[0] || null;
out.unframed = {mirror: mirror() ? text(mirror()) : null, marked: field.classes.has("field-marked")};
const frame = h("div", {class: "mic-frame mic-area"}, field);
form.replaceChildren(frame);
fieldMarkFollow(field);
const shown = mirror();
out.framed = {first: frame.kids[0] === shown, host: frame.classes.has("marks-host"), hidden: shown.hidden, observed};
field.value = "ask @Main 2.0 about #iam-rbac and @nobody\n";
field.fire("input");
const marks = () => shown.all((node) => node.classes.has("field-mark"));
out.typed = {text: text(shown), marks: marks().map((mark) => [text(mark), [...mark.classes].join(" "), mark.dataset.state])};
out.props = shown.props;
out.styled = [shown, ...shown.all(() => true)].some((node) => Object.hasOwn(node.attrs, "style"));
field.scrollTop = 30;
field.fire("scroll");
out.scrolled = shown.props["--mark-sy"];
field.clientWidth = 200;
sizes([{target: frame}]);
out.resized = shown.props["--mark-width"];
marks().forEach((mark, index) => { mark.rects = [{left: index * 100, right: index * 100 + 50, top: 0, bottom: 20}]; });
const move = (x, kind) => field.fire("pointermove", {clientX: x, clientY: 10, pointerType: kind || "mouse"});
move(10);
out.hoverAgent = {title: field.title, timers: timers.map(([, ms]) => ms)};
timers.splice(0).forEach(([run]) => run());
move(110);
out.hoverTask = {title: field.title, timers: timers.length};
move(210);
out.hoverUnknown = {title: field.title, timers: timers.length};
move(10, "touch");
out.touch = timers.length;
field.fire("pointerleave");
out.left = field.title;
out.opened = opened;
field.value = "nothing here";
field.fire("input");
out.empty = shown.hidden;
context.slash.fetched = 0;
field.value = "/kvb-check-gate";
fieldMarksAll();
out.unloaded = shown.hidden;
console.log(JSON.stringify(out));
"""
UNDERLINE = re.compile(r"text-decoration-line:\s*([a-z-]+)")


def node(script: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", script, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


def rules(css: str) -> dict[str, str]:
    """Returns:
        The declarations of every rule per hl-* class its selector names.
    """
    found: dict[str, str] = {}
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        for name in re.findall(r"\.(hl-[a-z]+-[a-z]+)", selector):
            found[name] = found.get(name, "") + body
    return found


def flaws(css: str) -> list[str]:
    """Returns:
        Every row of decision 2 whose mark class lacks its look: a tint
        needs a background of its colour token, a line its line, style and
        colour token; queued stays neutral.
    """
    found = rules(css)
    out = []
    for kind, state, look in TABLE:
        name = f"hl-{kind}-{state}"
        body = found.get(name, "")
        if look == "neutral":
            if "background: none" not in body or "text-decoration-line: none" not in body:
                out.append(name)
        elif LOOKS[look][0] == "background":
            if f"var({LOOKS[look][1]})" not in body or "background:" not in body:
                out.append(name)
        else:
            line, style, colour = LOOKS[look]
            if UNDERLINE.findall(body) != [line] or f"text-decoration-style: {style}" not in body or f"text-decoration-color: var({colour})" not in body:
                out.append(name)
    return out


class TestTokensAndStates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(UNIT, str(TEMPLATES / "field-marks.js"), str(TEMPLATES / "mentions.js"), json.dumps(WORLD), TEXT)

    def test_the_tokenizer_reads_skills_beside_the_mentions_and_skips_paths_mail_and_sentence_dots(self):
        skills = [token for token in self.data["tokens"] if token[0] == "skill"]
        self.assertEqual(skills, [["skill", "kvb-check-gate", "/kvb-check-gate"], ["skill", "kvb-old-gate", "/kvb-old-gate"], ["skill", "no-such", "/no-such"], ["skill", "twice", "/twice"]])
        self.assertNotIn("a@s-main.com", [token[2] for token in self.data["tokens"]])
        self.assertIn(["task", "old-iam", "#old-iam"], self.data["tokens"])
        self.assertEqual(self.data["picked"], [["agent", "s-main"], ["skill", "kvb-check-gate"]])
        self.assertEqual(self.data["overlap"], [["task", "work/feature"], ["skill", "x"]])

    def test_every_row_of_decision_2_gets_its_state_and_class(self):
        states = {(kind, token_id): (state, cls) for kind, token_id, state, cls, _ in self.data["marks"]}
        expected = {
            ("skill", "kvb-check-gate"): "valid", ("skill", "kvb-old-gate"): "renamed", ("skill", "no-such"): "unknown", ("skill", "twice"): "valid",
            ("agent", "s-main"): "live", ("agent", "s-idle"): "live", ("agent", "s-night"): "suspended", ("agent", "s-sus"): "suspended",
            ("agent", "s-dead"): "offline", ("agent", "s-gone"): "offline", ("agent", "s-silent"): "offline", ("agent", "nobody"): "unknown", ("agent", "Operator"): "unknown",
            ("task", "iam-rbac"): "running", ("task", "store-i18n"): "queued", ("task", "queue/j1"): "queued", ("task", "work/feature"): "blocked",
            ("task", "old-iam"): "done", ("task", "dropped"): "stopped", ("task", "odd"): "queued", ("task", "nope"): "unknown",
        }
        self.assertEqual({key: state for key, (state, _) in states.items()}, expected)
        self.assertTrue(all(cls == f"hl-{kind}-{state}" for (kind, _), (state, cls) in states.items()))
        self.assertEqual({(kind, state) for (kind, _), (state, _) in states.items()}, {(kind, state) for kind, state, _ in TABLE})

    def test_a_renamed_skill_names_its_successor_and_a_resting_agent_its_night_part(self):
        hints = {(kind, token_id): hint for kind, token_id, _, _, hint in self.data["marks"]}
        self.assertEqual(hints[("skill", "kvb-old-gate")], "/kvb-old-gate is renamed or legacy: use /kvb-check-gate")
        self.assertEqual((hints[("agent", "s-night")], hints[("agent", "s-sus")]), ("Night: drained", "Sus: suspended"))
        self.assertEqual(hints[("task", "iam-rbac")], "#iam-rbac (running): IAM roles")

    def test_skills_stay_unmarked_until_the_index_answered(self):
        self.assertEqual(self.data["unloaded"], 0)

    def test_the_legend_lists_decision_2_in_order_and_filters(self):
        self.assertEqual(self.data["legend"], [[kind, state, look, f"hl-{kind}-{state}"] for kind, state, look in TABLE])
        self.assertEqual(self.data["legendFiltered"], ["hl-skill-unknown", "hl-agent-unknown", "hl-task-unknown"])
        self.assertEqual(self.data["legendNone"], [])


class TestMarkStyles(unittest.TestCase):
    def test_every_mark_class_draws_colour_and_line_style(self):
        self.assertEqual(flaws((TEMPLATES / "style-ui.css").read_text(encoding="utf-8")), [])

    def test_a_mark_reduced_to_colour_alone_is_caught(self):
        css = (TEMPLATES / "style-ui.css").read_text(encoding="utf-8")
        broken = css.replace("text-decoration-style: wavy; ", "")
        self.assertNotEqual(broken, css)
        self.assertEqual(flaws(broken), ["hl-skill-unknown", "hl-agent-unknown", "hl-task-unknown"])

    def test_the_mirror_is_placed_through_custom_properties_only(self):
        source = (TEMPLATES / "page-field-marks.js").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"\.style\.(?!setProperty\()", source), [])
        self.assertNotIn('"style"', source)


class TestMirror(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = node(PAGE, str(TEMPLATES), json.dumps(WORLD))

    def test_the_mirror_waits_for_the_mic_frame_then_sits_right_before_the_field(self):
        self.assertEqual(self.data["unframed"], {"mirror": None, "marked": True})
        self.assertEqual(self.data["framed"], {"first": True, "host": True, "hidden": True, "observed": ["TEXTAREA", "DIV"]})

    def test_typing_marks_each_token_by_its_state(self):
        self.assertEqual(self.data["typed"]["text"], "ask @Main 2.0 about #iam-rbac and @nobody\n\u200b")
        self.assertEqual(self.data["typed"]["marks"], [["@Main 2.0", "field-mark hl-agent-live", "live"], ["#iam-rbac", "field-mark hl-task-running", "running"], ["@nobody", "field-mark hl-agent-unknown", "unknown"]])
        self.assertEqual(self.data["empty"], True)
        self.assertEqual(self.data["unloaded"], True)

    def test_the_mirror_follows_the_field_box_scroll_and_size(self):
        props = self.data["props"]
        self.assertEqual((props["--mark-left"], props["--mark-top"], props["--mark-height"], props["--mark-pad"], props["--mark-line"]), ("11px", "31px", "90px", "8px 10px 8px 10px", "20px"))
        self.assertFalse(self.data["styled"])
        self.assertEqual(self.data["scrolled"], "30px")
        self.assertEqual(self.data["resized"], "200px")

    def test_hovering_a_known_agent_opens_its_menu_and_every_mark_shows_its_tooltip(self):
        self.assertEqual(self.data["hoverAgent"], {"title": "Main 2.0: working", "timers": [400]})
        self.assertEqual(self.data["hoverTask"], {"title": "#iam-rbac (running): IAM roles", "timers": 0})
        self.assertEqual(self.data["hoverUnknown"]["timers"], 0)
        self.assertTrue(self.data["hoverUnknown"]["title"].startswith("@nobody: no agent"))
        self.assertEqual(self.data["touch"], 0)
        self.assertEqual(self.data["left"], "Message")
        self.assertEqual(self.data["opened"], [["agent", "s-main"]])


class TestWiring(unittest.TestCase):
    def test_every_slash_field_gets_a_mirror_and_each_state_load_redraws(self):
        slash = (TEMPLATES / "page-slash.js").read_text(encoding="utf-8")
        bind = slash[slash.index("function slashBind(field)") :]
        self.assertTrue(bind.startswith("function slashBind(field) {\n    fieldMarkFollow(field);"))
        self.assertIn("fieldMarkBind(field);\n  }", bind)
        self.assertIn("drawStream(true);\n      fieldMarksAll();", (TEMPLATES / "page-load.js").read_text(encoding="utf-8"))
        page = (TEMPLATES / "index.html.j2").read_text(encoding="utf-8")
        self.assertLess(page.index('{% include "mentions.js" %}'), page.index('{% include "field-marks.js" %}'))
        self.assertLess(page.index('{% include "page-mention.js" %}'), page.index('{% include "page-field-marks.js" %}'))

    def test_the_hub_serves_a_skills_successor_only_as_a_skill_name(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / SKILLS_INDEX
            rows = [
                {"name": "old", "description": "", "source": "x", "successor": "new"},
                {"name": "bad", "description": "", "source": "x", "successor": "rm -rf /"},
                {"name": "self", "description": "", "source": "x", "successor": "self"},
                {"name": "plain", "description": "", "source": "x", "successor": 3},
            ]
            file.write_text(json.dumps({"skills": rows}), encoding="utf-8")
            self.assertEqual([row.get("successor") for row in served(file)["skills"]], [None, "new", None, None])


if __name__ == "__main__":
    unittest.main()
