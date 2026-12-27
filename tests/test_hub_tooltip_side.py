from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

FULLTEXT = HUB / "templates" / "fulltext.js"
ORDER = "[corner(v), beside(h), beside(FLIP[h]), corner(FLIP[v])]"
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
    this.classList = {toggle: () => null};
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
const document = {body, activeElement: null, getSelection: () => "", createElement: (tag) => new El(tag), addEventListener: (name, run) => (listeners[name] ||= []).push(run)};
const clock = {t: 1000, id: 0, due: new Map()};
const advance = (ms) => {
  const end = clock.t + ms;
  for (let next = [...clock.due].filter(([, one]) => one.at <= end).sort((a, b) => a[1].at - b[1].at)[0]; next; next = [...clock.due].filter(([, one]) => one.at <= end).sort((a, b) => a[1].at - b[1].at)[0]) {
    clock.due.delete(next[0]);
    clock.t = next[1].at;
    next[1].run();
  }
  clock.t = end;
};
const window = {innerWidth: 1366, innerHeight: 768, addEventListener: () => null,
  setTimeout: (run, ms) => { clock.id += 1; clock.due.set(clock.id, {run, at: clock.t + (ms || 0)}); return clock.id; },
  clearTimeout: (id) => clock.due.delete(id)};
const fire = (name, event) => (listeners[name] || []).forEach((run) => run({preventDefault: () => null, stopImmediatePropagation: () => null, ...event}));
const sandbox = {document, window, Date: {now: () => clock.t}, getComputedStyle: (node) => node.computed, navigator: {clipboard: {writeText: async () => null}}};
const moveTo = (target, clientX, clientY, kind = "pointermove") => {
  advance(20);
  fire(kind, {target, pointerType: "mouse", clientX, clientY});
};
vm.runInNewContext(`${input.code}\nthis.FullText = FullText;`, sandbox);
const F = sandbox.FullText;
const out = {};

const GAP = 8;
const room = {width: 1366, height: 768};
const size = {width: 200, height: 60};
const middle = {left: 600, top: 380, right: 700, bottom: 400};
const at = (left, top) => ({left, top, right: left + 100, bottom: top + 20});
const spotOf = (anchor, shape, motion) => {
  const spot = F.place(anchor, shape, room, motion);
  const box = {left: spot.left, top: spot.top, right: spot.left + shape.width, bottom: spot.top + shape.height};
  const inside = box.left >= GAP && box.top >= GAP && box.right <= room.width - GAP && box.bottom <= room.height - GAP;
  const covers = box.left < anchor.right && box.right > anchor.left && box.top < anchor.bottom && box.bottom > anchor.top;
  return {...spot, inside, covers};
};
out.quadrants = {
  downRight: spotOf(middle, size, {dx: 20, dy: 30, x: 650, y: 390}),
  downLeft: spotOf(middle, size, {dx: -20, dy: 30, x: 650, y: 390}),
  upRight: spotOf(middle, size, {dx: 20, dy: -30, x: 650, y: 390}),
  upLeft: spotOf(middle, size, {dx: -20, dy: -30, x: 650, y: 390}),
  noPointer: spotOf(middle, size, {dx: 20, dy: 30}),
  still: spotOf(middle, size, null),
  none: F.place(middle, size, room),
};
out.edges = {
  downAtBottom: spotOf(at(600, 720), size, {dx: 0, dy: 30, x: 650, y: 730}),
  downAtBottomRight: spotOf(at(1200, 720), size, {dx: 0, dy: 30, x: 1250, y: 730}),
  downAtBottomTall: spotOf(at(600, 720), {width: 200, height: 720}, {dx: 0, dy: 30, x: 650, y: 730}),
  downAtTop: spotOf(at(600, 20), size, {dx: 0, dy: 30, x: 650, y: 30}),
  downRightAtTopRight: spotOf(at(1250, 20), size, {dx: 20, dy: 30, x: 1300, y: 30}),
  rightAtRight: spotOf(at(1250, 380), size, {dx: 30, dy: 1, x: 1300, y: 390}),
  leftAtLeft: spotOf(at(20, 380), size, {dx: -30, dy: 1, x: 60, y: 390}),
  wideAtTop: spotOf(at(600, 20), {width: 1300, height: 60}, {dx: 0, dy: 30, x: 650, y: 30}),
  huge: spotOf(middle, {width: 1300, height: 752}, {dx: 20, dy: 30, x: 650, y: 390}),
};
const sweep = {spots: 0, outside: [], covered: [], toward: []};
for (let left = 0; left <= 1266; left += 211) {
  for (let top = 0; top <= 748; top += 68) {
    for (const [dx, dy] of [[20, 30], [-20, 30], [20, -30], [-20, -30], [0, 30], [30, 0], [0, -30], [-30, 0]]) {
      for (const shape of [{width: 120, height: 40}, {width: 400, height: 120}]) {
        const anchor = at(left, top);
        const spot = spotOf(anchor, shape, {dx, dy, x: left + 50, y: top + 10});
        sweep.spots += 1;
        const name = `${left},${top},${dx},${dy},${shape.width}`;
        if (!spot.inside) {
          sweep.outside.push(name);
        }
        if (spot.covers) {
          sweep.covered.push(name);
        }
        const roomAway = dy > 0 ? anchor.top - 2 * GAP >= shape.height : dy < 0 ? room.height - anchor.bottom - 2 * GAP >= shape.height : false;
        const ahead = dy > 0 ? "below" : "above";
        if (roomAway && spot.side.split("-").includes(ahead)) {
          sweep.toward.push(name);
        }
      }
    }
  }
}
out.sweep = sweep;
out.heading = [
  F.heading([{x: 10, y: 10, t: 0}, {x: 12, y: 40, t: 100}], 120),
  F.heading([{x: 10, y: 10, t: -200}, {x: 12, y: 12, t: 100}], 120),
  F.heading([{x: 10, y: 10, t: 0}, {x: 12, y: 12, t: 100}], 120),
  F.heading([{x: 10, y: 10, t: 100}], 120),
];

F.boot(document);
const tip = body.kids[0];
tip.rect = {left: 0, top: 0, right: 200, bottom: 60, width: 200, height: 60};
const entry = new El("div");
entry.className = "slash-option";
entry.setAttribute("title", "The whole radio message as the preview shows it");
entry.text = "The whole radio";
entry.rect = middle;
const icon = new El("button");
icon.setAttribute("title", "Bookmark: save this filter");
icon.rect = {left: 1000, top: 20, right: 1030, bottom: 50};
const inner = new El("span");
entry.append(inner);
body.append(entry, icon);

moveTo(body, 600, 330);
moveTo(body, 620, 360);
moveTo(entry, 640, 385, "pointerover");
out.stashed = [entry.getAttribute("title"), entry.getAttribute("data-full-title"), F.open()];
advance(input.delay - 1);
out.early = F.open();
advance(1);
out.down = {open: F.open(), side: tip.getAttribute("data-side"), left: tip.style.left, top: tip.style.top, text: tip.kids[0].textContent};
const pinned = [tip.style.left, tip.style.top];
moveTo(inner, 690, 385);
moveTo(inner, 698, 386, "pointerover");
advance(input.delay);
out.stays = {open: F.open(), same: tip.style.left === pinned[0] && tip.style.top === pinned[1], side: tip.getAttribute("data-side")};
fire("pointerout", {target: entry, relatedTarget: body});
advance(input.delay);
out.left = {open: F.open(), title: entry.getAttribute("title")};

advance(1000);
moveTo(body, 690, 470);
moveTo(body, 670, 440);
moveTo(entry, 650, 395, "pointerover");
advance(300);
moveTo(entry, 648, 393);
advance(input.delay - 1);
out.restless = F.open();
advance(1);
out.up = {open: F.open(), side: tip.getAttribute("data-side")};
F.hide();

fire("pointerdown", {target: body, pointerType: "mouse"});
fire("focusin", {target: icon});
out.clickFocus = F.open();
fire("keydown", {key: "Tab"});
fire("focusin", {target: icon});
out.keyFocus = {open: F.open(), side: tip.getAttribute("data-side"), label: icon.getAttribute("aria-label")};
F.hide();

const plain = new El("button");
plain.text = "Save";
F.tip(plain, "Save the filter");
const bare = new El("button");
bare.setAttribute("title", "old");
F.tip(bare, "Bookmark");
out.tip = [plain.getAttribute("data-tip"), plain.getAttribute("aria-label"), bare.getAttribute("title"), bare.getAttribute("aria-label"), F.hintOf(bare)];

fire("pointerout", {target: entry, relatedTarget: body});
advance(1000);
moveTo(body, 600, 330);
moveTo(body, 620, 360);
moveTo(entry, 640, 385, "pointerover");
advance(300);
moveTo(entry, 642, 386);
advance(input.delay);
out.nudged = {open: F.open(), side: tip.getAttribute("data-side")};
console.log(JSON.stringify(out));
"""


def probed(changes: tuple[str, str] | None = None, delay: int = 600) -> dict:
    """Args:
        changes: (old, new) replaced once in fulltext.js for a negative control.
        delay: the rest in ms the probe waits for before it expects the tooltip.

    Returns:
        What PROBE found placing the tooltip by hand and through pointer motion over a fake page.
    """
    code = FULLTEXT.read_text(encoding="utf-8")
    if changes:
        if changes[0] not in code:
            raise AssertionError(f"fulltext.js lost {changes[0]!r}")
        code = code.replace(*changes, 1)
    done = subprocess.run(["node", "-e", PROBE, json.dumps({"code": code, "delay": delay})], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def sides(spots: dict) -> dict:
    """Args:
        spots: name to a place() result.

    Returns:
        name to its side.
    """
    return {name: spot["side"] for name, spot in spots.items()}


class TestTooltipSide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_it_opens_in_the_quadrant_opposite_the_motion_from_the_pointer(self):
        quadrants = self.data["quadrants"]
        self.assertEqual(sides(quadrants), {"downRight": "above-left", "downLeft": "above-right", "upRight": "below-left", "upLeft": "below-right",
                                            "noPointer": "above-left", "still": "below-right", "none": "below-right"})
        self.assertEqual([(quadrants[name]["left"], quadrants[name]["top"]) for name in ("downRight", "downLeft", "upRight", "upLeft", "noPointer", "still")],
                         [(450, 312), (650, 312), (450, 408), (650, 408), (500, 312), (600, 408)])
        self.assertTrue(all(spot["inside"] and not spot["covers"] for name, spot in quadrants.items() if name != "none"), quadrants)

    def test_at_an_edge_it_falls_back_beside_the_element_never_toward_the_motion_while_room_is_left(self):
        edges = self.data["edges"]
        self.assertEqual(sides(edges), {"downAtBottom": "above-right", "downAtBottomRight": "above-left", "downAtBottomTall": "right", "downAtTop": "right",
                                        "downRightAtTopRight": "left", "rightAtRight": "above-left", "leftAtLeft": "above-right", "wideAtTop": "below-right", "huge": "pinned"})
        self.assertTrue(all(spot["inside"] for spot in edges.values()), edges)
        self.assertEqual([name for name, spot in edges.items() if spot["covers"]], ["huge"])

    def test_every_spot_of_a_sweep_stays_inside_the_window_off_the_element_and_away_from_the_motion(self):
        sweep = self.data["sweep"]
        self.assertGreater(sweep["spots"], 1000)
        self.assertEqual((sweep["outside"], sweep["covered"], sweep["toward"]), ([], [], []))

    def test_the_heading_is_the_motion_of_the_last_150_ms_and_a_still_pointer_has_none(self):
        self.assertEqual(self.data["heading"], [{"dx": 2, "dy": 30, "x": 12, "y": 40}, None, None, None])

    def test_it_opens_only_after_600_ms_of_rest_and_a_move_restarts_the_wait(self):
        self.assertFalse(self.data["early"])
        self.assertTrue(self.data["down"]["open"])
        self.assertFalse(self.data["restless"])
        self.assertTrue(self.data["up"]["open"])

    def test_hovering_down_right_onto_an_entry_opens_its_preview_up_left_and_up_left_down_right(self):
        self.assertEqual(self.data["down"]["side"], "above-left")
        self.assertEqual(self.data["down"]["text"], "The whole radio message as the preview shows it")
        self.assertEqual(self.data["up"]["side"], "below-right")

    def test_the_native_title_leaves_at_once_and_comes_back_on_leave(self):
        self.assertEqual(self.data["stashed"], [None, "The whole radio message as the preview shows it", False])
        self.assertEqual(self.data["left"], {"open": False, "title": "The whole radio message as the preview shows it"})

    def test_moving_inside_the_element_does_not_move_the_open_tooltip(self):
        self.assertEqual(self.data["stays"], {"open": True, "same": True, "side": "above-left"})

    def test_keyboard_focus_opens_a_hint_at_once_below_right_and_a_click_focus_opens_none(self):
        self.assertFalse(self.data["clickFocus"])
        self.assertEqual(self.data["keyFocus"], {"open": True, "side": "below-right", "label": "Bookmark: save this filter"})

    def test_tip_gives_a_hub_tooltip_and_keeps_a_name_for_screen_readers(self):
        self.assertEqual(self.data["tip"], ["Save the filter", None, None, "Bookmark", "Bookmark"])

    def test_negative_control_a_tooltip_following_the_motion_fails_the_quadrant_and_sweep_checks(self):
        toward = probed((ORDER, "[corner(FLIP[v]), beside(h), beside(FLIP[h]), corner(v)]"))
        self.assertNotEqual(sides(toward["quadrants"])["downRight"], "above-left")
        self.assertEqual(toward["down"]["side"], "below-left")
        self.assertNotEqual(toward["sweep"]["toward"], [])

    def test_negative_control_an_unclamped_corner_leaves_the_window(self):
        loose = probed(("left: across(h === \"left\" ? x - size.width : x)", "left: h === \"left\" ? x - size.width : x"))
        self.assertNotEqual(loose["sweep"]["outside"], [])

    def test_a_nudge_below_the_still_threshold_keeps_the_quadrant_of_the_last_real_motion(self):
        self.assertEqual(self.data["nudged"], {"open": True, "side": "above-left"})

    def test_negative_control_a_zero_motion_that_forgets_the_last_heading_falls_back_below_right(self):
        forgetful = probed(("view.motion = heading(view.trail, now) || view.motion;", "view.motion = heading(view.trail, now);"))
        self.assertEqual(forgetful["nudged"], {"open": True, "side": "below-right"})

    def test_negative_control_the_old_300_ms_delay_opens_before_the_rest(self):
        early = probed(("const DELAY = 600;", "const DELAY = 300;"))
        self.assertTrue(early["early"])


if __name__ == "__main__":
    unittest.main()
