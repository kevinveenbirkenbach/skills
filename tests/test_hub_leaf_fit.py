from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import NAV

HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const [dir, scene, mutate] = [process.argv[1], process.argv[2], process.argv[3] === "unfitted"];
const [ROW, PAGER, CHROME, BLOCK, FOOT, SCROLLER] = [50, 30, 100, 150, 40, 250];
class El {
  constructor(tag, attrs) {
    Object.assign(this, {tag, attrs: {}, children: [], listeners: {}, dataset: {}, px: undefined});
    for (const [name, value] of Object.entries(attrs || {})) {
      if (name === "on") {
        Object.assign(this.listeners, value);
      } else if (value !== null && value !== undefined && value !== false) {
        this.attrs[name] = value === true ? "" : String(value);
      }
    }
  }
  get textContent() { return this.children.map((kid) => (kid instanceof El ? kid.textContent : String(kid))).join(""); }
  append(...kids) {
    const added = kids.flat(Infinity).filter((kid) => kid !== null && kid !== undefined && kid !== false);
    added.filter((kid) => kid instanceof El).forEach((kid) => { kid.parent = this; });
    this.children.push(...added);
  }
  closest() { return this.hidden ? this : this.parent ? this.parent.closest() : null; }
  replaceChildren(...kids) { this.children = []; this.append(...kids); }
  all() { return this.children.filter((kid) => kid instanceof El).flatMap((kid) => [kid, ...kid.all()]); }
}
const h = (tag, attrs, ...kids) => { const node = new El(tag, attrs); node.append(...kids); return node; };
const sized = (tag, px, id) => Object.assign(new El(tag, {"data-id": id}), {px});
const height = (node) => (node.px !== undefined ? node.px : String(node.attrs.class || "").includes("leaf-pager") ? PAGER : node.children.filter((kid) => kid instanceof El && !kid.hidden).reduce((sum, kid) => sum + height(kid), 0));
const root = new El("div");
const world = {client: 400, boxes: []};
const main = {
  get scrollHeight() { return Math.max(world.client, CHROME + height(root)); },
  get clientHeight() { return world.client; },
  querySelectorAll: () => world.boxes,
};
const frames = [];
const context = vm.createContext({
  Nav: require(`${dir}/nav.js`), h, Object, Math, Map, Set, String, Number, JSON,
  window: {innerHeight: 768, requestAnimationFrame: (run) => frames.push(run), setTimeout: () => 0, clearTimeout: () => null},
  document: {getElementById: () => main, querySelector: (selector) => root.all().find((node) => node.attrs["data-pager"] === /data-pager="([^"]+)"/.exec(selector)[1]) || null},
  getComputedStyle: (node) => ({overflowY: node.overflowY}), CSS: {escape: (text) => text}, viewShift: {running: false},
});
const source = fs.readFileSync(`${dir}/page-leafpager.js`, "utf8");
vm.runInContext(`${mutate ? source.replace("function fitLeaf() {", "function fitLeaf() {\n    return;") : source}\nthis.paging = leafPaging;\nthis.pages = leafPages;`, context);
const runFrames = () => {
  for (let round = 0; round < 10 && frames.length; round += 1) {
    frames.splice(0).forEach((run) => run());
  }
};
const list = (key, count, holder, paging) => {
  const slot = new El("div");
  holder.append(slot);
  const rows = Array.from({length: count}, (_, at) => `${key}${at}`);
  const draw = () => {
    const {shown, pager} = context.pagedRows(key, rows, draw, paging);
    slot.replaceChildren(...shown.map((row) => sized("li", ROW, row)), pager);
  };
  draw();
  return slot;
};
const read = (slot) => ({rows: slot.children.filter((kid) => kid.tag === "li").length, at: (slot.all().find((node) => String(node.attrs.class).includes("leaf-pager-at")) || {textContent: null}).textContent});
const over = () => main.scrollHeight - main.clientHeight;
const scenes = {
  one: () => {
    const slot = list("A", 30, root);
    runFrames();
    return {list: read(slot), over: over()};
  },
  two: () => {
    world.client = 600;
    const [a, b] = [list("A", 30, root), list("B", 8, root)];
    runFrames();
    return {a: read(a), b: read(b), over: over()};
  },
  gone: () => {
    list("C", 30, new El("div"));
    const slot = list("A", 30, root);
    runFrames();
    return {list: read(slot), over: over(), offPage: {size: context.pages.C.size, listed: context.paging.shown.has("C")}};
  },
  blocks: () => {
    const box = new El("form");
    root.append(box);
    const blocks = [1, 2, 3, 4].map((at) => sized("section", BLOCK, `b${at}`));
    context.pagedBlocks("form", box, blocks, [sized("div", FOOT, "foot")]);
    const kids = () => box.children.map((kid) => kid.attrs["data-id"] || kid.textContent);
    const before = kids();
    runFrames();
    const fitted = {kids: kids(), over: over()};
    box.all().find((node) => node.attrs["aria-label"] === "Next page").listeners.click();
    runFrames();
    return {before, fitted, next: kids()};
  },
  exempt: (exempt) => {
    const scroller = sized("div", SCROLLER, "scroller");
    const slot = new El("div");
    scroller.append(slot);
    root.append(scroller);
    const inner = list("A", 30, slot);
    world.boxes = [{get scrollHeight() { return height(slot); }, clientHeight: SCROLLER, overflowY: "auto", closest: () => (exempt ? {} : null)}];
    runFrames();
    return {list: read(inner), innerOver: height(slot) - SCROLLER};
  },
  regrow: () => {
    const banner = sized("div", 250, "banner");
    root.append(banner);
    const slot = list("A", 30, root);
    runFrames();
    const cut = read(slot);
    root.children = root.children.filter((kid) => kid !== banner);
    context.fitSoon();
    runFrames();
    return {cut, list: read(slot), over: over()};
  },
  first: () => {
    world.client = 600;
    const [a, lanes] = [list("A", 30, root), list("L", 8, root, {first: true})];
    runFrames();
    return {a: read(a), lanes: read(lanes), over: over()};
  },
  dots: () => {
    const slot = list("G", 3, root, {fixed: 1, label: (page) => page.join("+")});
    runFrames();
    const dots = () => slot.all().filter((node) => node.attrs.class === "leaf-pager-dot");
    const before = {...read(slot), dots: dots().map((dot) => [dot.attrs["aria-label"], dot.attrs["aria-current"] || null]), fitted: context.paging.shown.has("G"), pager: slot.all().find((node) => node.attrs["data-pager"] === "G").textContent};
    dots()[2].listeners.click();
    runFrames();
    return {before, after: {...read(slot), shown: slot.children.filter((kid) => kid.tag === "li").map((kid) => kid.attrs["data-id"])}};
  },
  spare: () => {
    const rows = ["x0", "a", "x1", "b", "c"];
    const paging = (fixed) => ({fixed, spare: (row) => row.startsWith("x")});
    const shown = (key, fixed) => context.pagedRows(key, rows, () => null, paging(fixed)).shown;
    return {paged: shown("S2", 2), fits: shown("S5", 5)};
  },
  weights: () => {
    const weight = (row) => (row === "c" ? 5 : 1);
    return {packed: context.weightedPages(["a", "b", "c", "d", "e"], 3, weight), empty: context.weightedPages([], 3, weight)};
  },
  aside: () => {
    const [tall, late, box] = [sized("section", 700, "tall"), new El("section"), new El("div")];
    const slot = list("A", 30, late);
    root.append(box);
    context.pagedBlocks("leaf", box, [tall, late], [], {fixed: 1, label: ([block]) => (block === tall ? "Tall" : "Late")});
    runFrames();
    const first = {over: over(), stuck: context.paging.stuck.has("A")};
    box.all().find((node) => node.attrs["aria-label"] === "Late").listeners.click();
    runFrames();
    return {first, list: read(slot), over: over()};
  },
  stray: () => {
    world.client = 600;
    world.boxes = [{scrollHeight: 500, clientHeight: SCROLLER, overflowY: "auto", closest: () => null}];
    const slot = list("A", 8, root);
    runFrames();
    return {list: read(slot), shown: context.paging.shown.get("A")};
  },
};
const found = scene === "code" ? scenes.exempt(true) : scene === "inner" ? scenes.exempt(false) : scenes[scene]();
console.log(JSON.stringify(found));
"""


def scene(name: str, mode: str = "fitted") -> dict:
    """Args:
        name: one, two, gone, blocks, code, inner, regrow, first, dots, spare, weights, aside or stray, the scenes of HARNESS.
        mode: fitted runs page-leafpager.js as it is, unfitted with fitLeaf() doing nothing.

    Returns:
        What the scene reads after the animation frames ran.
    """
    done = subprocess.run(["node", "-e", HARNESS, str(NAV.parent), name, mode], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "no node")
class TestLeafFit(unittest.TestCase):
    def test_a_list_taller_than_the_frame_shrinks_its_page_until_the_frame_holds_it(self):
        self.assertEqual(scene("one"), {"list": {"rows": 5, "at": "1/6"}, "over": 0})

    def test_negative_control_without_the_fit_the_window_height_page_overflows_the_frame(self):
        self.assertEqual(scene("one", "unfitted"), {"list": {"rows": 10, "at": "1/3"}, "over": 230})

    def test_two_lists_shrink_the_longer_one_first_and_end_level(self):
        self.assertEqual(scene("two"), {"a": {"rows": 4, "at": "1/8"}, "b": {"rows": 4, "at": "1/2"}, "over": 0})

    def test_a_list_that_left_the_page_is_dropped_and_keeps_its_page_size(self):
        self.assertEqual(scene("gone"), {"list": {"rows": 5, "at": "1/6"}, "over": 0, "offPage": {"size": 10, "listed": False}})

    def test_blocks_page_one_by_one_with_the_tail_on_every_page(self):
        self.assertEqual(scene("blocks"), {
            "before": ["b1", "b2", "b3", "b4", "foot"],
            "fitted": {"kids": ["b1", "◀1/4▶", "foot"], "over": 0},
            "next": ["b2", "◀2/4▶", "foot"],
        })

    def test_an_overflowing_scroll_box_shrinks_the_list_it_holds(self):
        self.assertEqual(scene("inner"), {"list": {"rows": 4, "at": "1/8"}, "innerOver": -20})

    def test_a_page_cut_while_something_else_overflowed_grows_back_once_the_room_is_free(self):
        self.assertEqual(scene("regrow"), {"cut": {"rows": 1, "at": "1/30"}, "list": {"rows": 5, "at": "1/6"}, "over": 0})

    def test_a_list_paged_first_shrinks_to_one_row_before_a_longer_list_gives_up_a_row(self):
        found = scene("first")
        self.assertEqual((found["lanes"]["rows"], found["over"]), (1, 0), found)
        self.assertGreater(found["a"]["rows"], found["lanes"]["rows"], found)
        self.assertEqual(scene("two")["b"]["rows"], 4)

    def test_a_fixed_page_keeps_one_group_per_page_and_its_dots_name_and_open_each_page(self):
        self.assertEqual(scene("dots"), {
            "before": {"rows": 1, "at": "1/3", "dots": [["G0", "page"], ["G1", None], ["G2", None]], "fitted": False, "pager": "◀1/3▶"},
            "after": {"rows": 1, "at": "3/3", "shown": ["G2"]},
        })

    def test_weighted_pages_hold_consecutive_entries_up_to_the_size_and_a_heavy_entry_alone(self):
        self.assertEqual(scene("weights"), {"packed": [[0, 2], [2, 3], [3, 5]], "empty": [[0, 0]]})

    def test_spare_entries_leave_the_pages_only_while_the_list_takes_more_than_one_page(self):
        self.assertEqual(scene("spare"), {"paged": ["a", "b"], "fits": ["x0", "a", "x1", "b", "c"]})

    def test_a_list_in_a_section_off_the_page_waits_and_shrinks_once_its_section_is_shown(self):
        found = scene("aside")
        self.assertGreater(found["first"]["over"], 0, found)
        self.assertEqual((found["first"]["stuck"], found["over"]), (False, 0), found)
        self.assertLess(found["list"]["rows"], 10, found)

    def test_a_list_whose_smaller_page_frees_no_pixel_keeps_its_page_beside_a_box_that_overflows_alone(self):
        self.assertEqual(scene("stray"), {"list": {"rows": 8, "at": None}, "shown": 8})

    def test_negative_control_a_code_or_diff_box_scrolls_by_design_and_shrinks_nothing(self):
        self.assertEqual(scene("code"), {"list": {"rows": 10, "at": "1/3"}, "innerOver": 280})


if __name__ == "__main__":
    unittest.main()
