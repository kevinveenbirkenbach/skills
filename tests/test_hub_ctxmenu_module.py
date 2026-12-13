from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import HUB

TEMPLATES = HUB / "templates"
COMPONENT = {"ctxmenu.js", "page-context.js", "page-ctxlist.js", "page-ctxradial.js"}
BUILDS = re.compile(r'\bh\(\s*"[a-z]+",\s*\{[^}]*\bclass:\s*"[^"]*\bctx-(?:menu|radial)\b')
MENU_ROLE = re.compile(r"""role:\s*["']menu["']|role=["']menu["']""")
RIGHT_CLICK = re.compile(r"""["']?contextmenu["']?\s*[:,]""")
PROBE = r"""
const ContextMenu = require(process.argv[1]);
const out = {};
const item = (label, extra) => ({label, hint: label, run: () => null, ...extra});
const sections = [
  {scope: "element", title: "Task work/x", items: [item("Delete task", {group: "danger"}), item("Copy task id", {group: "share"}), item("Pause"), item("Open task", {group: "navigate"}), item("Pin to Home › Task", {area: {}})]},
  {scope: "tasks", title: "Tasks", items: [item("Tasks: Board")]},
  {scope: "general", title: "General", items: [item("Drain", {group: "danger"}), item("Pause the queue"), item("View: Home", {group: "navigate"})]},
];
const views = ["tasks", "sky", "match-show"];
const labels = (groups) => groups.map((group) => [group.id, group.title, group.danger, group.items.map((one) => one.label)]);
const built = ContextMenu.build(sections, {views, recent: []});
out.groups = labels(built);
out.rows = built.flatMap((group) => group.items.map((one) => [one.label, one.section, one.group, one.icon]));
out.filtered = labels(ContextMenu.filter(built, "pau"));
out.filteredCase = labels(ContextMenu.filter(built, "PAU"));
out.unfiltered = ContextMenu.filter(built, "").length === built.length;
let store = ContextMenu.remember({}, "task", "Pause");
out.nextTask = labels(ContextMenu.build(sections, {views, recent: ContextMenu.recentOf(store, "task")}))[0];
out.otherKind = labels(ContextMenu.build(sections, {views, recent: ContextMenu.recentOf(store, "agent")}))[0][0];
["Copy task id", "Open task", "Pin to Home › Task", "Pause"].forEach((label) => { store = ContextMenu.remember(store, "task", label); });
out.recentTask = ContextMenu.recentOf(store, "task");
out.dangerNotRecent = labels(ContextMenu.build(sections, {views, recent: ["Delete task", "Pause"]}))[0];
out.malformed = [ContextMenu.recentOf(null, "task"), ContextMenu.recentOf({task: "x"}, "task"), ContextMenu.recentOf([], "task")];
const refused = (items) => {
  try {
    ContextMenu.build([{scope: "element", title: "x", items}], {views, recent: []});
    return null;
  } catch (error) {
    return error.message;
  }
};
out.oneLevel = refused([item("Move to", {items: [item("Lane A"), item("Lane B")]})]);
out.twoLevels = refused([item("Move to", {items: [item("Lane A", {items: [item("Deeper")]})]})]);
out.subFiltered = labels(ContextMenu.filter(ContextMenu.build([{scope: "element", title: "x", items: [item("Move to", {items: [item("Lane A"), item("Lane B")]})]}], {views, recent: []}), "lane b")).map(([id]) => id);
out.subKept = ContextMenu.filter(ContextMenu.build([{scope: "element", title: "x", items: [item("Move to", {items: [item("Lane A"), item("Lane B")]})]}], {views, recent: []}), "lane b")[0].items[0].items.map((one) => one.label);
const ring = ContextMenu.radial(built);
out.radial = ring.map((segment) => [segment.item.label, segment.group, Boolean(segment.more)]);
const many = ContextMenu.build([{scope: "element", title: "x", items: Array.from({length: 11}, (_, index) => item(`Action ${index}`))}], {views, recent: []});
out.big = ContextMenu.radial(many).map((segment) => [segment.item.label, Boolean(segment.more)]);
out.stick = [[0, -1], [1, 0], [0, 1], [-1, 0], [0.1, 0.1], [0.7, -0.7]].map(([x, y]) => ContextMenu.segmentAt(8, x, y));
out.emptyRing = ContextMenu.segmentAt(0, 0, -1);
console.log(JSON.stringify(out));
"""


def probe() -> dict:
    done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "ctxmenu.js")], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr.strip()[:1500])
    return json.loads(done.stdout)


def own_menus(folder: Path) -> list[str]:
    """Returns:
        Every template script outside the component that builds a ctx-menu element, or builds a role=menu element in
        a file that also handles the contextmenu event.
    """
    found = []
    for path in sorted(folder.rglob("*.js")):
        if path.name in COMPONENT and path.parent == folder:
            continue
        text = path.read_text(encoding="utf-8")
        if BUILDS.search(text) or (MENU_ROLE.search(text) and RIGHT_CLICK.search(text)):
            found.append(str(path.relative_to(folder)))
    return found


@unittest.skipUnless(shutil.which("node"), "no node")
class TestContextMenuBuilder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe()

    def test_the_groups_follow_the_fixed_order_with_the_dangerous_one_last_and_red(self):
        self.assertEqual(self.data["groups"], [
            ["object", "Actions", False, ["Pause", "Pause the queue"]],
            ["navigate", "Go to", False, ["Open task", "View: Home"]],
            ["view", "View and filter", False, ["Pin to Home › Task", "Tasks: Board"]],
            ["share", "Share and copy", False, ["Copy task id"]],
            ["danger", "Dangerous", True, ["Delete task", "Drain"]],
        ])

    def test_every_row_keeps_its_section_and_carries_an_icon(self):
        rows = {label: (section, group, icon) for label, section, group, icon in self.data["rows"]}
        self.assertEqual(rows["Tasks: Board"][:2], ("tasks", "view"))
        self.assertEqual(rows["Delete task"][:2], ("element", "danger"))
        self.assertTrue(all(icon.startswith("bi-") for _, _, icon in rows.values()), rows)

    def test_typing_pau_leaves_only_the_rows_whose_label_holds_it(self):
        self.assertEqual(self.data["filtered"], [["object", "Actions", False, ["Pause", "Pause the queue"]]])
        self.assertEqual(self.data["filteredCase"], self.data["filtered"])
        self.assertTrue(self.data["unfiltered"])

    def test_after_pause_on_a_task_the_next_task_menu_lists_it_in_the_recent_group(self):
        self.assertEqual(self.data["nextTask"], ["recent", "Recent", False, ["Pause"]])
        self.assertEqual(self.data["otherKind"], "object")

    def test_recents_keep_the_three_newest_per_type_and_never_a_dangerous_one(self):
        self.assertEqual(self.data["recentTask"], ["Pause", "Pin to Home › Task", "Open task"])
        self.assertEqual(self.data["dangerNotRecent"], ["recent", "Recent", False, ["Pause"]])
        self.assertEqual(self.data["malformed"], [[], [], []])

    def test_a_submenu_inside_a_submenu_is_refused_by_the_builder(self):
        self.assertIsNone(self.data["oneLevel"])
        self.assertIn("a submenu inside a submenu is refused", self.data["twoLevels"])

    def test_the_filter_narrows_a_submenu_to_its_matching_rows(self):
        self.assertEqual(self.data["subFiltered"], ["object"])
        self.assertEqual(self.data["subKept"], ["Lane B"])

    def test_the_ring_holds_the_same_actions_in_group_order_and_folds_the_rest_into_more(self):
        flat = [label for _, _, _, labels in self.data["groups"] for label in labels]
        self.assertEqual(len(flat), 9)
        self.assertEqual([label for label, _, _ in self.data["radial"]], [*flat[:7], "More …"])
        self.assertEqual([group for _, group, _ in self.data["radial"]][:7], ["object", "object", "navigate", "navigate", "view", "view", "share"])
        self.assertEqual(len(self.data["big"]), 8)
        self.assertEqual(self.data["big"][-1], ["More …", True])
        self.assertEqual([label for label, _ in self.data["big"][:7]], [f"Action {index}" for index in range(7)])

    def test_the_stick_points_at_the_segment_clockwise_from_the_top(self):
        self.assertEqual(self.data["stick"], [0, 2, 4, 6, -1, 1])
        self.assertEqual(self.data["emptyRing"], -1)


class TestOneContextMenu(unittest.TestCase):
    def test_no_module_outside_the_component_builds_its_own_context_menu_element(self):
        self.assertEqual(own_menus(TEMPLATES), [])

    def test_a_planted_own_menu_is_caught(self):
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch)
            shutil.copytree(TEMPLATES, copy, dirs_exist_ok=True)
            (copy / "page-rogue.js").write_text('  const rogue = () => h("div", {class: "ctx-menu", role: "menu"});\n', encoding="utf-8")
            (copy / "page-rogue-two.js").write_text('  node.addEventListener("contextmenu", () => h("ul", {role: "menu"}));\n', encoding="utf-8")
            self.assertEqual(own_menus(copy), ["page-rogue-two.js", "page-rogue.js"])


if __name__ == "__main__":
    unittest.main()
