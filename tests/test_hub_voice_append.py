from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB, VOICE

MIC = HUB / "templates" / "page-mic.js"
CASES = [
    ["", "one", False],
    ["first", "second", False],
    ["first ", "second", False],
    ["first", " second ", False],
    ["first", "  ", False],
    ["first", "second", True],
    ["first\n", "second", True],
]
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const Voice = require(process.argv[1]);
const swap = JSON.parse(process.argv[4] || "null");
const source = fs.readFileSync(process.argv[2], "utf8");
if (swap && !source.includes(swap[0])) {
  throw new Error(`page-mic.js lost ${swap[0]}`);
}
const code = swap ? source.replace(swap[0], swap[1]) : source;
const cases = JSON.parse(process.argv[3]);
function node(tagName, value, start, end) {
  return {
    tagName, value, selectionStart: start, selectionEnd: end, caret: null, focused: false, events: 0,
    focus() { this.focused = true; }, setSelectionRange(from, to) { this.caret = [from, to]; }, dispatchEvent() { this.events += 1; return true; },
  };
}
function field(tagName, value, start, end, expanded) {
  const target = node(tagName, value, start, end);
  target.parentElement = {classList: {contains: (name) => name === "expanded" && expanded}};
  target.nextElementSibling = expanded ? node("TEXTAREA", "", 0, 0) : null;
  return target;
}
function inserted(target, takes) {
  const sandbox = {Voice, Event: class {}, window: {}, document: {}};
  vm.runInNewContext(code, sandbox);
  takes.forEach((take) => sandbox.micInsert(target, take));
  const twin = target.nextElementSibling;
  return {value: target.value, caret: target.caret, focused: target.focused, events: target.events, twin: twin ? {caret: twin.caret, focused: twin.focused} : null};
}
console.log(JSON.stringify({
  appended: cases.map(([value, text, multiline]) => Voice.appended(value, text, multiline)),
  twice: Voice.appended(Voice.appended("", "one", false), "two", false),
  selected: inserted(field("INPUT", "first", 0, 5, false), ["second"]),
  empty: inserted(field("TEXTAREA", "", 0, 0, false), ["one", "two"]),
  lines: inserted(field("TEXTAREA", "notes\n", 0, 6, false), ["next"]),
  expanded: inserted(field("INPUT", "notes\n", 2, 2, true), ["next"]),
  hint: vm.runInNewContext(`${code}\nMIC_HINT;`, {Voice, Event: class {}, window: {}, document: {}}),
}));
"""
SPLICE = ("field.value = Voice.appended(field.value, text, field.tagName === \"TEXTAREA\" || open);",
          "field.value = `${field.value.slice(0, field.selectionStart)}${text}${field.value.slice(field.selectionEnd)}`;")


def probed(swap: tuple[str, str] | None = None) -> dict:
    """Args:
        swap: (old, new) replaced once in page-mic.js for a negative control.

    Returns:
        What PROBE found joining transcripts through Voice.appended and micInsert.
    """
    args = ["node", "-e", PROBE, str(VOICE), str(MIC), json.dumps(CASES)] + ([json.dumps(swap)] if swap else [])
    done = subprocess.run(args, capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestVoiceAppends(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_the_transcript_joins_the_end_after_one_space_or_a_closing_line_break(self):
        self.assertEqual(self.data["appended"], ["one", "first second", "first second", "first second", "first", "first second", "first\nsecond"])

    def test_two_takes_into_an_empty_field_keep_both(self):
        self.assertEqual(self.data["twice"], "one two")
        self.assertEqual(self.data["empty"], {"value": "one two", "caret": [7, 7], "focused": True, "events": 2, "twin": None})

    def test_a_selection_over_the_whole_text_no_longer_replaces_it_and_the_caret_ends_after_the_take(self):
        self.assertEqual(self.data["selected"], {"value": "first second", "caret": [12, 12], "focused": True, "events": 1, "twin": None})

    def test_a_multi_line_field_ending_a_line_gets_the_take_on_the_next_line(self):
        self.assertEqual(self.data["lines"], {"value": "notes\nnext", "caret": [10, 10], "focused": True, "events": 1, "twin": None})

    def test_an_expanded_one_line_field_takes_the_line_rule_and_its_visible_textarea_gets_focus_and_caret(self):
        self.assertEqual(self.data["expanded"], {"value": "notes\nnext", "caret": None, "focused": False, "events": 1, "twin": {"caret": [10, 10], "focused": True}})

    def test_the_microphone_tooltip_says_the_text_is_appended(self):
        self.assertIn("append the text to the end of the field", self.data["hint"])

    def test_negative_control_the_old_splice_at_a_full_selection_keeps_only_the_new_take(self):
        spliced = probed(SPLICE)
        self.assertEqual(spliced["selected"]["value"], "second")


if __name__ == "__main__":
    unittest.main()
