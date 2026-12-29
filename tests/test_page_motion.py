"""Exercise requirement 086: nothing in the hub leaves the page abruptly, working things beat, confetti lands and fades."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hub_support import template_files

TEMPLATES = Path(__file__).resolve().parent.parent / "orchestrator" / "templates"
REMOVAL = re.compile(r"\.remove\(\)|\.replaceChildren\(\)")
HELPERS = re.compile(r"^  function (vanish|fadeShut|fadeSwap|fadeTransition)\(")
HELPER_HOMES = {"vanish": "page-dom.js", "fadeShut": "page-dom.js", "fadeSwap": "page-dom.js", "fadeTransition": "page-screens.js"}
ALLOWED = (
    ("page-composer.js", 'foot.querySelector(":scope > .spacer").remove();', "detached: the composer frame is still being built and not in the page yet"),
    ("page-match.js", 'host.querySelector(".task-toolbar").remove();', "detached: homeMatch() strips the toolbar of a host matchScreen() just built"),
    ("page-bubbles.js", "window.setTimeout(() => node.remove(), BUBBLE_FADE);", "a bubble or a ring avatar already fades out through its own leaving class for BUBBLE_FADE ms"),
    ("page-bubbles.js", "node.remove();", "hidden: clearBubbles() runs after syncBubbles() hid the bubble layer"),
    ("page-pulses.js", "}, () => ring.remove());", "SVG redraw inside a chart: the pulse ring leaves at the end of its own fade to opacity 0"),
    ("page-pulses.js", "}, () => dot.remove());", "SVG redraw inside a chart: the pulse dot leaves once its flight across the orbit ends"),
    ("page-resources.js", "entry.plot.replaceChildren();", "hidden: the panel of this chart is hidden"),
    ("page-resources.js", "entry.legend.replaceChildren();", "hidden: the panel of this legend is hidden"),
    ("page-radiolog.js", "node.remove();", "keepLine() morphs a kept radio line in place: its old parts give way to the fresh twin's in the same row"),
    ("page-home.js", "old.remove();", "a tile head slot gives way to its successor in the same spot, so a fade would show both"),
    ("page-mic.js", "frame.remove();", "an orphaned mic frame whose field already moved into a fresh frame; a fade would show the field twice"),
    ("page-mic.js", "area.remove();", "the expanded textarea gives way to its one-line field in the same spot, so a fade would show both"),
    ("page-slash.js", "slash.box.remove();", "the slash list closes and reopens with each keystroke; a fading copy would stack under the next list"),
    ("page-tree.js", "tree.dom.removeAll.replaceChildren();", "the delete-all slot empties in the frame the list turns into the unreadable notice, so no button outlives its tree"),
    ("page-data.js", "drawer.replaceChildren();", "hidden: the row drawer is hidden on the line before it empties"),
    ("page-context.js", "ctxMenu.mark.remove();", "the pin area outline follows the pointer between menu rows; a fading copy would mark two areas at once"),
    ("page-tabflyout.js", "rows.slice(depth + 1).forEach((row) => row.remove());", "deeper flyout rows give way to the picked branch's row in the same spot, so a fade would show both"),
    ("page-rooms.js", "[...parent.children].filter((child) => !kept.has(child)).forEach((child) => child.remove());", "the entries of a turned page give way to the next page's in the same spot while roomPage() measures them, so a fade would show both"),
    ("queueclock.js", "item.remove();", "reduced motion: a done dial card leaves at once, without the turn past 12 o'clock"),
    ("queueclock.js", "list.ownerDocument.defaultView.setTimeout(() => item.remove(), MOTION_MS);", "a done dial card already turns past 12 o'clock and fades through its own transition for MOTION_MS"),
)
BEAT_BOXES = {"avatar-pulse", "spawn-row", "task-card", "queue-card", "task-row", "console", "kanban-card"}
BEAT_HOLDERS = {("page-console.js", "view.box"): "console"}
BEAT_LITERAL = re.compile(r'"((?:[\w-]+ )+)is-working"')
BEAT_ARRAY = re.compile(r'\["([\w-]+)"[^\]]*\? "is-working"')
BEAT_TOGGLE = re.compile(r"([\w.]+)\.classList\.(?:toggle|add)\(\"is-working\"")
BEAT_CSS = re.compile(r"\.([\w-]+)\.is-working")


def beat_targets(templates: Path) -> list[tuple[str, str]]:
    """Args:
        templates: the folder holding the hub's templates.

    Returns:
        Every element class the heartbeat class is-working lands on or is
        styled for, as (file, class); a script line setting is-working in a
        shape the scan cannot read yields the class "?".
    """
    found = []
    for name, path in template_files(templates, ".js"):
        for line in path.read_text(encoding="utf-8").splitlines():
            code = line.strip()
            if "is-working" not in code or code.startswith(("*", "//", "/*")) or '".is-working"' in code:
                continue
            literal, array, toggle = BEAT_LITERAL.search(code), BEAT_ARRAY.search(code), BEAT_TOGGLE.search(code)
            if literal:
                found.append((name, literal.group(1).split()[0]))
            elif array:
                found.append((name, array.group(1)))
            elif toggle:
                found.append((name, BEAT_HOLDERS.get((name, toggle.group(1)), "?")))
            else:
                found.append((name, "?"))
    for file, path in template_files(templates, ".css"):
        found.extend((file, name) for name in BEAT_CSS.findall(path.read_text(encoding="utf-8")))
    return found


def small_beats(templates: Path) -> list[tuple[str, str]]:
    """Args:
        templates: the folder holding the hub's templates.

    Returns:
        Every (file, class) of beat_targets() whose class is not a whole box
        of a running task.
    """
    return [target for target in beat_targets(templates) if target[1] not in BEAT_BOXES]


def helper_lines(lines: list[str]) -> set[int]:
    """Args:
        lines: the lines of one template.

    Returns:
        The indexes of every line inside vanish(), fadeShut(), fadeSwap()
        or fadeTransition(), from its head to its closing brace.
    """
    inside: set[int] = set()
    start = None
    for index, line in enumerate(lines):
        if HELPERS.match(line):
            start = index
        elif start is not None and line == "  }":
            inside.update(range(start, index + 1))
            start = None
    return inside


def bare(templates: Path) -> list[str]:
    """Args:
        templates: the folder holding the hub's templates.

    Returns:
        Every `.remove()` or empty `.replaceChildren()` of a template outside
        the motion helpers and ALLOWED, as "file:line: code".
    """
    allowed = {(name, code) for name, code, _ in ALLOWED}
    found = []
    for name, path in template_files(templates, ".js"):
        lines = path.read_text(encoding="utf-8").splitlines()
        inside = helper_lines(lines)
        for index, line in enumerate(lines):
            if REMOVAL.search(line) and index not in inside and (name, line.strip()) not in allowed:
                found.append(f"{name}:{index + 1}: {line.strip()}")
    return found


class TestPageMotion(unittest.TestCase):
    def test_no_template_removes_a_visible_element_outside_the_motion_helpers(self):
        self.assertEqual(bare(TEMPLATES), [])

    def test_every_allowed_removal_names_its_reason_and_still_exists(self):
        for name, code, reason in ALLOWED:
            with self.subTest(file=name, code=code):
                self.assertTrue(reason.strip())
                self.assertIn(code, [line.strip() for line in (TEMPLATES / name).read_text(encoding="utf-8").splitlines()])

    def test_a_bare_removal_of_a_visible_element_is_caught(self):
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch)
            shutil.copytree(TEMPLATES, copy, dirs_exist_ok=True)
            settings = copy / "page-settings.js"
            settings.write_text(settings.read_text(encoding="utf-8") + "\n  const dropRow = (row) => row.remove();\n", encoding="utf-8")
            toasts = copy / "page-inbox.js"
            toasts.write_text(toasts.read_text(encoding="utf-8") + "\n  const dropToasts = () => document.getElementById(\"toasts\").replaceChildren();\n", encoding="utf-8")
            caught = bare(copy)
        self.assertEqual([line.split(":", 2)[0::2] for line in caught], [
            ["page-inbox.js", ' const dropToasts = () => document.getElementById("toasts").replaceChildren();'],
            ["page-settings.js", " const dropRow = (row) => row.remove();"],
        ])

    def test_each_motion_helper_lives_in_one_template(self):
        for name, home in HELPER_HOMES.items():
            with self.subTest(helper=name):
                owners = [file for file, path in template_files(TEMPLATES, ".js") if re.search(rf"^  function {name}\(", path.read_text(encoding="utf-8"), re.MULTILINE)]
                self.assertEqual(owners, [home])

    def test_the_heartbeat_sits_only_on_whole_boxes_of_a_running_task(self):
        self.assertEqual(small_beats(TEMPLATES), [])
        self.assertEqual({name for _, name in beat_targets(TEMPLATES)}, BEAT_BOXES)

    def test_a_heartbeat_on_an_icon_chip_or_status_line_is_caught(self):
        with tempfile.TemporaryDirectory() as scratch:
            copy = Path(scratch)
            shutil.copytree(TEMPLATES, copy, dirs_exist_ok=True)
            dom = copy / "page-dom.js"
            dom.write_text(dom.read_text(encoding="utf-8").replace('h("span", {class: "presence", "data-state"', 'h("span", {class: value === "working" ? "presence is-working" : "presence", "data-state"'), encoding="utf-8")
            console = copy / "page-console.js"
            console.write_text(console.read_text(encoding="utf-8").replace("view.box.classList.toggle(", "view.line.classList.toggle("), encoding="utf-8")
            chips = copy / "page-funnel.js"
            chips.write_text(chips.read_text(encoding="utf-8") + '\n  const beatChip = (on) => h("span", {class: ["chip", on ? "is-working" : ""].join(" ")});\n  const beatIcon = () => h("i", {class: "bi is-working"});\n', encoding="utf-8")
            css = copy / "style-ui.css"
            css.write_text(css.read_text(encoding="utf-8") + "\n.console-status.is-working { --beat: var(--info); }\n", encoding="utf-8")
            caught = small_beats(copy)
        self.assertEqual(sorted(caught), sorted([
            ("page-console.js", "?"),
            ("page-dom.js", "presence"),
            ("page-funnel.js", "chip"),
            ("page-funnel.js", "bi"),
            ("style-ui.css", "console-status"),
        ]))


CALM_PROBE = r"""
const vm = require("vm");
const results = [];
for (const [reduce, kept] of [[false, null], [true, null], [true, '"always"'], [true, '"system"'], [false, '"system"']]) {
  const sandbox = {
    STORE: {motion: "motion"}, stored: (key, fallback) => (kept === null ? fallback : JSON.parse(kept)),
    window: {matchMedia: () => ({matches: reduce})}, document: {documentElement: {classList: {toggle: (name, on) => results.push([name, on])}}},
  };
  vm.runInNewContext(process.argv[1], sandbox);
  vm.runInNewContext("syncCalm()", sandbox);
}
console.log(JSON.stringify(results));
"""


class TestCalmDefault(unittest.TestCase):
    def probe(self, source: str) -> list:
        lines = [line.replace("  const ", "var ", 1) for line in source.splitlines() if re.match(r"^  const (systemCalm|calm|syncCalm) = ", line)]
        done = subprocess.run(["node", "-e", CALM_PROBE, "\n".join(lines)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_the_hub_follows_the_browsers_reduced_motion_unless_this_browser_keeps_animations_always_on(self):
        source = (TEMPLATES / "page-constants.js").read_text(encoding="utf-8")
        self.assertEqual(self.probe(source), [["calm", False], ["calm", True], ["calm", False], ["calm", True], ["calm", False]])

    def test_negative_control_without_the_always_on_switch_the_override_keeps_animations_off(self):
        source = (TEMPLATES / "page-constants.js").read_text(encoding="utf-8")
        mutated = source.replace('stored(STORE.motion, "system") !== "always"', "true", 1)
        self.assertNotEqual(mutated, source)
        self.assertEqual(self.probe(mutated)[2], ["calm", True])


if __name__ == "__main__":
    unittest.main()
