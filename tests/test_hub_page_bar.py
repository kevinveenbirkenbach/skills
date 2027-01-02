from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest

from hub_support import HUB, template_files

TEMPLATES = HUB / "templates"
PAGES = {
    "page-agentlines.js": {"resources"},
    "page-stream.js": {"stream"},
    "page-artifacts.js": {"artifacts"},
    "page-packages.js": {"artifacts"},
    "page-graph-charts.js": {"agents"},
    "page-audit.js": {"audit"},
    "page-tasks.js": {"inbox", "tasks"},
    "page-match.js": {"match"},
    "page-resources.js": {"resources"},
    "page-machine.js": {"resources"},
    "page-firewall.js": {"rules"},
    "page-data.js": {"data"},
    "page-leaks.js": {"leaks"},
    "page-harbour.js": {"harbour"},
    "harbour/island/page.js": {"harbour"},
    "harbour/galaxy/page.js": {"harbour"},
    "queue/page.js": {"tasks"},
}
PROBE = """
const PageBar = require(process.argv[1]);
class Slot {
  constructor() { this.childNodes = []; this.attrs = new Set(); this.swaps = 0; }
  get firstChild() { return this.childNodes[0] || null; }
  replaceChildren(...nodes) { this.childNodes = nodes; this.swaps += 1; }
  toggleAttribute(name, on) { if (on) { this.attrs.add(name); } else { this.attrs.delete(name); } }
}
const tools = new Slot();
const hidden = new Slot();
PageBar.attach(PageBar.TOOLS, tools);
PageBar.attach(PageBar.HIDDEN, hidden);
const label = (slot) => slot.childNodes.map((node) => node.label);
const read = (slot) => ({shown: label(slot), empty: slot.attrs.has("data-empty"), swaps: slot.swaps});
const steps = {};

PageBar.begin("tasks");
const tasksBar = {label: "Tasks"};
steps.claimed = PageBar.tools("tasks", tasksBar);
PageBar.show();
steps.tasks = {tools: read(tools), hidden: read(hidden), of: PageBar.of(PageBar.TOOLS) === tasksBar};
PageBar.show();
steps.again = read(tools);

PageBar.begin("match");
const pill = {label: "2 hidden"};
steps.matchClaims = [PageBar.tools("match", {label: "Match"}), PageBar.hidden("match", pill)];
PageBar.show();
steps.match = {tools: read(tools), hidden: read(hidden)};

PageBar.begin("home");
const tile = {label: "Audit"};
steps.embedded = PageBar.tools("audit", tile) === tile;
const matchTile = {label: "Match tile pill"};
steps.embeddedHidden = PageBar.hidden("match", matchTile) === matchTile;
PageBar.show();
steps.home = {tools: read(tools), hidden: read(hidden)};

PageBar.begin("stream");
steps.nothing = PageBar.tools("stream", null);
PageBar.show();
steps.stream = read(tools);
const parts = ["match", "search", "actions", "count"];
const shown = new Set(parts);
steps.moved = [];
steps.folded = PageBar.foldTail(parts, () => shown.size * 40 > 90, (node, folded) => {
  shown.delete(node);
  steps.moved.push([node, folded]);
}, 1);
steps.roomy = PageBar.foldTail(parts, () => false, () => steps.moved.push("folded with room"), 1);
steps.tight = PageBar.foldTail(parts, () => true, () => null, 1);
try {
  PageBar.attach("footer", new Slot());
  steps.unknown = "accepted";
} catch (error) {
  steps.unknown = error.message;
}
console.log(JSON.stringify(steps));
"""


def unclaimed_toolbars(source: str) -> list[str]:
    """
    Args:
        source: the text of a page template.

    Returns:
        The label of every boxHead() band built inside the page container instead of being handed to
        PageBar.tools(), directly or through the const it is assigned to.
    """
    found = []
    for match in re.finditer(r'boxHead\("([^"]+)"', source):
        before = source[max(0, match.start() - 60):match.start()]
        if re.search(r'PageBar\.tools\("[a-z]+", $', before):
            continue
        named = re.search(r"const (\w+) = $", before)
        if named and re.search(rf'PageBar\.tools\((?:"[a-z]+"|inbox \? "inbox" : "tasks"), {named.group(1)}\)', source):
            continue
        found.append(match.group(1))
    return found


def claimed_pages(source: str) -> set[str]:
    return set(re.findall(r'PageBar\.(?:tools|hidden)\("([a-z]+)"', source)) | ({"inbox", "tasks"} if 'inbox ? "inbox" : "tasks"' in source else set())


@unittest.skipUnless(shutil.which("node"), "no node")
class TestPageBarRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES / "pagebar.js")], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-2000:])
        cls.steps = json.loads(done.stdout)

    def test_the_drawn_page_hands_its_toolbar_to_the_bottom_bar_and_keeps_it_out_of_its_container(self):
        self.assertIsNone(self.steps["claimed"])
        self.assertEqual(self.steps["tasks"]["tools"], {"shown": ["Tasks"], "empty": False, "swaps": 1})
        self.assertEqual(self.steps["tasks"]["hidden"]["empty"], True)
        self.assertTrue(self.steps["tasks"]["of"])

    def test_a_second_show_of_the_same_toolbar_leaves_the_slot_alone_so_a_focused_field_keeps_its_focus(self):
        self.assertEqual(self.steps["again"]["swaps"], 1)

    def test_match_puts_its_hidden_pill_into_the_header_slot(self):
        self.assertEqual(self.steps["matchClaims"], [None, None])
        self.assertEqual(self.steps["match"], {"tools": {"shown": ["Match"], "empty": False, "swaps": 2}, "hidden": {"shown": ["2 hidden"], "empty": False, "swaps": 1}})

    def test_a_screen_embedded_in_another_page_keeps_its_toolbar_and_the_bar_empties(self):
        self.assertTrue(self.steps["embedded"])
        self.assertTrue(self.steps["embeddedHidden"])
        self.assertEqual(self.steps["home"]["tools"]["shown"], [])
        self.assertTrue(self.steps["home"]["tools"]["empty"])
        self.assertEqual(self.steps["home"]["hidden"]["shown"], [])

    def test_a_page_without_a_toolbar_leaves_the_bar_empty(self):
        self.assertIsNone(self.steps["nothing"])
        self.assertTrue(self.steps["stream"]["empty"])

    def test_a_band_without_room_folds_its_last_parts_first_until_the_rest_fits(self):
        self.assertEqual((self.steps["folded"], self.steps["moved"]), (2, [["count", 1], ["actions", 2]]))

    def test_negative_control_a_band_with_room_folds_nothing(self):
        self.assertEqual(self.steps["roomy"], 0)

    def test_the_first_part_never_folds_however_tight_the_band(self):
        self.assertEqual(self.steps["tight"], 3)

    def test_an_unknown_part_is_refused(self):
        self.assertIn("tools or hidden", self.steps["unknown"])


class TestNoToolbarInTheContainer(unittest.TestCase):
    def test_every_page_hands_each_of_its_bands_to_the_bottom_bar(self):
        for name, pages in PAGES.items():
            source = (TEMPLATES / name).read_text(encoding="utf-8")
            with self.subTest(page=name):
                self.assertIn("boxHead(", source)
                self.assertEqual(unclaimed_toolbars(source), [])
                self.assertTrue(pages <= claimed_pages(source), claimed_pages(source))

    def test_no_other_template_builds_a_band(self):
        builders = [name for name, path in template_files(TEMPLATES, ".js") if re.search(r'\bboxHead\("', path.read_text(encoding="utf-8"))]
        self.assertEqual(builders, sorted(PAGES))

    def test_negative_control_a_page_drawing_its_own_toolbar_inside_its_container_is_found(self):
        inline = 'function fooScreen() {\n    return h("div", {}, boxHead("Foo", "", search), body);\n  }'
        named = 'function barScreen() {\n    const bar = boxHead("Bar", "", search);\n    return h("div", {}, bar, body);\n  }'
        claimed = 'function bazScreen() {\n    const bar = boxHead("Baz", "", search);\n    return h("div", {}, PageBar.tools("baz", bar), body);\n  }'
        self.assertEqual(unclaimed_toolbars(inline), ["Foo"])
        self.assertEqual(unclaimed_toolbars(named), ["Bar"])
        self.assertEqual(unclaimed_toolbars(claimed), [])


if __name__ == "__main__":
    unittest.main()
