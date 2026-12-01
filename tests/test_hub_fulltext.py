"""Exercise requirement 158: one full text tooltip for every shortened text of the hub, its content from the data."""

from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
CUT = re.compile(r"\b(?:short|cut|answerShort|headOf)\(|\.slice\(0, [A-Za-z0-9_ -]+\)\}…")
CALL = re.compile(r'\bh\("([a-z0-9]+)", \{([^{}]*)\}')
FULL = re.compile(r'\btitle:|"data-full"|\.\.\.named\(')
PROBE = r"""
const vm = require("vm");
const input = JSON.parse(process.argv[1]);
const matches = (node, selector) => selector.split(",").map((part) => part.trim()).some((part) => {
  const attr = part.match(/^\[([a-z-]+)(?:="([^"]*)")?\]$/);
  if (attr) {
    return attr[2] === undefined ? node.hasAttribute(attr[1]) : node.getAttribute(attr[1]) === attr[2];
  }
  return part.startsWith(".") ? node.className.split(" ").includes(part.slice(1)) : node.tag === part;
});
class El {
  constructor(tag) {
    Object.assign(this, {tag, attrs: {}, kids: [], parentElement: null, listeners: {}, hidden: false, className: "", style: {}, text: "", rect: {left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0}, scrollWidth: 0, clientWidth: 0, scrollHeight: 0, clientHeight: 0, computed: {overflowX: "visible", overflowY: "visible"}});
    this.classList = {toggle: (name, on) => {
      const names = this.className.split(" ").filter((one) => one && one !== name);
      this.className = [...names, ...(on ? [name] : [])].join(" ");
    }};
  }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  getAttribute(key) { return Object.hasOwn(this.attrs, key) ? this.attrs[key] : null; }
  hasAttribute(key) { return Object.hasOwn(this.attrs, key); }
  removeAttribute(key) { delete this.attrs[key]; }
  addEventListener(name, run) { (this.listeners[name] ||= []).push(run); }
  append(...nodes) {
    for (const node of nodes) {
      node.parentElement = this;
      this.kids.push(node);
    }
  }
  get textContent() { return this.text + this.kids.map((kid) => kid.textContent).join(""); }
  set textContent(value) { this.text = String(value); this.kids = []; }
  contains(node) {
    for (let at = node; at; at = at.parentElement) {
      if (at === this) {
        return true;
      }
    }
    return false;
  }
  closest(selector) {
    for (let at = this; at; at = at.parentElement) {
      if (matches(at, selector)) {
        return at;
      }
    }
    return null;
  }
  getBoundingClientRect() { return this.rect; }
  focus() {}
}
const listeners = {};
const body = new El("body");
const document = {body, createElement: (tag) => new El(tag), addEventListener: (name, run) => (listeners[name] ||= []).push(run)};
const timers = [];
const window = {innerWidth: 1920, innerHeight: 1080, setTimeout: (run) => timers.push(run), clearTimeout: () => null, addEventListener: () => null};
const fire = (name, event) => (listeners[name] || []).forEach((run) => run({preventDefault: () => null, stopImmediatePropagation: () => null, ...event}));
const flush = () => timers.splice(0).forEach((run) => run());
const sandbox = {document, window, getComputedStyle: (node) => node.computed, navigator: {clipboard: {writeText: async (text) => { out.copied = text; }}}, out: {}};
const out = sandbox.out;
vm.runInNewContext(`${input.code}\nthis.FullText = FullText;`, sandbox);
const F = sandbox.FullText;
(async () => {
F.boot(document);
const tip = body.kids[0];
tip.rect = {left: 0, top: 0, right: 900, bottom: 300, width: 900, height: 300};

const card = new El("h2");
card.className = "match-title";
card.setAttribute("data-full", input.long);
card.text = `${input.long.slice(0, 119)}…`;
card.rect = {left: 1500, top: 900, right: 1900, bottom: 940, width: 400, height: 40};
const hint = new El("button");
hint.setAttribute("title", "Bookmark: save this filter");
hint.text = "Bookmark";
const path = new El("code");
path.setAttribute("title", "/home/me/repo/src/a/very/long/path/to/file.py");
path.text = "/home/me/repo/src/a/very/lo";
Object.assign(path, {scrollWidth: 400, clientWidth: 120, computed: {overflowX: "hidden", overflowY: "hidden"}});
path.rect = {left: 20, top: 30, right: 140, bottom: 50, width: 120, height: 20};
const spill = new El("button");
spill.setAttribute("title", "CPU: the share of CPU time spent busy");
spill.text = "CPU";
Object.assign(spill, {scrollWidth: 90, clientWidth: 40});
body.append(card, hint, path, spill);

out.fromData = [F.fullOf(card).length, F.fullOf(hint), F.fullOf(path)];
out.spill = F.fullOf(spill);
fire("pointerover", {target: card, pointerType: "mouse"});
out.beforeDelay = F.open();
flush();
out.card = {open: F.open(), text: tip.kids[0].textContent.length, at: [tip.style.left, tip.style.top], code: tip.kids[0].className, describes: card.getAttribute("aria-describedby")};
tip.kids[1].listeners.click[0]();
await new Promise((done) => setImmediate(done));
out.copied = out.copied.length;
out.stopped = 0;
fire("keydown", {key: "Escape", stopImmediatePropagation: () => { out.stopped += 1; }, preventDefault: () => { out.stopped += 1; }});
out.escaped = F.open();

fire("pointerover", {target: path, pointerType: "pen"});
flush();
out.path = {open: F.open(), text: tip.kids[0].textContent, code: tip.kids[0].className, title: path.getAttribute("title"), aside: path.getAttribute("data-full-title")};
fire("pointerout", {target: path, relatedTarget: tip});
fire("pointerover", {target: tip, pointerType: "mouse"});
out.stays = F.open();
F.hide();
out.restored = [path.getAttribute("title"), path.getAttribute("data-full-title")];
fire("pointerover", {target: hint, pointerType: "mouse"});
flush();
out.hint = F.open();
fire("pointerdown", {target: card, pointerType: "touch"});
flush();
out.press = F.open();
F.hide();
fire("focusin", {target: path});
out.focus = F.open();
fire("keydown", {key: "Escape"});
fire("focusin", {target: path});
out.refocus = F.open();
fire("focusout", {target: path});
fire("focusin", {target: path});
out.later = F.open();
F.hide();

out.places = input.rooms.map(([width, height]) => {
  const size = {width: Math.round(width * 0.6), height: Math.round(height * 0.5)};
  return [[0, 0], [width - 10, height - 10], [width / 2, height - 60], [width - 200, 20]].map(([left, top]) => {
    const spot = F.place({left, top, right: left + 100, bottom: top + 20}, size, {width, height});
    return spot.left >= 0 && spot.top >= 0 && spot.left + size.width <= width && spot.top + size.height <= height;
  });
});
console.log(JSON.stringify(out));
})();
"""


def probed(changes: tuple[str, str] | None = None) -> dict:
    """Args:
        changes: (old, new) replaced once in fulltext.js for a negative control.

    Returns:
        What PROBE found driving the tooltip over a long headline, a hint and a cut path.
    """
    code = (TEMPLATES / "fulltext.js").read_text(encoding="utf-8")
    if changes:
        if changes[0] not in code:
            raise AssertionError(f"fulltext.js lost {changes[0]!r}")
        code = code.replace(*changes, 1)
    payload = {"code": code, "long": "Q" * 1180 + " end of the question", "rooms": [[1920, 1080], [390, 844]]}
    done = subprocess.run(["node", "-e", PROBE, json.dumps(payload)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestTooltip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_full_text_comes_from_the_data_field_and_a_plain_hint_keeps_its_native_title(self):
        self.assertEqual(self.data["fromData"], [1200, None, "/home/me/repo/src/a/very/long/path/to/file.py"])

    def test_esc_keeps_the_tooltip_shut_when_the_focus_returns_to_its_anchor(self):
        self.assertEqual((self.data["refocus"], self.data["later"]), (False, True))

    def test_negative_control_without_the_mute_the_returned_focus_reopens_it(self):
        found = probed(("found && found.node !== view.quiet", "found"))
        self.assertTrue(found["refocus"])

    def test_a_label_whose_overflow_stays_visible_is_not_shortened_and_keeps_its_title(self):
        self.assertIsNone(self.data["spill"])

    def test_negative_control_counting_visible_overflow_tooltips_a_whole_label(self):
        found = probed(("(CLIPS.has(look.overflowX) && one.scrollWidth", "(look && one.scrollWidth"))
        self.assertEqual(found["spill"], "CPU: the share of CPU time spent busy")

    def test_a_1200_character_question_shows_all_1200_characters_after_300_ms(self):
        self.assertFalse(self.data["beforeDelay"])
        card = self.data["card"]
        self.assertEqual((card["open"], card["text"], card["describes"]), (True, 1200, "fulltext"), card)
        self.assertNotIn("fulltext-code", card["code"])

    def test_copy_copies_the_whole_text_and_esc_closes_it(self):
        self.assertEqual(self.data["copied"], 1200)
        self.assertFalse(self.data["escaped"])

    def test_esc_still_reaches_the_menu_or_popup_under_the_tooltip(self):
        self.assertEqual(self.data["stopped"], 0)
        swallowed = probed(("      const anchor = view.anchor;\n      hide();", "      event.stopImmediatePropagation();\n      const anchor = view.anchor;\n      hide();"))
        self.assertEqual(swallowed["stopped"], 1)

    def test_a_cut_path_shows_in_monospace_and_its_title_moves_aside_while_open(self):
        path = self.data["path"]
        self.assertEqual((path["open"], path["text"], path["title"], path["aside"]), (True, "/home/me/repo/src/a/very/long/path/to/file.py", None, "/home/me/repo/src/a/very/long/path/to/file.py"))
        self.assertIn("fulltext-code", path["code"])
        self.assertEqual(self.data["restored"], ["/home/me/repo/src/a/very/long/path/to/file.py", None])

    def test_the_pointer_can_move_into_the_tooltip_and_it_stays(self):
        self.assertTrue(self.data["stays"])

    def test_an_unshortened_hint_opens_no_tooltip_a_long_press_and_a_focus_do(self):
        self.assertFalse(self.data["hint"])
        self.assertTrue(self.data["press"])
        self.assertTrue(self.data["focus"])

    def test_the_tooltip_is_placed_inside_the_window_at_1920_and_390(self):
        self.assertEqual(self.data["places"], [[True] * 4, [True] * 4])

    def test_negative_control_a_tooltip_reading_the_screen_text_shows_the_cut_question(self):
        data = probed(("    view.text = found.text;\n", "    view.text = found.node.textContent;\n    found.text = view.text;\n"))
        self.assertNotEqual(data["card"]["text"], 1200)


def uncovered(texts: dict[str, str]) -> list[str]:
    """Args:
        texts: page script name to source.

    Returns:
        name:line for every text the code shortens inside an h() element that carries neither a title, data-full nor
        named(): the tooltip would have no full text to show.
    """
    found = []
    for name, text in texts.items():
        for number, line in enumerate(text.splitlines(), 1):
            for cut in CUT.finditer(line):
                calls = [call for call in CALL.finditer(line) if call.start() < cut.start()]
                if calls and not FULL.search(calls[-1].group(2)):
                    found.append(f"{name}:{number}")
    return sorted(set(found))


class TestStaticCheck(unittest.TestCase):
    def test_every_shortened_text_of_the_page_carries_its_full_text(self):
        texts = {path.name: path.read_text(encoding="utf-8") for path in sorted(TEMPLATES.glob("*.js"))}
        self.assertEqual(uncovered(texts), [])

    def test_negative_control_a_cut_label_without_its_full_text_is_found(self):
        self.assertEqual(uncovered({"page-x.js": 'h("span", {class: "undo-label"}, short(entry.label))'}), ["page-x.js:1"])
        self.assertEqual(uncovered({"page-x.js": 'h("span", {class: "undo-label", "data-full": entry.label}, short(entry.label))'}), [])


if __name__ == "__main__":
    unittest.main()
